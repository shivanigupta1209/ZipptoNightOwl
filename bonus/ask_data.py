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
st.title("Zippto Night Owl report")
st.caption("Cleaned, delivered-order results for the eight-week launch window. Use the filters to explore the report, or ask a metric question below.")

if not FACT.exists():
    st.error("The report fact is missing. Run `python analysis_reports/build_model_fact.py` from the project root first.")
    st.stop()

try:
    fact = load_fact()
except Exception as exc:
    st.error(f"The report fact needs rebuilding: {exc}")
    st.stop()

st.sidebar.header("Report filters")
city_options = ["All cities"] + sorted(fact["city"].dropna().unique().tolist())
week_values = sorted(fact["week_start"].dropna().unique().tolist())
week_options = ["All weeks"] + [pd.Timestamp(value).strftime("%Y-%m-%d") for value in week_values]
band_options = ["All hours", "Night 00-03", "Day 04-23"]
group_options = ["All groups"] + sorted(fact["experiment_group"].dropna().unique().tolist())

city_choice = st.sidebar.selectbox("City", city_options)
week_choice = st.sidebar.selectbox(
    "Week", week_options,
    format_func=lambda value: value if value == "All weeks" else f"Week of {pd.Timestamp(value):%d %b}",
)
band_choice = st.sidebar.selectbox("Hour band", band_options)
group_choice = st.sidebar.selectbox("Experiment group", group_options)

view = fact
if city_choice != "All cities":
    view = view.loc[view["city"].eq(city_choice)]
if week_choice != "All weeks":
    view = view.loc[view["week_start"].eq(pd.Timestamp(week_choice))]
if band_choice != "All hours":
    view = view.loc[view["hour_band"].eq(band_choice)]
if group_choice != "All groups":
    view = view.loc[view["experiment_group"].eq(group_choice)]

order_total = int(view["orders"].sum())
if order_total:
    net_gmv = float(view["net_gmv"].sum())
    aov = float(view["gmv"].sum() / order_total)
    margin = float(view["contribution_after_store_cost"].sum() / order_total)
    timed = int(view["timed_orders"].sum())
    on_time = float(view["on_time_orders"].sum() / timed * 100) if timed else None
    night = view.loc[view["hour"].lt(4)]
    customer_nights = night.groupby("customer_id")["orders"].sum()
    repeat = float(customer_nights.ge(2).mean() * 100) if len(customer_nights) else None
else:
    net_gmv = aov = margin = 0.0
    on_time = repeat = None

tabs = st.tabs([
    "Overview", "Deep dive", "Details & insights", "City drill-through",
    "Week drill-through", "Experiment", "Forecast", "Ask the data",
])

with tabs[0]:
    st.subheader("Performance")
    kpis_top = st.columns(3)
    kpis_top[0].metric("Delivered orders", f"{order_total:,}")
    kpis_top[1].metric("Net GMV (INR)", f"₹{net_gmv:,.0f}")
    kpis_top[2].metric("AOV (INR)", f"₹{aov:,.0f}")
    kpis_bottom = st.columns(3)
    kpis_bottom[0].metric("Contribution / order", f"₹{margin:,.2f}")
    kpis_bottom[1].metric("On-time", "—" if on_time is None else f"{on_time:.1f}%")
    kpis_bottom[2].metric("Night repeat", "—" if repeat is None else f"{repeat:.1f}%")
    hourly = view.groupby("hour")["orders"].sum().reindex(range(24), fill_value=0)
    st.markdown("**Orders by hour (IST)**")
    st.bar_chart(hourly)

with tabs[1]:
    st.subheader("Orders by city and hour band")
    city_band = view.groupby(["city", "hour_band"])["orders"].sum().unstack(fill_value=0)
    st.bar_chart(city_band)
    st.markdown("**Contribution per order by city and hour band**")
    hourly_margin = view.groupby(["city", "hour_band"], as_index=False).agg(
        orders=("orders", "sum"),
        contribution=("contribution_after_store_cost", "sum"),
    )
    hourly_margin["contribution_per_order"] = hourly_margin["contribution"] / hourly_margin["orders"]
    st.dataframe(hourly_margin, hide_index=True, use_container_width=True)

with tabs[2]:
    st.subheader("Details & insights")
    margin_table = view.groupby(["city", "hour_band"], as_index=False).agg(
        orders=("orders", "sum"),
        net_gmv=("net_gmv", "sum"),
        contribution=("contribution_after_store_cost", "sum"),
    )
    margin_table["contribution_per_order"] = margin_table["contribution"] / margin_table["orders"]
    st.dataframe(margin_table, hide_index=True, use_container_width=True)

with tabs[3]:
    st.subheader("City drill-through")
    drill_city = st.selectbox("Choose city", sorted(fact["city"].unique()), key="drill_city")
    city_view = view.loc[view["city"].eq(drill_city)]
    st.bar_chart(city_view.groupby("hour")["orders"].sum().reindex(range(24), fill_value=0))
    st.dataframe(city_view.groupby(["week_start", "hour_band"], as_index=False).agg(
        orders=("orders", "sum"), contribution=("contribution_after_store_cost", "sum")
    ), hide_index=True, use_container_width=True)

with tabs[4]:
    st.subheader("Week drill-through")
    drill_week = st.selectbox("Choose week", week_options[1:], key="drill_week")
    week_view = view.loc[view["week_start"].eq(pd.Timestamp(drill_week))]
    st.line_chart(week_view.groupby(["date", "hour_band"])["orders"].sum().unstack(fill_value=0))
    st.dataframe(week_view.groupby(["city", "hour_band"], as_index=False).agg(
        orders=("orders", "sum"), contribution=("contribution_after_store_cost", "sum")
    ), hide_index=True, use_container_width=True)

with tabs[5]:
    st.subheader("Experiment readout")
    effects_path = ROOT / "outputs" / "experiment" / "treatment_effects.csv"
    weekly_path = ROOT / "outputs" / "experiment" / "weekly_novelty.csv"
    if effects_path.exists():
        st.dataframe(pd.read_csv(effects_path), hide_index=True, use_container_width=True)
    else:
        st.info("Run python experiments/readout.py to create the experiment results.")
    if weekly_path.exists():
        weekly = pd.read_csv(weekly_path)
        if {"week", "control_orders_per_user", "free_delivery_orders_per_user"}.issubset(weekly.columns):
            st.line_chart(weekly.set_index("week")[["control_orders_per_user", "free_delivery_orders_per_user"]])

with tabs[6]:
    st.subheader("Four-week night demand forecast")
    forecast_path = ROOT / "outputs" / "forecast" / "night_demand_forecast_4_weeks.csv"
    if forecast_path.exists():
        forecast = pd.read_csv(forecast_path, parse_dates=["date"])
        st.line_chart(forecast.pivot(index="date", columns="city", values="forecast_orders"))
        metrics_path = ROOT / "outputs" / "forecast" / "forecast_metrics.json"
        if metrics_path.exists():
            st.json(pd.read_json(metrics_path, typ="series").to_dict())
    else:
        st.info("Forecast output is not present in the repository.")

with tabs[7]:
    st.subheader("Ask the data")
    st.caption("Try: What was night margin in Hyderabad? · How many daytime orders in week 3 for control? · What was on-time percentage in Mumbai at night? · What was night repeat rate?")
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
