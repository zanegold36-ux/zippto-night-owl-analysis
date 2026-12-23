"""Interactive Streamlit dashboard for the Zippto Night Owl project."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from analysis_engine import LAUNCH, run_analysis
from download_dataset import download_dataset
from make_report import build_reports


PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
DEFAULT_DATA_DIR = PROJECT_DIR.parent / "1797833337810-zippto_night_owl_v1.1"
DATA_DIR = Path(os.environ.get("ZIPPTO_DATA_DIR", DEFAULT_DATA_DIR))


def ensure_outputs() -> None:
    required = [
        OUTPUT_DIR / "dashboard_orders.csv.gz",
        OUTPUT_DIR / "store_night_costs.csv",
        OUTPUT_DIR / "bonus_4_week_forecast.csv",
        OUTPUT_DIR / "experiment_metrics.csv",
        OUTPUT_DIR / "randomization_checks.csv",
        OUTPUT_DIR / "experiment_weekly.csv",
    ]
    if not all(path.exists() for path in required):
        if not (DATA_DIR / "orders.csv").is_file():
            download_dataset(PROJECT_DIR / "data")
            data_dir = PROJECT_DIR / "data"
        else:
            data_dir = DATA_DIR
        result = run_analysis(data_dir, OUTPUT_DIR)
        build_reports(result, OUTPUT_DIR)


@st.cache_data
def load_outputs(output_version):
    del output_version
    orders = pd.read_csv(OUTPUT_DIR / "dashboard_orders.csv.gz", parse_dates=["created_at_ist"])
    stores = pd.read_csv(OUTPUT_DIR / "store_night_costs.csv", parse_dates=["date"])
    forecast = pd.read_csv(OUTPUT_DIR / "bonus_4_week_forecast.csv")
    experiment = pd.read_csv(OUTPUT_DIR / "experiment_metrics.csv")
    randomization = pd.read_csv(OUTPUT_DIR / "randomization_checks.csv")
    weekly_experiment = pd.read_csv(OUTPUT_DIR / "experiment_weekly.csv")
    orders["experiment_group"] = orders["experiment_group"].fillna("unassigned")
    stores["week_number"] = ((stores["date"] - pd.Timestamp(LAUNCH.date())).dt.days // 7) + 1
    return orders, stores, forecast, experiment, randomization, weekly_experiment


def _selection(frame: pd.DataFrame, cities, bands, weeks, groups) -> pd.DataFrame:
    result = frame.loc[
        frame["city"].isin(cities)
        & frame["hour_band"].isin(bands)
        & frame["week_label"].isin(weeks)
    ].copy()
    if "All" not in groups:
        result = result.loc[result["experiment_group"].isin(groups)].copy()
    return result


def _repeat_rate(frame: pd.DataFrame) -> float:
    if frame.empty:
        return 0.0
    counts = frame.groupby("customer_id")["order_id"].count()
    return float((counts >= 2).mean() * 100)


def _answer_chat(question: str, filtered: pd.DataFrame, forecast: pd.DataFrame) -> str:
    text = question.lower()
    if "forecast" in text or "predict" in text:
        total = forecast.loc[forecast["week_label"] == "Four-week forecast total"]
        if total.empty:
            return "Forecast output is not available yet."
        row = total.iloc[0]
        return (
            f"Four-week night demand forecast: {row['forecast_night_orders']:,.0f} orders "
            f"(approx. 95% prediction range {row['prediction_interval_95_low']:,.0f}–"
            f"{row['prediction_interval_95_high']:,.0f}). This is an exploratory trend estimate."
        )
    if "repeat" in text:
        return f"Repeat rate in the selected data is {_repeat_rate(filtered):.2f}%."
    if "margin" in text or "profitable" in text or "profit" in text:
        if filtered.empty:
            return "No orders match the current filters."
        margin = filtered["dashboard_margin"].sum() / len(filtered)
        return f"Fully loaded contribution margin is INR {margin:,.2f} per selected order."
    if "aov" in text or "average order" in text:
        if filtered.empty:
            return "No orders match the current filters."
        return f"Average gross order value is INR {filtered['gmv'].mean():,.2f}."
    if "order" in text or "demand" in text:
        if "night" in text:
            number = int((filtered["is_night"] == 1).sum())
            return f"There are {number:,} night orders in the selected data."
        return f"There are {len(filtered):,} orders in the selected data."
    return (
        "I can answer supported questions about night orders, margin, AOV, repeat rate, "
        "and the four-week forecast. Try: 'What is night margin?'"
    )


st.set_page_config(page_title="Zippto Night Owl", page_icon="🌙", layout="wide")
st.markdown(
    f"<style>{(PROJECT_DIR / 'dashboard.css').read_text(encoding='utf-8')}</style>",
    unsafe_allow_html=True,
)
st.markdown(
    """
    <nav class="app-navbar" aria-label="Zippto dashboard">
      <div class="nav-brand">
        <span class="nav-mark">z</span>
        <span class="nav-brand-copy">
          <strong>ZIPPTO</strong>
          <small>NIGHT OWL <i>/</i> ANALYTICS</small>
        </span>
      </div>
      <div class="nav-meta">
        <span class="nav-live-dot"></span>
        <span class="nav-status">LAUNCH COHORT</span>
        <span class="nav-divider"></span>
        <strong>00:00 — 04:00 IST</strong>
      </div>
    </nav>
    """,
    unsafe_allow_html=True,
)

try:
    ensure_outputs()
    output_version = tuple(
        (path.name, path.stat().st_mtime_ns)
        for path in [
            OUTPUT_DIR / "dashboard_orders.csv.gz",
            OUTPUT_DIR / "store_night_costs.csv",
            OUTPUT_DIR / "bonus_4_week_forecast.csv",
            OUTPUT_DIR / "experiment_metrics.csv",
            OUTPUT_DIR / "randomization_checks.csv",
            OUTPUT_DIR / "experiment_weekly.csv",
        ]
    )
    (
        all_orders,
        store_costs,
        forecast,
        experiment_metrics,
        randomization_checks,
        experiment_weekly,
    ) = load_outputs(output_version)
except (FileNotFoundError, ValueError, OSError) as error:
    st.error(f"Could not load the analysis dataset: {error}")
    st.info("Set ZIPPTO_DATA_DIR to the directory containing the supplied CSV and JSON files.")
    st.stop()

st.markdown(
    """
    <section class="hero-shell">
      <div class="hero-kicker"><span></span> Zippto · Night Owl Intelligence</div>
      <div class="hero-row">
        <div>
          <h1 class="hero-title">The night shift.<br><em>By the numbers.</em></h1>
          <p class="hero-copy">Are late-night orders making or losing money? Explore cleaned delivery
          economics, customer behavior, and the free-delivery experiment across the 8-week launch.</p>
        </div>
        <div class="hero-badge">MIDNIGHT<br>TO 4 AM IST</div>
      </div>
    </section>
    """,
    unsafe_allow_html=True,
)

all_cities = sorted(all_orders["city"].dropna().unique())
all_bands = ["Night", "Early morning", "Day", "Late evening"]
store_weeks = {
    f"Launch week {week:02d}" for week in store_costs["week_number"].unique()
}
all_weeks = sorted(
    set(all_orders["week_label"].dropna().unique()) | store_weeks,
    key=lambda label: int(label.rsplit(" ", 1)[-1]),
)
all_groups = ["All"] + sorted(all_orders["experiment_group"].dropna().unique())

with st.sidebar:
    st.markdown('<div class="section-eyebrow">Explore the data</div>', unsafe_allow_html=True)
    st.header("Dashboard filters")
    selected_cities = st.multiselect("City", all_cities, default=all_cities)
    selected_bands = st.multiselect("Hour band", all_bands, default=all_bands)
    selected_weeks = st.multiselect("Week since launch", all_weeks, default=all_weeks)
    selected_groups = st.multiselect("Experiment group", all_groups, default=["All"])
    st.caption("Night is 00:00–03:59 IST; the 04:00 hour is day.")
    st.caption("Filters update the dashboard and order explorer.")

base_scope = all_orders.loc[
    all_orders["city"].isin(selected_cities)
    & all_orders["hour_band"].isin(selected_bands)
    & all_orders["week_label"].isin(selected_weeks)
].copy()
filtered = _selection(
    all_orders, selected_cities, selected_bands, selected_weeks, selected_groups
)

cost_scope = 0.0
night_order_count_scope = int((base_scope["is_night"] == 1).sum())
if "Night" in selected_bands and selected_weeks and selected_cities:
    week_numbers = {int(label.rsplit(" ", 1)[-1]) for label in selected_weeks}
    cost_scope = float(
        store_costs.loc[
            store_costs["city"].isin(selected_cities)
            & store_costs["week_number"].isin(week_numbers),
            "cost_inr",
        ].sum()
    )
cost_per_night_order = (
    cost_scope / night_order_count_scope if night_order_count_scope else 0.0
)
filtered["dashboard_margin"] = filtered["variable_margin"] - (
    filtered["is_night"] * cost_per_night_order
)

overview_tab, experiment_tab, explorer_tab, ask_tab = st.tabs(
    ["Overview", "Experiment", "City & Orders", "Ask the data"]
)

with overview_tab:
    st.markdown(
        '<div class="section-eyebrow">Launch performance · selected filters</div>',
        unsafe_allow_html=True,
    )
    if filtered.empty:
        st.warning("No delivered orders match these filters.")
    else:
        order_count = len(filtered)
        gross_gmv = float(filtered["gmv"].sum())
        average_order_value = gross_gmv / order_count
        full_margin_per_order = float(filtered["dashboard_margin"].sum() / order_count)
        on_time_pct = float(filtered["on_time"].mean() * 100)
        repeat_pct = _repeat_rate(filtered)
        metric_columns = st.columns(6)
        metric_columns[0].metric("Delivered orders", f"{order_count:,}")
        metric_columns[1].metric("Gross GMV", f"INR {gross_gmv:,.0f}")
        metric_columns[2].metric("Average order", f"INR {average_order_value:,.2f}")
        metric_columns[3].metric("Margin / order", f"INR {full_margin_per_order:,.2f}")
        metric_columns[4].metric("Repeat customers", f"{repeat_pct:.2f}%")
        metric_columns[5].metric("On-time", f"{on_time_pct:.2f}%")

        by_band = filtered.groupby("hour_band", as_index=False).agg(
            orders=("order_id", "count"),
            margin=("dashboard_margin", "sum"),
        )
        by_band["margin_per_order"] = by_band["margin"] / by_band["orders"]
        by_band["hour_band"] = pd.Categorical(
            by_band["hour_band"], all_bands, ordered=True
        )
        by_band = by_band.sort_values("hour_band")

        left, right = st.columns(2)
        with left:
            st.subheader("Order mix by hour band")
            band_chart = px.bar(
                by_band,
                x="hour_band",
                y="orders",
                color="hour_band",
                text_auto=".2s",
                color_discrete_sequence=["#75e6e1", "#83a7ff", "#a78bfa", "#f0a76b"],
            )
            band_chart.update_layout(
                template="plotly_dark",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                showlegend=False,
                xaxis_title=None,
                yaxis_title="Delivered orders",
                margin=dict(l=12, r=12, t=24, b=12),
            )
            st.plotly_chart(band_chart, use_container_width=True)
        with right:
            st.subheader("Contribution margin by hour band")
            margin_chart = px.bar(
                by_band,
                x="hour_band",
                y="margin_per_order",
                color="margin_per_order",
                color_continuous_scale=["#ff7b83", "#f5b96e", "#75e6e1"],
                text_auto=".2f",
            )
            margin_chart.add_hline(y=0, line_dash="dot", line_color="#b7c5dc")
            margin_chart.update_layout(
                template="plotly_dark",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                coloraxis_showscale=False,
                xaxis_title=None,
                yaxis_title="INR per order",
                margin=dict(l=12, r=12, t=24, b=12),
            )
            st.plotly_chart(margin_chart, use_container_width=True)

        st.subheader("Watch demand move across launch weeks")
        weekly_band = filtered.groupby(
            ["week_label", "hour_band"], as_index=False
        ).agg(orders=("order_id", "count"))
        week_animation = px.bar(
            weekly_band,
            x="hour_band",
            y="orders",
            color="hour_band",
            animation_frame="week_label",
            category_orders={"hour_band": all_bands, "week_label": all_weeks},
            color_discrete_sequence=["#75e6e1", "#83a7ff", "#a78bfa", "#f0a76b"],
            range_y=[0, max(weekly_band["orders"].max() * 1.15, 1)],
            text_auto=".2s",
        )
        week_animation.update_layout(
            template="plotly_dark",
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            showlegend=False,
            xaxis_title=None,
            yaxis_title="Delivered orders",
            margin=dict(l=12, r=12, t=24, b=12),
        )
        week_animation.layout.updatemenus[0].buttons[0].args[1]["frame"]["duration"] = 650
        st.plotly_chart(week_animation, use_container_width=True)
        st.caption(
            "Use the play button or slider to compare selected hour bands week by week."
        )

with experiment_tab:
    st.markdown(
        '<div class="section-eyebrow">Free-delivery test · randomized cohort</div>',
        unsafe_allow_html=True,
    )
    st.caption(
        "Experiment results use all assigned users since launch. Sidebar filters affect the "
        "operational dashboard, not the experiment cohort."
    )
    metric_lookup = experiment_metrics.set_index("metric")
    demand = metric_lookup.loc["Night orders per assigned user"]
    fully_loaded_margin = metric_lookup.loc["Fully loaded margin per assigned user"]
    free_lift = (demand["treatment_free_delivery"] / demand["control"] - 1) * 100
    c1, c2, c3 = st.columns(3)
    c1.metric(
        "Night orders / assigned user",
        f"{demand['treatment_free_delivery']:.3f}",
        f"{demand['difference_treatment_minus_control']:+.3f} vs control",
    )
    c2.metric("Night order lift", f"{free_lift:+.2f}%", "free delivery vs control")
    c3.metric(
        "Margin change / assigned user",
        f"INR {fully_loaded_margin['difference_treatment_minus_control']:+.2f}",
        f"95% CI [{fully_loaded_margin['ci_95_low']:.2f}, "
        f"{fully_loaded_margin['ci_95_high']:.2f}]",
        delta_color="inverse",
    )

    weekly_lift = experiment_weekly.drop_duplicates("week_number").sort_values("week_number")
    lift_chart = px.line(
        weekly_lift,
        x="week_label",
        y="treatment_lift_pct",
        markers=True,
        text=weekly_lift["treatment_lift_pct"].map(lambda value: f"{value:+.1f}%"),
        color_discrete_sequence=["#75e6e1"],
    )
    lift_chart.add_hline(y=0, line_dash="dot", line_color="#b7c5dc")
    lift_chart.update_traces(
        line=dict(width=3),
        marker=dict(size=9),
        textposition="top center",
    )
    lift_chart.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis_title=None,
        yaxis_title="Free-delivery lift in night orders / user",
        margin=dict(l=12, r=12, t=24, b=12),
    )
    st.subheader("The demand lift fades over the launch")
    st.plotly_chart(lift_chart, use_container_width=True)
    st.caption("Weekly movement is descriptive; it is not a separate causal novelty-effect test.")

    with st.expander("Effect sizes, uncertainty, and randomization checks"):
        experiment_display = experiment_metrics.copy()
        experiment_display["95% CI"] = experiment_display.apply(
            lambda row: f"[{row['ci_95_low']:+,.3f}, {row['ci_95_high']:+,.3f}]",
            axis=1,
        )
        experiment_display["p-value"] = experiment_display["p_value"].map(
            lambda value: f"{value:.3g}" if pd.notna(value) else "—"
        )
        st.dataframe(
            experiment_display[
                [
                    "metric",
                    "treatment_free_delivery",
                    "control",
                    "difference_treatment_minus_control",
                    "95% CI",
                    "p-value",
                    "unit",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )
        st.dataframe(randomization_checks, use_container_width=True, hide_index=True)

with explorer_tab:
    st.markdown(
        '<div class="section-eyebrow">City economics · delivered-order detail</div>',
        unsafe_allow_html=True,
    )
    if filtered.empty:
        st.warning("No delivered orders match these filters.")
    else:
        city_table = filtered.groupby(["city", "hour_band"], as_index=False).agg(
            orders=("order_id", "count"),
            gross_gmv=("gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
            margin=("dashboard_margin", "sum"),
            on_time_pct=("on_time", "mean"),
        )
        city_table["margin_per_order"] = city_table["margin"] / city_table["orders"]
        city_table["on_time_pct"] *= 100
        st.subheader("City and hour-band drill-down")
        st.dataframe(city_table, use_container_width=True, hide_index=True)

        with st.expander("Order-level drill-down · latest 500 matching orders"):
            columns = [
                "order_id", "created_at_ist", "city", "store_id", "customer_id",
                "hour_band", "week_label", "experiment_group", "gmv", "discount",
                "refund_gmv", "net_gmv", "variable_margin", "dashboard_margin", "on_time",
            ]
            st.dataframe(
                filtered[columns].sort_values("created_at_ist", ascending=False).head(500),
                use_container_width=True,
                hide_index=True,
            )

with ask_tab:
    st.markdown(
        '<div class="section-eyebrow">Ask questions about the selected scope</div>',
        unsafe_allow_html=True,
    )
    st.caption(
        "Rule-based, allowlisted responses. Questions and dataset rows stay local and are "
        "not sent to an external AI service."
    )
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    for role, message in st.session_state.chat_history:
        st.chat_message(role).write(message)
    question = st.chat_input(
        "Try: What is night margin? / How many night orders? / What is the forecast?"
    )
    if question:
        response = _answer_chat(question, filtered, forecast)
        st.session_state.chat_history.extend(
            [("user", question), ("assistant", response)]
        )
        st.rerun()
