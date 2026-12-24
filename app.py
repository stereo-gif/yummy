import json
import os
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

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


SUPABASE_URL = get_secret("SUPABASE_URL").rstrip("/")
if SUPABASE_URL and not SUPABASE_URL.startswith(("http://", "https://")):
    SUPABASE_URL = f"https://{SUPABASE_URL}"

SUPABASE_ANON_KEY = get_secret("SUPABASE_ANON_KEY")
GEMINI_API_KEY = get_secret("GEMINI_API_KEY")

if not SUPABASE_URL.startswith("https://") or not SUPABASE_ANON_KEY:
    st.error(
        "تأكدي إن SUPABASE_URL يبدأ بـ https:// (مثال: https://xxxx.supabase.co) "
        "وإن SUPABASE_ANON_KEY موجود في Secrets، ثم اعملي Save و Reboot app."
    )
    st.stop()


# قاموس تقريبي للأكل المصري بالوحدات المنزلية (Fallback لو مفيش Gemini API Key)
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
    parts = [p.strip() for p in re.split(r"[،,\n+ و]+", raw_text) if p.strip()]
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

    if not items:
        items.append(
            {
                "name": raw_text[:60],
                "qty": "تقديري",
                "calories": 250.0,
                "protein": 8.0,
                "carbs": 35.0,
                "fats": 8.0,
            }
        )
        totals = {"calories": 250.0, "protein": 8.0, "carbs": 35.0, "fats": 8.0}

    for k in totals:
        totals[k] = round(totals[k], 1)

    return {"items": items, "totals": totals}


def auth_headers() -> Dict[str, str]:
    return {
        "apikey": SUPABASE_ANON_KEY,
        "Content-Type": "application/json",
    }


def user_db_headers(access_token: str) -> Dict[str, str]:
    return {
        "apikey": SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def sign_up(email: str, password: str) -> Tuple[bool, str]:
    try:
        resp = requests.post(
            f"{SUPABASE_URL}/auth/v1/signup",
            headers=auth_headers(),
            json={"email": email, "password": password},
            timeout=15,
        )
    except Exception as exc:
        return False, f"تعذر الاتصال بـ Supabase: {exc}"

    try:
        data = resp.json() if resp.content else {}
    except Exception:
        data = {}

    if resp.status_code in (200, 201):
        session = data.get("session")
        user = data.get("user") or {}
        if session and session.get("access_token"):
            st.session_state["auth"] = {
                "access_token": session["access_token"],
                "refresh_token": session.get("refresh_token", ""),
                "user_id": user.get("id", ""),
                "email": user.get("email", email),
            }
            return True, "تم إنشاء الحساب وتسجيل الدخول بنجاح."
        return True, "تم إنشاء الحساب. راجعي بريدك الإلكتروني لتأكيد الحساب ثم سجّلي الدخول."

    detail = (
        data.get("msg")
        or data.get("error_description")
        or data.get("message")
        or resp.text
        or "تعذر إنشاء الحساب."
    )
    return False, f"[{resp.status_code}] {detail}"


def sign_in(email: str, password: str) -> Tuple[bool, str]:
    try:
        resp = requests.post(
            f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
            headers=auth_headers(),
            json={"email": email, "password": password},
            timeout=15,
        )
    except Exception as exc:
        return False, f"تعذر الاتصال بـ Supabase: {exc}"

    try:
        data = resp.json() if resp.content else {}
    except Exception:
        data = {}

    if resp.status_code == 200 and data.get("access_token"):
        user = data.get("user") or {}
        st.session_state["auth"] = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token", ""),
            "user_id": user.get("id", ""),
            "email": user.get("email", email),
        }
        return True, "تم تسجيل الدخول."

    detail = (
        data.get("msg")
        or data.get("error_description")
        or data.get("message")
        or resp.text
        or "بيانات الدخول غير صحيحة."
    )
    return False, f"[{resp.status_code}] {detail}"


def fetch_meals(access_token: str, start_date: date) -> List[Dict[str, Any]]:
    params = {
        "select": "*",
        "entry_date": f"gte.{start_date.isoformat()}",
        "order": "entry_date.desc,created_at.desc",
    }
    resp = requests.get(
        f"{SUPABASE_URL}/rest/v1/meals",
        headers=user_db_headers(access_token),
        params=params,
        timeout=15,
    )
    if resp.status_code == 200:
        return resp.json()
    st.error(f"تعذر قراءة الوجبات من قاعدة البيانات: [{resp.status_code}] {resp.text}")
    return []


def insert_meal(access_token: str, user_id: str, payload: Dict[str, Any]) -> bool:
    row = {
        "user_id": user_id,
        "entry_date": payload["entry_date"],
        "meal_type": payload["meal_type"],
        "raw_text": payload["raw_text"],
        "items_json": payload["items"],
        "calories": payload["calories"],
        "protein": payload["protein"],
        "carbs": payload["carbs"],
        "fats": payload["fats"],
    }
    resp = requests.post(
        f"{SUPABASE_URL}/rest/v1/meals",
        headers=user_db_headers(access_token),
        json=row,
        timeout=15,
    )
    if resp.status_code in (200, 201):
        return True
    st.error(f"تعذر حفظ الوجبة: [{resp.status_code}] {resp.text}")
    return False


def delete_meal(access_token: str, meal_id: int) -> bool:
    resp = requests.delete(
        f"{SUPABASE_URL}/rest/v1/meals",
        headers=user_db_headers(access_token),
        params={"id": f"eq.{meal_id}"},
        timeout=15,
    )
    return resp.status_code in (200, 204)


def render_auth_screen() -> None:
    st.title("🍽️ Yummy")
    st.caption("تتبع الأكل المصري بالوحدات المنزلية — كل حساب له بياناته المستقلة")

    tab_login, tab_signup = st.tabs(["تسجيل الدخول", "حساب جديد"])

    with tab_login:
        with st.form("login_form"):
            email = st.text_input("البريد الإلكتروني", key="login_email")
            password = st.text_input("كلمة المرور", type="password", key="login_pass")
            submitted = st.form_submit_button("دخول")
            if submitted:
                if not email or not password:
                    st.warning("اكتبي البريد الإلكتروني وكلمة المرور.")
                else:
                    ok, msg = sign_in(email.strip(), password)
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

    with tab_signup:
        with st.form("signup_form"):
            email = st.text_input("البريد الإلكتروني", key="signup_email")
            password = st.text_input("كلمة المرور (6 أحرف على الأقل)", type="password", key="signup_pass")
            submitted = st.form_submit_button("إنشاء حساب")
            if submitted:
                if len(password) < 6:
                    st.warning("كلمة المرور لازم تكون 6 أحرف على الأقل.")
                else:
                    ok, msg = sign_up(email.strip(), password)
                    if ok:
                        st.success(msg)
                        if "auth" in st.session_state:
                            st.rerun()
                    else:
                        st.error(msg)


def main() -> None:
    auth = st.session_state.get("auth")
    if not auth or not auth.get("access_token"):
        render_auth_screen()
        return

    user_email = auth["email"]
    user_id = auth["user_id"]
    access_token = auth["access_token"]

    top_l, top_r = st.columns([4, 1])
    with top_l:
        st.title("🍽️ Yummy")
        st.caption(f"الحساب الحالي: {user_email}")
    with top_r:
        if st.button("تسجيل الخروج"):
            st.session_state.pop("auth", None)
            st.rerun()

    st.divider()

    st.subheader("أكلتي إيه النهاردة؟")
    with st.form("meal_form", clear_on_submit=True):
        c1, c2 = st.columns([2, 1])
        with c1:
            raw_text = st.text_area(
                "اكتبي أكلك بالمصري وبالوحدات المنزلية",
                placeholder="مثال: رغيف عيش بلدي وفول وطعميتين، أو طبق كشري متوسط",
                height=90,
            )
        with c2:
            entry_date = st.date_input("التاريخ", value=date.today())
            meal_type = st.selectbox("الوجبة", ["فطار", "غداء", "عشاء", "سناك"])

        submit_meal = st.form_submit_button("حساب وحفظ الوجبة")

    if submit_meal and raw_text.strip():
        parsed = parse_meal_with_gemini(raw_text.strip()) or parse_meal_fallback(raw_text.strip())
        totals = parsed["totals"]
        ok = insert_meal(
            access_token=access_token,
            user_id=user_id,
            payload={
                "entry_date": entry_date.isoformat(),
                "meal_type": meal_type,
                "raw_text": raw_text.strip(),
                "items": parsed["items"],
                "calories": totals["calories"],
                "protein": totals["protein"],
                "carbs": totals["carbs"],
                "fats": totals["fats"],
            },
        )
        if ok:
            st.success("تم حفظ الوجبة في حسابك.")
            st.rerun()

    meals = fetch_meals(access_token, date.today() - timedelta(days=30))
    df = pd.DataFrame(meals) if meals else pd.DataFrame()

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

    if not df.empty:
        df["entry_date_obj"] = pd.to_datetime(df["entry_date"]).dt.date
        filtered = df[df["entry_date_obj"] >= start_d].copy()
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
                if isinstance(items, str):
                    try:
                        items = json.loads(items)
                    except Exception:
                        items = []
                if items:
                    st.dataframe(pd.DataFrame(items), use_container_width=True, hide_index=True)
                if st.button("حذف الوجبة", key=f"del_{row['id']}"):
                    if delete_meal(access_token, int(row["id"])):
                        st.rerun()
    else:
        st.info("مفيش وجبات متسجلة في الفترة دي لسه.")


if __name__ == "__main__":
    main()
