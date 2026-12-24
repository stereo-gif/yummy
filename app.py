import json
import os
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from urllib import error, request

import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Yummy | تتبع الأكل المصري",
    page_icon="🥗",
    layout="wide",
)

# واجهة فاتحة نظيفة متوافقة مع الموبايل والكمبيوتر
st.markdown(
    """
    <style>
        .stApp {
            direction: RTL;
            text-align: right;
            background-color: #ffffff;
            color: #2f4f4f;
        }
        [data-testid="stMetricValue"] {
            font-size: 1.5rem;
            color: #800000;
        }
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
        }
        h1, h2, h3 {
            color: #800000 !important;
        }
        .stButton > button[kind="primary"] {
            background-color: #800000;
            border-color: #800000;
        }
        .stButton > button[kind="primary"]:hover {
            background-color: #b22222;
            border-color: #b22222;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

DB_PATH = Path("yummy.db")

EGYPTIAN_FOOD_DB = [
    {"keywords": ["عيش بلدي", "رغيف بلدي", "رغيف عيش", "عيش"], "unit": "رغيف", "cal": 270, "p": 8.0, "c": 56.0, "f": 1.0, "bowl": None},
    {"keywords": ["عيش فينو", "فينو"], "unit": "رغيف", "cal": 150, "p": 4.5, "c": 28.0, "f": 2.0, "bowl": None},
    {"keywords": ["فول", "فول مدمس"], "unit": "معلقة كبيرة", "cal": 36, "p": 2.3, "c": 6.0, "f": 0.2, "bowl": None},
    {"keywords": ["طعمية", "فلافل"], "unit": "قرص", "cal": 75, "p": 3.0, "c": 7.0, "f": 4.0, "bowl": None},
    {"keywords": ["بيضة مسلوقة", "بيض مسلوق", "بيضة"], "unit": "بيضة", "cal": 72, "p": 6.3, "c": 0.5, "f": 5.0, "bowl": None},
    {"keywords": ["بيضة مقلية", "بيض مقلي", "اومليت"], "unit": "بيضة", "cal": 110, "p": 6.3, "c": 0.6, "f": 9.0, "bowl": None},
    {"keywords": ["جبنة قريش", "قريش"], "unit": "معلقة كبيرة / قطعة صغيرة", "cal": 30, "p": 4.0, "c": 1.0, "f": 1.0, "bowl": None},
    {"keywords": ["جبنة بيضاء", "جبنة فيتا", "جبنة اسطنبولي"], "unit": "معلقة كبيرة", "cal": 45, "p": 2.5, "c": 1.0, "f": 3.5, "bowl": None},
    {"keywords": ["جبنة رومي", "رومي"], "unit": "شريحة", "cal": 115, "p": 7.0, "c": 0.5, "f": 9.5, "bowl": None},
    {"keywords": ["زيت زيتون", "زيت حار", "زيت"], "unit": "معلقة كبيرة", "cal": 120, "p": 0.0, "c": 0.0, "f": 13.5, "bowl": None},
    {"keywords": ["سمنة", "سمن بلدي", "زبدة"], "unit": "معلقة صغيرة", "cal": 45, "p": 0.0, "c": 0.0, "f": 5.0, "bowl": None},
    {"keywords": ["رز", "أرز", "رز أبيض", "رز بالشعرية"], "unit": "معلقة كبيرة", "cal": 32, "p": 0.6, "c": 6.8, "f": 0.3, "bowl": 9.0},
    {"keywords": ["مكرونة", "مكرونة بالصلصة", "مكرونة مسلوقة"], "unit": "معلقة كبيرة", "cal": 30, "p": 1.0, "c": 6.0, "f": 0.3, "bowl": 9.0},
    {"keywords": ["مكرونة بشاميل", "بشاميل"], "unit": "قطعة متوسطة", "cal": 420, "p": 18.0, "c": 42.0, "f": 20.0, "bowl": None},
    {"keywords": ["كشري"], "unit": "طبق وسط", "cal": 580, "p": 19.0, "c": 98.0, "f": 12.0, "bowl": None},
    {"keywords": ["محشي", "ورق عنب", "كرنب", "كوسة محشية"], "unit": "صابع", "cal": 42, "p": 1.0, "c": 7.0, "f": 1.2, "bowl": None},
    {"keywords": ["فراخ مشوية", "صدور فراخ", "فراخ مسلوقة", "فراخ"], "unit": "ربع فرخة", "cal": 280, "p": 36.0, "c": 0.0, "f": 14.0, "bowl": None},
    {"keywords": ["بانيه", "فراخ بانيه"], "unit": "قطعة", "cal": 210, "p": 18.0, "c": 12.0, "f": 10.0, "bowl": None},
    {"keywords": ["لحمة", "لحمة مسلوقة", "لحمة مشوية"], "unit": "قطعة متوسطة", "cal": 220, "p": 26.0, "c": 0.0, "f": 12.0, "bowl": None},
    {"keywords": ["كفتة"], "unit": "صابع", "cal": 130, "p": 11.0, "c": 2.0, "f": 8.5, "bowl": None},
    {"keywords": ["سمك مشوي", "بلطي مشوي"], "unit": "سمكة متوسطة", "cal": 240, "p": 34.0, "c": 0.0, "f": 10.0, "bowl": None},
    {"keywords": ["سمك مقلي"], "unit": "سمكة متوسطة", "cal": 340, "p": 32.0, "c": 12.0, "f": 18.0, "bowl": None},
    {"keywords": ["شوربة عدس", "عدس"], "unit": "مغرفة", "cal": 95, "p": 5.5, "c": 15.0, "f": 1.5, "bowl": None},
    {"keywords": ["ملوخية"], "unit": "مغرفة", "cal": 55, "p": 2.5, "c": 5.0, "f": 3.0, "bowl": None},
    {"keywords": ["طبيخ", "بامية", "فاصوليا", "بسلة", "بطاطس مطبوخة"], "unit": "مغرفة", "cal": 110, "p": 3.0, "c": 14.0, "f": 4.5, "bowl": None},
    {"keywords": ["بطاطس محمرة", "بطاطس مقلية"], "unit": "طبق صغير", "cal": 280, "p": 3.5, "c": 35.0, "f": 14.0, "bowl": None},
    {"keywords": ["سلطة", "سلطة خضراء"], "unit": "طبق", "cal": 45, "p": 1.5, "c": 9.0, "f": 0.5, "bowl": None},
    {"keywords": ["شاي بلبن"], "unit": "كوباية", "cal": 90, "p": 4.0, "c": 8.0, "f": 4.5, "bowl": None},
    {"keywords": ["لبن", "حليب"], "unit": "كوباية", "cal": 130, "p": 8.0, "c": 12.0, "f": 5.0, "bowl": None},
    {"keywords": ["زبادي"], "unit": "علبة", "cal": 95, "p": 5.5, "c": 8.0, "f": 4.5, "bowl": None},
    {"keywords": ["سكر"], "unit": "معلقة صغيرة", "cal": 20, "p": 0.0, "c": 5.0, "f": 0.0, "bowl": None},
    {"keywords": ["عسل", "عسل أبيض", "عسل أسود"], "unit": "معلقة صغيرة", "cal": 22, "p": 0.0, "c": 6.0, "f": 0.0, "bowl": None},
    {"keywords": ["بقسماط"], "unit": "واحدة", "cal": 55, "p": 1.5, "c": 9.0, "f": 1.3, "bowl": None},
    {"keywords": ["موز", "موزة"], "unit": "ثمرة", "cal": 105, "p": 1.3, "c": 27.0, "f": 0.4, "bowl": None},
    {"keywords": ["تفاح", "تفاحة"], "unit": "ثمرة", "cal": 80, "p": 0.4, "c": 21.0, "f": 0.3, "bowl": None},
]

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_date TEXT NOT NULL,
                meal_type TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                items_json TEXT NOT NULL,
                calories REAL NOT NULL,
                protein REAL NOT NULL,
                carbs REAL NOT NULL,
                fats REAL NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )


def normalize_text(text: str) -> str:
    return text.translate(ARABIC_DIGITS).strip()


def extract_qty_and_unit(segment: str, food: dict) -> tuple[float, str]:
    text = normalize_text(segment)
    qty = 1.0

    if re.search(r"ربع", text):
        qty = 0.25
    elif re.search(r"نص|نصف", text):
        qty = 0.5
    elif re.search(r"تلات تربع|ثلاثة أرباع", text):
        qty = 0.75
    elif re.search(r"معلقتين|رغيفين|بيضتين|كوبايتين|طبقين|قطعتين|صابعين|قرصين", text):
        qty = 2.0
    else:
        match = re.search(r"(\d+(?:\.\d+)?)", text)
        if match:
            qty = float(match.group(1))

    unit = food["unit"]
    if re.search(r"طبق", text) and food.get("bowl"):
        qty = qty * food["bowl"]
        if re.search(r"كبير", text):
            qty *= 1.3
        if re.search(r"صغير", text):
            qty *= 0.7
        unit = f"طبق (~{round(qty)} معالق)"
    elif re.search(r"معلقة صغيرة", text) and food["unit"] == "معلقة كبيرة":
        qty *= 0.35
        unit = "معلقة صغيرة"

    qty_str = str(int(qty)) if qty.is_integer() else f"{qty:.1f}"
    return qty, f"{qty_str} {unit}"


def parse_locally(raw_text: str) -> list[dict]:
    parts = [
        p.strip()
        for p in re.split(r",|،|\+|\s+و\s+|\s+مع\s+|\s+جنبهم\s+|\s+جنبها\s+|\n", raw_text)
        if p.strip()
    ]
    items = []

    for part in parts:
        matched = None
        best_len = 0
        for food in EGYPTIAN_FOOD_DB:
            for kw in food["keywords"]:
                if kw in part and len(kw) > best_len:
                    matched = food
                    best_len = len(kw)

        if matched:
            qty, measure = extract_qty_and_unit(part, matched)
            items.append(
                {
                    "name": part,
                    "measure": measure,
                    "calories": round(matched["cal"] * qty, 1),
                    "protein": round(matched["p"] * qty, 1),
                    "carbs": round(matched["c"] * qty, 1),
                    "fats": round(matched["f"] * qty, 1),
                }
            )
        else:
            items.append(
                {
                    "name": part,
                    "measure": "حصة تقديرية",
                    "calories": 150.0,
                    "protein": 5.0,
                    "carbs": 20.0,
                    "fats": 5.0,
                }
            )
    return items


def parse_with_gemini(raw_text: str, api_key: str) -> list[dict]:
    prompt = (
        f'أنت خبير تغذية مصري. حلل الوجبة التالية المكتوبة باللهجة المصرية بالمقاييس المنزلية: "{raw_text}". '
        'أعد النتيجة بصيغة JSON Array فقط بدون أي نص إضافي أو Markdown، بحيث يحتوي كل عنصر على: '
        '{"name": "اسم الصنف", "measure": "الكمية بالمقياس المنزلي", "calories": رقم, "protein": رقم, "carbs": رقم, "fats": رقم}'
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    req = request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")

    with request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    text = data["candidates"][0]["content"]["parts"][0]["text"]
    cleaned = re.sub(r"```json|```", "", text).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, list) or not parsed:
        raise ValueError("Invalid Gemini output")
    return parsed


def save_meal(entry_date: str, meal_type: str, raw_text: str, items: list[dict]) -> None:
    cal = sum(float(i.get("calories", 0)) for i in items)
    prot = sum(float(i.get("protein", 0)) for i in items)
    carbs = sum(float(i.get("carbs", 0)) for i in items)
    fats = sum(float(i.get("fats", 0)) for i in items)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO meals (entry_date, meal_type, raw_text, items_json, calories, protein, carbs, fats, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_date,
                meal_type,
                raw_text,
                json.dumps(items, ensure_ascii=False),
                cal,
                prot,
                carbs,
                fats,
                datetime.now().isoformat(),
            ),
        )


def fetch_meals_df() -> pd.DataFrame:
    with sqlite3.connect(DB_PATH) as conn:
        df = pd.read_sql_query("SELECT * FROM meals ORDER BY entry_date DESC, id DESC", conn)
    return df


def delete_meal(meal_id: int) -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM meals WHERE id = ?", (meal_id,))


init_db()

with st.sidebar:
    st.header("⚙️ إعدادات Yummy")
    goal_cal = st.number_input("هدف السعرات اليومي", min_value=800, max_value=6000, value=2000, step=50)
    c1, c2, c3 = st.columns(3)
    goal_prot = c1.number_input("بروتين", min_value=20, max_value=400, value=120, step=5)
    goal_carb = c2.number_input("كارب", min_value=20, max_value=700, value=230, step=5)
    goal_fat = c3.number_input("دهون", min_value=10, max_value=250, value=65, step=5)

    default_key = os.getenv("GEMINI_API_KEY", "")
    gemini_key = st.text_input(
        "مفتاح Gemini API (اختياري)",
        value=default_key,
        type="password",
        help="في Streamlit Cloud أضفه في Secrets باسم GEMINI_API_KEY",
    )

    with st.expander("📏 دليل المقاييس المنزلية"):
        guide_df = pd.DataFrame(
            [
                {"المقياس": "رغيف بلدي", "التقدير": "~100 جم (270 سعر)"},
                {"المقياس": "معلقة كبيرة", "التقدير": "~15 جم / مل"},
                {"المقياس": "معلقة صغيرة", "التقدير": "~5 جم / مل"},
                {"المقياس": "مغرفة", "التقدير": "~120 جم / مل"},
                {"المقياس": "طبق وسط", "التقدير": "~200-250 جم"},
                {"المقياس": "كوباية", "التقدير": "~240 مل"},
            ]
        )
        st.dataframe(guide_df, use_container_width=True, hide_index=True)

st.title("🥗 Yummy")
st.caption("تتبع الأكل المصري بالكتابة الحرة والمقاييس المنزلية — موبايل وكمبيوتر")

df_all = fetch_meals_df()

tab_today, tab_reports = st.tabs(["📝 إدخال اليوم والوجبات", "📊 التقارير (يومي / أسبوعي / شهري)"])

with tab_today:
    col_input, col_summary = st.columns([1.25, 1], gap="large")

    with col_input:
        st.subheader("أكلت إيه النهاردة؟")
        c_date, c_type = st.columns(2)
        selected_date = c_date.date_input("التاريخ", value=datetime.now().date())
        meal_type = c_type.selectbox("نوع الوجبة", ["فطار", "غداء", "عشاء", "سناك"])

        if "draft_meal" not in st.session_state:
            st.session_state.draft_meal = ""

        ex_cols = st.columns(4)
        examples = [
            ("فطار مصري", "رغيف بلدي و 4 معالق فول ومعلقة زيت وبيضة مسلوقة"),
            ("غداء بيتي", "طبق رز وسط وربع فرخة مشوية وطبق سلطة"),
            ("كشري", "طبق كشري وسط"),
            ("عشاء خفيف", "كوباية شاي بلبن بمعلقتين سكر و 2 بقسماط"),
        ]
        for col, (label, sample) in zip(ex_cols, examples):
            if col.button(label, use_container_width=True):
                st.session_state.draft_meal = sample

        raw_text = st.text_area(
            "اكتب وجبتك بالمصري",
            value=st.session_state.draft_meal,
            height=110,
            placeholder="مثلاً: نص رغيف بلدي + 3 معالق كبار فول مدمس + معلقة صغيرة زيت زيتون",
        )

        if st.button("احسب السعرات واحفظ الوجبة ➕", type="primary", use_container_width=True):
            if not raw_text.strip():
                st.warning("من فضلك اكتب الوجبة الأول.")
            else:
                items = None
                source_label = "القاموس المصري المدمج"
                if gemini_key.strip():
                    try:
                        with st.spinner("جاري التحليل عبر Gemini..."):
                            items = parse_with_gemini(raw_text.strip(), gemini_key.strip())
                        source_label = "Gemini AI"
                    except (error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError):
                        items = parse_locally(raw_text.strip())
                        source_label = "القاموس المصري المدمج (بديل تلقائي)"
                else:
                    items = parse_locally(raw_text.strip())

                save_meal(selected_date.isoformat(), meal_type, raw_text.strip(), items)
                st.session_state.draft_meal = ""
                st.success(f"تم حفظ الوجبة وتحليلها بواسطة: {source_label}")
                st.rerun()

    with col_summary:
        st.subheader(f"ملخص يوم {selected_date.isoformat()}")
        day_df = df_all[df_all["entry_date"] == selected_date.isoformat()] if not df_all.empty else pd.DataFrame()

        day_cal = float(day_df["calories"].sum()) if not day_df.empty else 0.0
        day_prot = float(day_df["protein"].sum()) if not day_df.empty else 0.0
        day_carb = float(day_df["carbs"].sum()) if not day_df.empty else 0.0
        day_fat = float(day_df["fats"].sum()) if not day_df.empty else 0.0

        st.metric("إجمالي السعرات", f"{round(day_cal)} / {goal_cal} سعر")
        st.progress(min(day_cal / max(goal_cal, 1), 1.0))

        m1, m2, m3 = st.columns(3)
        m1.metric("بروتين", f"{day_prot:.1f} جم", f"الهدف {goal_prot}")
        m2.metric("كارب", f"{day_carb:.1f} جم", f"الهدف {goal_carb}")
        m3.metric("دهون", f"{day_fat:.1f} جم", f"الهدف {goal_fat}")

    st.divider()
    st.subheader("وجبات اليوم المسجلة")

    if day_df.empty:
        st.info("مفيش وجبات متسجلة في التاريخ ده لسه.")
    else:
        for _, row in day_df.iterrows():
            with st.expander(f"{row['meal_type']} — {round(row['calories'])} سعر | \"{row['raw_text']}\"", expanded=True):
                items = json.loads(row["items_json"])
                items_df = pd.DataFrame(items).rename(
                    columns={
                        "name": "الصنف",
                        "measure": "المقياس المنزلي",
                        "calories": "السعرات",
                        "protein": "بروتين (جم)",
                        "carbs": "كارب (جم)",
                        "fats": "دهون (جم)",
                    }
                )
                st.dataframe(items_df, use_container_width=True, hide_index=True)
                if st.button("حذف الوجبة 🗑️", key=f"del_{row['id']}"):
                    delete_meal(int(row["id"]))
                    st.rerun()

with tab_reports:
    if df_all.empty:
        st.info("سجّل بعض الوجبات أولاً لتظهر التقارير اليومية والأسبوعية والشهرية.")
    else:
        period = st.radio(
            "اختر نوع التقرير",
            ["يومي (آخر 7 أيام)", "أسبوعي (آخر 4 أسابيع)", "شهري (آخر 6 شهور)"],
            horizontal=True,
        )

        today = datetime.now().date()
        work_df = df_all.copy()
        work_df["dt"] = pd.to_datetime(work_df["entry_date"]).dt.date

        if period.startswith("يومي"):
            start_d = today - timedelta(days=6)
            filtered = work_df[work_df["dt"] >= start_d]
            grouped = (
                filtered.groupby("entry_date", as_index=False)[["calories", "protein", "carbs", "fats"]]
                .sum()
                .sort_values("entry_date")
            )
            x_col = "entry_date"
        elif period.startswith("أسبوعي"):
            start_d = today - timedelta(days=27)
            filtered = work_df[work_df["dt"] >= start_d].copy()
            filtered["week"] = pd.to_datetime(filtered["entry_date"]).dt.to_period("W").astype(str)
            grouped = (
                filtered.groupby("week", as_index=False)[["calories", "protein", "carbs", "fats"]]
                .sum()
                .sort_values("week")
            )
            x_col = "week"
        else:
            start_d = today - timedelta(days=180)
            filtered = work_df[work_df["dt"] >= start_d].copy()
            filtered["month"] = pd.to_datetime(filtered["entry_date"]).dt.to_period("M").astype(str)
            grouped = (
                filtered.groupby("month", as_index=False)[["calories", "protein", "carbs", "fats"]]
                .sum()
                .sort_values("month")
            )
            x_col = "month"

        r1, r2, r3 = st.columns(3)
        avg_cal = grouped["calories"].mean() if not grouped.empty else 0.0
        r1.metric("متوسط السعرات", f"{round(avg_cal)} سعر")
        r2.metric("إجمالي البروتين", f"{filtered['protein'].sum():.1f} جم")
        r3.metric("عدد الوجبات", f"{len(filtered)} وجبة")

        if not grouped.empty:
            st.bar_chart(grouped.set_index(x_col)["calories"], height=300)
            st.dataframe(grouped, use_container_width=True, hide_index=True)
