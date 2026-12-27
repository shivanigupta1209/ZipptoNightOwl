"""Small local, query-backed chat for the Zippto post-launch report fact."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
FACT = ROOT / "outputs" / "report" / "order_activity.csv"
LAUNCH = pd.Timestamp("2026-09-28")

CITY_ALIASES = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}


def parse_filters(question: str, data: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    text = question.casefold()
    filtered = data
    labels: list[str] = []
    for alias, city in CITY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", text):
            filtered = filtered.loc[filtered["city"].eq(city)]
            labels.append(f"city={city}")
            break

    if any(word in text for word in ("night", "overnight", "midnight")):
        filtered = filtered.loc[filtered["hour_band"].eq("Night 00-03")]
        labels.append("hour=00:00–03:59 IST")
    elif any(word in text for word in ("daytime", "day orders", "day shift")):
        filtered = filtered.loc[filtered["hour_band"].eq("Day 04-23")]
        labels.append("hour=04:00–23:59 IST")

    week_match = re.search(r"\bweek\s*(\d{1,2})\b", text)
    if week_match:
        week_number = int(week_match.group(1))
        week_start = LAUNCH + pd.Timedelta(days=7 * (week_number - 1))
        filtered = filtered.loc[filtered["week_start"].eq(week_start)]
        labels.append(f"week={week_number} ({week_start:%Y-%m-%d})")

    group = "free_delivery" if any(x in text for x in ("free delivery", "treatment")) else None
    if "control" in text:
        group = "control"
    if group:
        filtered = filtered.loc[filtered["experiment_group"].eq(group)]
        labels.append(f"group={group}")
    return filtered, labels


def answer(question: str, data: pd.DataFrame) -> tuple[str, str]:
    text = question.casefold()
    frame, filters = parse_filters(question, data)
    filter_text = ", ".join(filters) if filters else "all cities, weeks, hours, and experiment groups"
    if frame.empty:
        return "No rows match those filters. Try another city, week, or experiment group.", filter_text

    if "repeat" in text:
        night = frame.loc[frame["hour"].lt(4)]
        counts = night.groupby("customer_id")["orders"].sum()
        if counts.empty:
            return "There are no night orders in this selection.", filter_text
        repeat_rate = counts.ge(2).mean() * 100
        return f"{repeat_rate:.2f}% of night-ordering customers placed at least two night orders in this selection ({int(counts.ge(2).sum()):,} of {len(counts):,}).", filter_text
    if "on-time" in text or "on time" in text or "ontime" in text:
        timed_orders = frame["timed_orders"].sum()
        if not timed_orders:
            return "There are no orders with a recorded delivery time in this selection.", filter_text
        value = frame["on_time_orders"].sum() / timed_orders * 100
        return f"On-time delivery was {value:.2f}% ({int(frame['on_time_orders'].sum()):,} of {int(timed_orders):,} orders with a recorded delivery time).", filter_text
    if "contribution" in text or "margin" in text:
        value = frame["contribution_after_store_cost"].sum() / frame["orders"].sum()
        return f"Contribution after refunds and allocated night-store costs was ₹{value:.2f} per order across {int(frame['orders'].sum()):,} orders.", filter_text
    if "aov" in text or "average order value" in text or "average order" in text:
        value = frame["gmv"].sum() / frame["orders"].sum()
        return f"Average gross order value was ₹{value:.2f} across {int(frame['orders'].sum()):,} orders.", filter_text
    if "net gmv" in text or "net sales" in text:
        return f"Net GMV after refunds was ₹{frame['net_gmv'].sum():,.2f} across {int(frame['orders'].sum()):,} orders.", filter_text
    if "gmv" in text or "revenue" in text or "sales" in text:
        return f"Gross GMV before refunds was ₹{frame['gmv'].sum():,.2f} across {int(frame['orders'].sum()):,} orders.", filter_text
    if any(word in text for word in ("order", "volume", "how many")):
        return f"There were {int(frame['orders'].sum()):,} delivered orders in this selection.", filter_text
    return "I can answer orders, gross or net GMV, AOV, contribution per order, on-time percentage, and night repeat rate. Add a city, week number, night/day, or control/free-delivery group to narrow it.", filter_text


@st.cache_data
def load_fact() -> pd.DataFrame:
    data = pd.read_csv(FACT, parse_dates=["week_start", "date"])
    needed = {
        "city", "week_start", "date", "hour", "hour_band", "experiment_group",
        "customer_id", "orders", "on_time_orders", "timed_orders", "gmv", "net_gmv",
        "contribution_after_store_cost",
    }
    missing = needed.difference(data.columns)
    if missing:
        raise ValueError("The report fact is missing " + ", ".join(sorted(missing)))
    return data


st.set_page_config(page_title="Ask Zippto data", page_icon="🌙", layout="centered")
st.title("Ask the Zippto data")
st.caption("Answers come from the cleaned, delivered-order report fact. The query scope is shown with every response.")
st.markdown("Try: **What was night margin in Hyderabad?** · **How many daytime orders in week 3 for control?** · **What was on-time percentage in Mumbai at night?** · **What was night repeat rate?**")

if not FACT.exists():
    st.error("The report fact is missing. Run `python analysis_reports/build_model_fact.py` from the project root first.")
    st.stop()

try:
    fact = load_fact()
except Exception as exc:
    st.error(f"The report fact needs rebuilding: {exc}")
    st.stop()

if "messages" not in st.session_state:
    st.session_state.messages = []
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

question = st.chat_input("Ask about orders, sales, margin, service, or repeat")
if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    response, scope = answer(question, fact)
    rendered = f"{response}\n\n**Scope:** {scope}"
    st.session_state.messages.append({"role": "assistant", "content": rendered})
    with st.chat_message("assistant"):
        st.markdown(rendered)
