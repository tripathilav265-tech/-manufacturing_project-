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

st.title("Factory Dashboard")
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


c1, c2, c3, c4 = st.columns(4)
c1.metric("Units produced", f"{p.produced_units.sum():,}")
c2.metric("Target achieved", f"{pct(p.produced_units.sum(), p.target_units.sum())}%")
c3.metric("Defect rate", f"{pct(p.defective_units.sum(), p.produced_units.sum())}%")
c4.metric("Downtime (min)", f"{d.minutes_lost.sum():,}")

left, right = st.columns(2)
left.subheader("Downtime by machine (min)")
left.bar_chart(d.groupby("machine_name").minutes_lost.sum())
right.subheader("Downtime by reason (min)")
right.bar_chart(d.groupby("reason").minutes_lost.sum())

left.subheader("Defect rate by shift (%)")
s = p.groupby("shift")[["defective_units", "produced_units"]].sum()
left.bar_chart(s.defective_units * 100 / s.produced_units)
right.subheader("Monthly production (units)")
right.line_chart(p.groupby(p.date.dt.strftime("%Y-%m")).produced_units.sum())

for tab, df, name in zip(st.tabs(["Production", "Downtime"]), [p, d], ["production", "downtime"]):
    with tab:
        st.write(f"{len(df)} records")
        st.dataframe(df, height=400, hide_index=True)
        st.download_button("Download CSV", df.to_csv(index=False), f"{name}.csv", "text/csv")
