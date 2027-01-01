import re
import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st


st.set_page_config(page_title="Factory Dashboard", layout="wide")


@st.cache_data
def load():
    sql = (Path(__file__).parent / "factory.sql").read_text(encoding="utf-8-sig")
    sql = re.sub(r"(?im)^\s*(CREATE DATABASE|USE)\b[^;]*;", "", sql)  # MySQL lines
    db = sqlite3.connect(":memory:")
    db.create_function("DATE_FORMAT", 2, lambda d, f: d[:7])
    db.executescript(sql)
    prod = pd.read_sql("SELECT * FROM production JOIN machines USING(machine_id)", db)
    down = pd.read_sql("SELECT * FROM downtime JOIN machines USING(machine_id)", db)
    db.close()
    prod["date"] = pd.to_datetime(prod.pop("prod_date"))
    down["date"] = pd.to_datetime(down.pop("down_date"))
    return prod, down


prod, down = load()

NAVY, AMBER, TEAL, CORAL, VIOLET = "#14304F", "#F5A800", "#0F9D8A", "#E4572E", "#6C4AB6"

st.markdown(f"""
<style>
.banner {{background:{NAVY}; color:#fff; padding:22px 26px 18px; border-radius:14px 14px 0 0;}}
.banner h1 {{color:#fff; margin:0; padding:0; font-size:2rem;}}
.banner p {{margin:6px 0 0; opacity:.85;}}
.stripe {{height:10px; margin-bottom:14px; border-radius:0 0 6px 6px;
  background:repeating-linear-gradient(45deg,{AMBER} 0 14px,#222 14px 28px);}}
.kpis {{display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; margin:8px 0 18px;}}
.kpi {{color:#fff; border-radius:12px; padding:16px 18px;}}
.kpi span {{display:block; font-size:.9rem;}}
.kpi b {{font-size:1.9rem;}}
div[data-baseweb="tab-list"] {{gap:8px; background:{NAVY}; padding:8px; border-radius:12px; flex-wrap:wrap;}}
button[data-baseweb="tab"] {{color:#fff; border-radius:8px; padding:6px 18px; height:auto;}}
button[data-baseweb="tab"] p {{font-weight:600;}}
button[data-baseweb="tab"][aria-selected="true"] {{background:{AMBER}; color:#111;}}
div[data-baseweb="tab-highlight"], div[data-baseweb="tab-border"] {{display:none;}}
section[data-testid="stSidebar"] {{border-right:6px solid {AMBER};}}
.stButton button, .stDownloadButton button {{background:{AMBER}; color:#111; border:0; font-weight:600;}}
</style>
<div class="banner"><h1>🏭 Factory Dashboard</h1><p>Production, quality and downtime in one place</p></div>
<div class="stripe"></div>
""", unsafe_allow_html=True)

st.sidebar.header("Filters")
line = st.sidebar.selectbox("Line (dropdown)", ["All"] + sorted(prod.line_name.unique()), key="line")
machines = st.sidebar.multiselect("Machines", sorted(prod.machine_name.unique()), key="machines")
shift = st.sidebar.radio("Shift (production only)", ["All", "Morning", "Evening", "Night"], key="shift")
lo, hi = prod.date.min().date(), prod.date.max().date()
dates = st.sidebar.slider("Date range", lo, hi, (lo, hi), key="dates")
minutes = st.sidebar.slider("Minimum downtime minutes", 0, int(down.minutes_lost.max()), 0, key="minutes")
search = st.sidebar.text_input("Search", key="search").strip().lower()


def reset():
    for k in ["line", "machines", "shift", "dates", "minutes", "search"]:
        del st.session_state[k]


st.sidebar.button("Reset filters", on_click=reset)


def apply(df):
    df = df[df.date.between(pd.Timestamp(dates[0]), pd.Timestamp(dates[1]))]
    if line != "All":
        df = df[df.line_name == line]
    if machines:
        df = df[df.machine_name.isin(machines)]
    if shift != "All" and "shift" in df:
        df = df[df["shift"] == shift]
    if search:
        text = df.astype(str).agg(" ".join, axis=1).str.lower()
        df = df[text.str.contains(search, regex=False)]
    return df


p, d = apply(prod), apply(down)
d = d[d.minutes_lost >= minutes]


def pct(a, b):
    return round(a * 100 / b, 2) if b else 0


def cards(items):
    html = "".join(
        f'<div class="kpi" style="background:{color}"><span>{label}</span><b>{value}</b></div>'
        for label, value, color in items
    )
    st.markdown(f'<div class="kpis">{html}</div>', unsafe_allow_html=True)


def chart(box, title, data, color, kind="bar"):
    box.subheader(title)
    if data.empty:
        box.info("No data for these filters. Try Reset filters.")
    elif kind == "line":
        box.line_chart(data, color=color)
    else:
        box.bar_chart(data, color=color)


def table(df, name):
    st.write(f"{len(df)} records")
    st.dataframe(df, height=400, hide_index=True)
    st.download_button("Download CSV", df.to_csv(index=False), f"{name}.csv", "text/csv", key=name)


# Menu bar
home, production, downtime, data = st.tabs(["🏠 Home", "⚙️ Production", "⏱️ Downtime", "📋 Data"])

shift_totals = p.groupby("shift")[["defective_units", "produced_units"]].sum()
defects = shift_totals.defective_units * 100 / shift_totals.produced_units
monthly = p.groupby(p.date.dt.strftime("%Y-%m")).produced_units.sum()

with home:
    cards([
        ("Units produced", f"{p.produced_units.sum():,}", NAVY),
        ("Target achieved", f"{pct(p.produced_units.sum(), p.target_units.sum())}%", "#0B7A6B"),
        ("Defect rate", f"{pct(p.defective_units.sum(), p.produced_units.sum())}%", "#B93E1B"),
        ("Downtime (min)", f"{d.minutes_lost.sum():,}", VIOLET),
    ])
    left, right = st.columns(2)
    chart(left, "Monthly production (units)", monthly, TEAL, "line")
    chart(right, "Downtime by reason (min)", d.groupby("reason").minutes_lost.sum(), CORAL)

with production:
    left, right = st.columns(2)
    chart(left, "Monthly production (units)", monthly, TEAL)
    chart(right, "Defect rate by shift (%)", defects, CORAL)

with downtime:
    left, right = st.columns(2)
    chart(left, "Downtime by machine (min)", d.groupby("machine_name").minutes_lost.sum(), VIOLET)
    chart(right, "Downtime by reason (min)", d.groupby("reason").minutes_lost.sum(), AMBER)

with data:
    st.subheader("Production records")
    table(p, "production")
    st.subheader("Downtime records")
    table(d, "downtime")
