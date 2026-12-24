import json
import os
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="Yummy | تتبع الأكل المصري",
    page_icon="🍽️",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def load_css() -> None:
    css_path = "style.css"
    if os.path.exists(css_path):
        with open(css_path, "r", encoding="utf-8") as f:
            st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)
    else:
        st.markdown(
            """
            <style>
            .stApp { background-color: #ffffff; color: #1f2937; direction: rtl; text-align: right; }
            h1, h2, h3 { color: #800000; }
            .stButton>button { background-color: #800000; color: #ffffff; border-radius: 10px; border: none; }
            .stButton>button:hover { background-color: #b22222; color: #ffffff; }
            </style>
            """,
            unsafe_allow_html=True,
        )


load_css()


def get_secret(name: str, default: str = "") -> str:
    try:
        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:
        pass
    return os.getenv(name, default).strip()


GEMINI_API_KEY = get_secret("GEMINI_API_KEY")
STORAGE_FILE = "yummy_meals.json"

EGYPTIAN_FOOD_DB: List[Tuple[str, Dict[str, Any]]] = [
    ("كشري", {"name": "كشري", "unit": "طبق متوسط", "cal": 520, "p": 15, "c": 92, "f": 10}),
    ("فول", {"name": "فول مدمس", "unit": "مغرفة / نص رغيف", "cal": 180, "p": 10, "c": 26, "f": 4}),
    ("طعمية", {"name": "طعمية", "unit": "قرص", "cal": 75, "p": 3, "c": 8, "f": 3.5}),
    ("عيش بلدي", {"name": "عيش بلدي", "unit": "رغيف", "cal": 210, "p": 7, "c": 42, "f": 1.2}),
    ("رز", {"name": "رز أبيض/شعرية", "unit": "مغرفة", "cal": 165, "p": 3, "c": 34, "f": 1.5}),
    ("مكرونة", {"name": "مكرونة", "unit": "مغرفة", "cal": 190, "p": 6, "c": 37, "f": 2}),
    ("فراخ", {"name": "فراخ مشوية/مسلوقة", "unit": "ربع فرخة", "cal": 290, "p": 36, "c": 0, "f": 15}),
    ("بانيه", {"name": "بانيه", "unit": "قطعة", "cal": 210, "p": 18, "c": 11, "f": 10}),
    ("لحمة", {"name": "لحمة", "unit": "قطعة متوسطة", "cal": 260, "p": 28, "c": 0, "f": 16}),
    ("جبنة قريش", {"name": "جبنة قريش", "unit": "قطعة", "cal": 95, "p": 12, "c": 3, "f": 4}),
    ("بيض", {"name": "بيض", "unit": "بيضة", "cal": 75, "p": 6, "c": 0.6, "f": 5}),
    ("لبن", {"name": "لبن", "unit": "كوب", "cal": 130, "p": 7, "c": 11, "f": 6}),
    ("شاي بلبن", {"name": "شاي بلبن", "unit": "كوب", "cal": 90, "p": 3, "c": 11, "f": 3.5}),
    ("محشي", {"name": "محشي", "unit": "3 صوابع/وحدات", "cal": 120, "p": 3, "c": 18, "f": 4}),
    ("بطاطس", {"name": "بطاطس", "unit": "حبة متوسطة", "cal": 160, "p": 3, "c": 34, "f": 1}),
    ("سلطة", {"name": "سلطة بلدي", "unit": "طبق", "cal": 65, "p": 2, "c": 10, "f": 2}),
    ("زبادي", {"name": "زبادي", "unit": "علبة", "cal": 95, "p": 6, "c": 9, "f": 3.5}),
    ("تمر", {"name": "تمر", "unit": "حبة", "cal": 25, "p": 0.2, "c": 6.5, "f": 0}),
    ("موز", {"name": "موز", "unit": "حبة", "cal": 105, "p": 1.3, "c": 27, "f": 0.4}),
]


def extract_qty_multiplier(text: str) -> float:
    if any(k in text for k in ["نص", "نصف", "1/2", "٠.٥", "0.5"]):
        return 0.5
    if any(k in text for k in ["ربع", "1/4", "٠.٢٥"]):
        return 0.25
    nums = re.findall(r"\d+(?:\.\d+)?", text)
    if nums:
        val = float(nums[0])
        if 0 < val <= 20:
            return val
    return 1.0


def split_meal_items(raw_text: str) -> List[str]:
    normalized = re.sub(r"\s*\+\s*", "\n", raw_text)
    normalized = re.sub(r"[،,\n]+", "\n", normalized)
    normalized = re.sub(r"(?:^|\s)و(?=\S)", "\n", normalized)
    return [part.strip() for part in normalized.splitlines() if part.strip()]


def parse_meal_with_gemini(raw_text: str) -> Optional[Dict[str, Any]]:
    if not GEMINI_API_KEY:
        return None
    prompt = f"""
أنت خبير تغذية مصري. حلل الجملة التالية إلى عناصر غذائية مصرية بالوحدات المنزلية (رغيف، مغرفة، قرص، طبق، معلقة، كوب).
أعد JSON فقط بدون أي شرح أو markdown بالشكل التالي:
{{
  "items": [
    {{"name": "اسم الصنف", "qty": "الكمية والوحدة", "calories": 0, "protein": 0, "carbs": 0, "fats": 0}}
  ],
  "totals": {{"calories": 0, "protein": 0, "carbs": 0, "fats": 0}}
}}
الجملة: {raw_text}
"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}"
    try:
        resp = requests.post(
            url,
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=20,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        txt = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.MULTILINE).strip()
        parsed = json.loads(txt)
        if "items" in parsed and "totals" in parsed:
            return parsed
    except Exception:
        return None
    return None


def parse_meal_fallback(raw_text: str) -> Dict[str, Any]:
    parts = split_meal_items(raw_text)
    items: List[Dict[str, Any]] = []
    totals = {"calories": 0.0, "protein": 0.0, "carbs": 0.0, "fats": 0.0}

    for part in parts:
        matched = None
        for key, info in EGYPTIAN_FOOD_DB:
            if key in part:
                matched = (key, info)
                break
        mult = extract_qty_multiplier(part)
        if matched:
            _, info = matched
            cal = round(info["cal"] * mult, 1)
            p = round(info["p"] * mult, 1)
            c = round(info["c"] * mult, 1)
            f = round(info["f"] * mult, 1)
            items.append(
                {
                    "name": info["name"],
                    "qty": f"{mult:g} × {info['unit']}",
                    "calories": cal,
                    "protein": p,
                    "carbs": c,
                    "fats": f,
                }
            )
            totals["calories"] += cal
            totals["protein"] += p
            totals["carbs"] += c
            totals["fats"] += f
        else:
            items.append(
                {
                    "name": part[:60],
                    "qty": "تقديري",
                    "calories": 150.0,
                    "protein": 5.0,
                    "carbs": 20.0,
                    "fats": 5.0,
                }
            )
            totals["calories"] += 150.0
            totals["protein"] += 5.0
            totals["carbs"] += 20.0
            totals["fats"] += 5.0

    for k in totals:
        totals[k] = round(totals[k], 1)

    return {"items": items, "totals": totals}


def load_meals() -> List[Dict[str, Any]]:
    if not os.path.exists(STORAGE_FILE):
        return []
    try:
        with open(STORAGE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_meals(meals: List[Dict[str, Any]]) -> None:
    with open(STORAGE_FILE, "w", encoding="utf-8") as f:
        json.dump(meals, f, ensure_ascii=False, indent=2)


def main() -> None:
    st.title("🍽️ Yummy")
    st.caption("حساب شخصي — تتبع الأكل المصري بالوحدات المنزلية")

    st.divider()
    st.subheader("أكلتي إيه النهاردة؟")
    with st.form("meal_form", clear_on_submit=True):
        c1, c2 = st.columns([2, 1])
        with c1:
            raw_text = st.text_area(
                "اكتبي أكلك بالمصري وبالوحدات المنزلية",
                placeholder="مثال: عيش بلدي + 2 بيض + جبنة قريش، أو طبق كشري متوسط",
                height=90,
            )
        with c2:
            entry_date = st.date_input("التاريخ", value=date.today())
            meal_type = st.selectbox("الوجبة", ["فطار", "غداء", "عشاء", "سناك"])

        submit_meal = st.form_submit_button("حساب وحفظ الوجبة")

    meals = load_meals()

    if submit_meal and raw_text.strip():
        parsed = parse_meal_with_gemini(raw_text.strip()) or parse_meal_fallback(raw_text.strip())
        totals = parsed["totals"]
        new_meal = {
            "id": str(uuid4()),
            "entry_date": entry_date.isoformat(),
            "meal_type": meal_type,
            "raw_text": raw_text.strip(),
            "items_json": parsed["items"],
            "calories": totals["calories"],
            "protein": totals["protein"],
            "carbs": totals["carbs"],
            "fats": totals["fats"],
        }
        meals.insert(0, new_meal)
        save_meals(meals)
        st.success("تم حفظ الوجبة.")
        st.rerun()

    st.divider()
    st.subheader("المتابعة والتحليلات")
    period = st.radio("المدى الزمني", ["يومي", "أسبوعي", "شهري"], horizontal=True)

    today = date.today()
    if period == "يومي":
        start_d = today
    elif period == "أسبوعي":
        start_d = today - timedelta(days=6)
    else:
        start_d = today - timedelta(days=29)

    df = pd.DataFrame(meals) if meals else pd.DataFrame()
    if not df.empty:
        df["entry_date_obj"] = pd.to_datetime(df["entry_date"]).dt.date
        filtered = df[df["entry_date_obj"] >= start_d].sort_values(
            by="entry_date", ascending=False
        )
    else:
        filtered = pd.DataFrame()

    tot_cal = float(filtered["calories"].sum()) if not filtered.empty else 0.0
    tot_p = float(filtered["protein"].sum()) if not filtered.empty else 0.0
    tot_c = float(filtered["carbs"].sum()) if not filtered.empty else 0.0
    tot_f = float(filtered["fats"].sum()) if not filtered.empty else 0.0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("السعرات", f"{tot_cal:,.0f} kcal")
    m2.metric("البروتين", f"{tot_p:,.1f} g")
    m3.metric("الكارب", f"{tot_c:,.1f} g")
    m4.metric("الدهون", f"{tot_f:,.1f} g")

    if not filtered.empty:
        daily_chart = (
            filtered.groupby("entry_date")[["calories", "protein", "carbs", "fats"]]
            .sum()
            .sort_index()
        )
        st.line_chart(daily_chart["calories"], height=240)

        st.subheader("سجل الوجبات")
        for _, row in filtered.iterrows():
            with st.expander(
                f"{row['entry_date']} — {row['meal_type']} | {float(row['calories']):.0f} kcal"
            ):
                st.write(row["raw_text"])
                items = row.get("items_json") or []
                if items:
                    st.dataframe(pd.DataFrame(items), use_container_width=True, hide_index=True)
                if st.button("حذف الوجبة", key=f"del_{row['id']}"):
                    meals = [m for m in meals if str(m.get("id")) != str(row["id"])]
                    save_meals(meals)
                    st.rerun()
    else:
        st.info("مفيش وجبات متسجلة في الفترة دي لسه.")


if __name__ == "__main__":
    main()
