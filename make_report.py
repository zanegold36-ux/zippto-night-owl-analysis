"""Build the written report, one-page CFO memo, and video walkthrough script."""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from scipy import stats


def _paragraph(text: object, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)


def _table(rows, widths, font_size=7.5, repeat_rows=1):
    table = Table(rows, colWidths=widths, repeatRows=repeat_rows, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#18324b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), font_size),
                ("LEADING", (0, 0), (-1, -1), font_size + 2),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#bdc7d1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f5f8")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _metric_row(metrics: pd.DataFrame, name: str) -> pd.Series:
    rows = metrics.loc[metrics["metric"] == name]
    return rows.iloc[0] if not rows.empty else pd.Series(dtype=object)


def _p(value: float) -> str:
    return "<0.001" if value < 0.001 else f"{value:.3f}"


def _memo_text(results: dict) -> list[str]:
    q6 = results["sql_results"][6].set_index("period")
    night_cm = float(q6.loc["Night", "contribution_margin_per_order"])
    day_cm = float(q6.loc["Day", "contribution_margin_per_order"])
    metrics = results["experiment"]
    orders = _metric_row(metrics, "Night orders per assigned user")
    conversion = _metric_row(metrics, "Night conversion")
    on_time = results["sql_results"][5].set_index("period")
    night_ontime = float(on_time.loc["Night", "on_time_pct"])
    repeat = float(results["sql_results"][8].iloc[0]["repeat_rate_pct"])
    city = results["sql_results"][7].iloc[0]
    q12 = results["sql_results"][12].set_index("experiment_group")
    free = float(q12.loc["free_delivery", "night_orders_per_assigned_user"])
    control = float(q12.loc["control", "night_orders_per_assigned_user"])
    lift = (free / control - 1) * 100 if control else 0
    aov = _metric_row(metrics, "Night AOV (gross GMV)")
    fully_loaded = _metric_row(metrics, "Fully loaded margin per assigned user")

    if night_cm >= 0:
        decision = (
            "Continue the night service selectively, while protecting positive unit economics. "
            "Do not scale the free-delivery subsidy solely on order lift; retain city-level "
            "margin and service-quality guardrails."
        )
    else:
        decision = (
            "Do not scale the night service or free-delivery subsidy yet. Keep a controlled "
            "pilot in the strongest city/time pockets, and test pricing or operating-cost "
            "changes before expansion."
        )
    evidence = [
        f"Fully loaded night contribution is INR {night_cm:,.2f}/order versus INR {day_cm:,.2f}/day order; "
        f"{city['city']} is the weakest city at INR {city['night_margin_per_order']:,.2f}/night order.",
        f"Free delivery changes night orders per assigned user by {orders['difference_treatment_minus_control']:+.4f} "
        f"(95% CI {orders['ci_95_low']:+.4f} to {orders['ci_95_high']:+.4f}; p={_p(orders['p_value'])}); "
        f"Q12 order-rate lift is {lift:+.2f}%.",
        f"Night on-time delivery is {night_ontime:.2f}% and night repeat rate is {repeat:.2f}%; "
        f"fully loaded margin effect per assigned user is "
        f"INR {fully_loaded['difference_treatment_minus_control']:+.2f} "
        f"(95% CI {fully_loaded['ci_95_low']:+.2f} to {fully_loaded['ci_95_high']:+.2f}).",
    ]
    risks = [
        "The experiment covers only eight complete launch weeks plus a partial final day; novelty and long-run habit are not settled.",
        "Store-night cost is treated as a fixed cost for every enabled store-night, including zero-order nights; verify the operational accounting policy.",
        "Refund rows are linked through the -R transaction-ID suffix; a broken or missing link would bias net GMV and refund rates.",
        "The forecast uses a short eight-week linear trend and is a planning range, not a reliable seasonal forecast.",
    ]
    return [decision, *evidence, *risks]


def _build_cfo_memo(results: dict, output_dir: Path, styles) -> None:
    lines = _memo_text(results)
    story = [
        _paragraph("Zippto Night Owl | CFO decision memo", styles["Title"]),
        _paragraph("Decision", styles["Heading2"]),
        _paragraph(lines[0], styles["BodyText"]),
        Spacer(1, 5),
        _paragraph("Three pieces of evidence", styles["Heading2"]),
    ]
    for line in lines[1:4]:
        story.append(_paragraph(f"• {line}", styles["BodyText"]))
        story.append(Spacer(1, 3))
    story += [
        Spacer(1, 3),
        _paragraph("Risks and checks before scaling", styles["Heading2"]),
    ]
    for line in lines[4:]:
        story.append(_paragraph(f"• {line}", styles["BodyText"]))
        story.append(Spacer(1, 2))
    doc = SimpleDocTemplate(
        str(output_dir / "cfo_memo.pdf"),
        pagesize=letter,
        rightMargin=0.55 * inch,
        leftMargin=0.55 * inch,
        topMargin=0.45 * inch,
        bottomMargin=0.45 * inch,
        title="Zippto Night Owl CFO Memo",
    )
    doc.build(story)


def _build_main_report(results: dict, output_dir: Path, styles) -> None:
    answers = results["answers"]
    quality = results["data"]["quality"]
    experiment = results["experiment"]
    randomization = results["randomization"]
    weekly = results["weekly_experiment"]
    bonus_day = results["bonus_daytime"]
    forecast = results["forecast"]
    economics = pd.read_csv(output_dir / "city_hour_band_economics.csv")
    sql_results = results["sql_results"]

    story = [
        _paragraph("Zippto Night Owl", styles["Title"]),
        _paragraph("Do midnight-to-4 AM orders make or lose money?", styles["Heading2"]),
        _paragraph(
            "Decision analysis of cleaned delivered orders, night contribution economics, "
            "the free-delivery experiment, and demand beyond the night window.",
            styles["BodyText"],
        ),
        Spacer(1, 8),
        _paragraph("Executive readout", styles["Heading1"]),
    ]
    night_cm = float(sql_results[6].set_index("period").loc["Night", "contribution_margin_per_order"])
    day_cm = float(sql_results[6].set_index("period").loc["Day", "contribution_margin_per_order"])
    city = sql_results[7].iloc[0]
    story.append(
        _paragraph(
            f"Cleaned delivered orders: {len(results['data']['orders']):,}. "
            f"Night contribution margin is INR {night_cm:,.2f} per order; day is "
            f"INR {day_cm:,.2f}. The weakest night city is {city['city']} "
            f"(INR {city['night_margin_per_order']:,.2f}/order). "
            f"Night-enabled store costs total INR {results['fixed_cost_total']:,.2f} "
            f"across {results['night_store_nights']:,} store-nights, including zero-order nights.",
            styles["BodyText"],
        )
    )
    story += [
        Spacer(1, 8),
        _paragraph("1. Data quality and cleaning", styles["Heading1"]),
    ]
    qrows = [[
        _paragraph("Issue / count", styles["Small"]),
        _paragraph("Before", styles["Small"]),
        _paragraph("After / included", styles["Small"]),
        _paragraph("Fix", styles["Small"]),
    ]]
    for row in quality.itertuples():
        qrows.append(
            [
                _paragraph(row.issue, styles["Small"]),
                _paragraph(f"{row.rows_before:,}", styles["Small"]),
                _paragraph(f"{row.rows_after_or_included:,}", styles["Small"]),
                _paragraph(row.fix_or_definition, styles["Small"]),
            ]
        )
    story.append(_table(qrows, [1.35 * inch, 0.65 * inch, 0.8 * inch, 4.55 * inch], 6.6))
    story += [
        Spacer(1, 8),
        _paragraph(
            "Timestamp policy: `legacy_pos` values ending in Z are UTC and are converted "
            "to IST; naive `app` values are treated as IST. Duplicates are checked after "
            "time and city normalization, then one row per order_id is retained. The -R "
            "refund transaction suffix is stripped to link refunds back to delivered order IDs.",
            styles["BodyText"],
        ),
        PageBreak(),
        _paragraph("2. The 12 business questions", styles["Heading1"]),
    ]
    answer_rows = [[
        _paragraph("Q", styles["Small"]),
        _paragraph("Answer", styles["Small"]),
        _paragraph("Query", styles["Small"]),
    ]]
    for row in answers.itertuples():
        answer_rows.append(
            [
                _paragraph(row.question_number, styles["Small"]),
                _paragraph(row.answer, styles["Small"]),
                _paragraph(f"queries.sql — Q{row.question_number}", styles["Small"]),
            ]
        )
    story.append(_table(answer_rows, [0.35 * inch, 5.2 * inch, 1.8 * inch], 7))
    story += [
        Spacer(1, 5),
        _paragraph(
            "The machine-readable answer_table.csv contains each answer and its full SQL query. "
            "SQL Q4, Q5, Q6, and Q9 compare the required night (00:00–03:59 IST) versus day "
            "periods; the supporting city_hour_band_economics.csv breaks unit economics into "
            "four operational hour bands.",
            styles["Small"],
        ),
        Spacer(1, 8),
        _paragraph("3. Unit economics by city and hour band", styles["Heading1"]),
    ]
    econ_rows = [[
        _paragraph("City", styles["Small"]),
        _paragraph("Hour band", styles["Small"]),
        _paragraph("Orders", styles["Small"]),
        _paragraph("Net GMV", styles["Small"]),
        _paragraph("Store cost", styles["Small"]),
        _paragraph("CM / order", styles["Small"]),
    ]]
    for row in economics.itertuples():
        econ_rows.append(
            [
                _paragraph(row.city, styles["Small"]),
                _paragraph(row.hour_band, styles["Small"]),
                _paragraph(f"{row.orders:,}", styles["Small"]),
                _paragraph(f"{row.net_gmv:,.0f}", styles["Small"]),
                _paragraph(f"{row.night_store_cost_total:,.0f}", styles["Small"]),
                _paragraph(f"{row.contribution_margin_per_order:,.2f}", styles["Small"]),
            ]
        )
    story.append(_table(econ_rows, [1.0 * inch, 1.1 * inch, 0.65 * inch, 1.1 * inch, 1.15 * inch, 1.15 * inch], 6.8))
    story += [
        Spacer(1, 5),
        _paragraph(
            "Contribution formula: net revenue = 22% × (GMV − discount − linked refund GMV) + delivery fee; "
            "then subtract rider cost by order hour and INR 7 packaging. For the Night band, "
            "subtract INR 2,300 per enabled store for every date from launch through the final "
            "observed IST date. These fixed costs are included even when a store-night has no orders.",
            styles["Small"],
        ),
        PageBreak(),
        _paragraph("4. Free-delivery experiment", styles["Heading1"]),
    ]
    random_rows = [[
        _paragraph("Randomisation check", styles["Small"]),
        _paragraph("Free delivery", styles["Small"]),
        _paragraph("Control", styles["Small"]),
        _paragraph("Difference / statistic", styles["Small"]),
        _paragraph("p-value", styles["Small"]),
    ]]
    for row in randomization.itertuples():
        random_rows.append(
            [
                _paragraph(row.check, styles["Small"]),
                _paragraph(row.free_delivery, styles["Small"]),
                _paragraph(row.control, styles["Small"]),
                _paragraph(row.difference_or_test, styles["Small"]),
                _paragraph("" if pd.isna(row.p_value) else f"{row.p_value:.4f}", styles["Small"]),
            ]
        )
    story.append(_table(random_rows, [2.05 * inch, 0.9 * inch, 0.75 * inch, 1.65 * inch, 0.75 * inch], 7))
    story += [
        Spacer(1, 8),
        _paragraph(
            "Analysis unit is the assigned customer, including users with zero post-launch night "
            "orders. Conversion is the share with at least one night order; frequency and margin "
            "per user include zeros. AOV and margin/order are order-weighted ratios with "
            "customer-cluster bootstrap intervals and user-level assignment permutation tests. "
            "Fully loaded margin allocates shared store-night costs using the overall night "
            "cost per order; the variable-margin results isolate the direct offer effect.",
            styles["BodyText"],
        ),
    ]
    exp_rows = [[
        _paragraph("Metric", styles["Small"]),
        _paragraph("Free delivery", styles["Small"]),
        _paragraph("Control", styles["Small"]),
        _paragraph("Difference (95% CI)", styles["Small"]),
        _paragraph("p", styles["Small"]),
    ]]
    for row in experiment.itertuples():
        exp_rows.append(
            [
                _paragraph(row.metric, styles["Small"]),
                _paragraph(f"{row.treatment_free_delivery:.4f}", styles["Small"]),
                _paragraph(f"{row.control:.4f}", styles["Small"]),
                _paragraph(
                    f"{row.difference_treatment_minus_control:+.4f} "
                    f"({row.ci_95_low:+.4f}, {row.ci_95_high:+.4f})",
                    styles["Small"],
                ),
                _paragraph(_p(row.p_value), styles["Small"]),
            ]
        )
    story += [
        Spacer(1, 7),
        _table(exp_rows, [1.95 * inch, 0.85 * inch, 0.7 * inch, 2.45 * inch, 0.55 * inch], 6.7),
        Spacer(1, 8),
        _paragraph("Weekly novelty check", styles["Heading2"]),
    ]
    complete_weeks = weekly.loc[weekly["week_number"] <= 8]
    weekly_lifts = complete_weeks.groupby("week_number")["treatment_lift_pct"].first()
    if not weekly_lifts.empty:
        week1_lift = float(weekly_lifts.iloc[0])
        week8_lift = float(weekly_lifts.iloc[-1])
        novelty_text = (
            f"Descriptively, treatment lift moved from {week1_lift:+.2f}% in launch week 1 "
            f"to {week8_lift:+.2f}% in week 8. This pattern is consistent with the initial "
            "response fading (a possible novelty effect), but it is based on eight weekly "
            "aggregates and is not a separate causal/significance test. The final observed "
            "date is partial and is excluded from the forecast training window."
        )
    else:
        novelty_text = "No complete weekly experiment data was available."
    story.append(_paragraph(novelty_text, styles["Small"]))
    week_rows = [[
        _paragraph("Week", styles["Small"]),
        _paragraph("Free-delivery orders/user", styles["Small"]),
        _paragraph("Control orders/user", styles["Small"]),
        _paragraph("Lift", styles["Small"]),
    ]]
    for week in sorted(weekly["week_number"].unique()):
        sub = weekly[weekly["week_number"] == week].set_index("experiment_group")
        if {"free_delivery", "control"}.issubset(set(sub.index)):
            week_rows.append(
                [
                    _paragraph(sub.iloc[0]["week_label"], styles["Small"]),
                    _paragraph(f"{sub.loc['free_delivery', 'orders_per_assigned_user']:.5f}", styles["Small"]),
                    _paragraph(f"{sub.loc['control', 'orders_per_assigned_user']:.5f}", styles["Small"]),
                    _paragraph(f"{sub.loc['free_delivery', 'treatment_lift_pct']:+.2f}%", styles["Small"]),
                ]
            )
    story.append(_table(week_rows, [1.55 * inch, 1.7 * inch, 1.55 * inch, 1.0 * inch], 6.8))
    story += [
        PageBreak(),
        _paragraph("5. Bonus analyses", styles["Heading1"]),
        _paragraph("Do night users order more during the day?", styles["Heading2"]),
    ]
    for row in bonus_day.itertuples():
        story.append(
            _paragraph(
                f"{row.comparison}: night users {row.night_users:.4f}; "
                f"customers without night orders {row.customers_without_night_orders:.4f}; "
                f"difference {row.difference:+.4f} "
                f"(95% CI {row.ci_95_low if not pd.isna(row.ci_95_low) else float('nan'):+.4f} "
                f"to {row.ci_95_high if not pd.isna(row.ci_95_high) else float('nan'):+.4f}; "
                f"p={_p(row.p_value)}). {row.note}",
                styles["BodyText"],
            )
        )
    story += [
        Spacer(1, 8),
        _paragraph("Four-week night-demand forecast", styles["Heading2"]),
    ]
    forecast_rows = [[
        _paragraph("Week", styles["Small"]),
        _paragraph("Forecast orders", styles["Small"]),
        _paragraph("95% prediction range", styles["Small"]),
    ]]
    for row in forecast.itertuples():
        forecast_rows.append(
            [
                _paragraph(row.week_label, styles["Small"]),
                _paragraph(f"{row.forecast_night_orders:,.0f}", styles["Small"]),
                _paragraph(
                    f"{row.prediction_interval_95_low:,.0f}–{row.prediction_interval_95_high:,.0f}",
                    styles["Small"],
                ),
            ]
        )
    story.append(_table(forecast_rows, [2.0 * inch, 1.6 * inch, 2.8 * inch], 7))
    story.append(
        _paragraph(
            "Forecast method: linear trend across eight complete launch weeks. With only eight "
            "observations, intervals are wide and the result should be treated as an exploratory "
            "capacity-planning scenario, not a precise prediction.",
            styles["Small"],
        )
    )
    story += [
        Spacer(1, 8),
        _paragraph("Ask the data", styles["Heading2"]),
        _paragraph(
            "The dashboard includes a rule-based natural-language interface for common "
            "night-order, margin, repeat-rate, and forecast questions. It uses allowlisted "
            "precomputed metrics rather than executing arbitrary SQL or sending data to an LLM.",
            styles["BodyText"],
        ),
        Spacer(1, 8),
        _paragraph("6. AI judgment and limitations", styles["Heading1"]),
        _paragraph(
            "AI helped draft the cleaning logic, SQL, statistical readout, and report structure. "
            "All output counts were checked against raw-row totals and independent SQL results; "
            "the cost formula was reconciled to cost_sheet.json and the hourly rider file. "
            "One AI mistake: an initial direct join on the refund transaction ID found no "
            "matches. Inspection showed refund IDs end in -R; stripping that suffix linked them "
            "to delivered orders, and the matched-row counts were validated. The experiment is "
            "an intention-to-treat comparison, but limited follow-up, possible spillovers, "
            "and short-term novelty constrain long-run claims.",
            styles["BodyText"],
        ),
        Spacer(1, 8),
        _paragraph(
            "Companion files: answer_table.csv, queries.sql, data_quality_audit.csv, "
            "experiment_metrics.csv, randomization_checks.csv, experiment_weekly.csv, "
            "city_hour_band_economics.csv, and bonus_4_week_forecast.csv.",
            styles["Small"],
        ),
    ]
    doc = SimpleDocTemplate(
        str(output_dir / "report.pdf"),
        pagesize=letter,
        rightMargin=0.5 * inch,
        leftMargin=0.5 * inch,
        topMargin=0.5 * inch,
        bottomMargin=0.5 * inch,
        title="Zippto Night Owl Analysis",
    )
    doc.build(story)


def _build_video_script(results: dict, output_dir: Path) -> None:
    answers = results["answers"].set_index("question_number")["answer"]
    exp = results["experiment"]
    conversion = _metric_row(exp, "Night conversion")
    frequency = _metric_row(exp, "Night orders per assigned user")
    aov = _metric_row(exp, "Night AOV (gross GMV)")
    margin = _metric_row(exp, "Fully loaded margin per assigned user")
    night_cm = float(results["sql_results"][6].set_index("period").loc["Night", "contribution_margin_per_order"])
    day_cm = float(results["sql_results"][6].set_index("period").loc["Day", "contribution_margin_per_order"])
    q12 = answers.loc[12]
    repeat = float(results["sql_results"][8].iloc[0]["repeat_rate_pct"])
    night_ontime = float(results["sql_results"][5].set_index("period").loc["Night", "on_time_pct"])
    weekly = results["weekly_experiment"]
    weekly_lifts = weekly.loc[weekly["week_number"] <= 8].groupby("week_number")[
        "treatment_lift_pct"
    ].first()
    first_lift = float(weekly_lifts.iloc[0]) if not weekly_lifts.empty else float("nan")
    last_lift = float(weekly_lifts.iloc[-1]) if not weekly_lifts.empty else float("nan")
    report = f"""# Video walkthrough script (about 4–5 minutes)

## 0:00–0:25 | Business question

“Zippto ne chaar cities mein raat 12 se subah 4 baje tak delivery shuru ki, aur randomly aadhe users ke liye delivery fee waive ki. Sawal hai: kya raat ki demand profitable habit banati hai, ya cash burn karti hai? Maine cleaned delivered orders aur diye gaye cost sheets se yeh check kiya.”

## 0:25–1:10 | Data cleaning

“Raw data mein 340,249 order rows the. Maine city spellings ko Bengaluru, Mumbai, Gurugram aur Hyderabad mein standardize kiya. Z par khatam hone wale legacy timestamps UTC the, unhe IST mein convert kiya; app ke bina-timezone timestamps ko IST maana. Yeh zaroori tha kyunki night window local time mein define hai. Normalization ke baad order ID par {results['data']['duplicate_rows_removed']:,} duplicate rows hataaye, test orders exclude kiye, aur order metrics ke liye sirf delivered orders rakhe. Refund IDs ke end mein -R suffix tha; use hata ke negative refund ko original delivered order se link kiya. Final cleaned delivered orders {answers.loc[1]} hain.”

## 1:10–1:55 | Contribution margin

“Cost sheet ke mutabik goods ka contribution 22 percent hai—GMV se discounts aur linked refunds ghata kar—aur phir delivery fee add hoti hai. Iske baad order ke hour ka rider cost aur INR 7 packaging ghataate hain. Night ke liye launch se last observed date tak har night-enabled store ka INR 2,300 fixed cost bhi ghataaya, chahe us store-night par order na ho. Is calculation ke baad night margin INR {night_cm:,.2f} per order hai, jabki day margin INR {day_cm:,.2f} hai. City aur hour-band breakdown report mein hai.”

## 1:55–2:40 | Customer aur service outcomes

“Night orders ka on-time rate {night_ontime:.2f} percent hai, aur night repeat rate {repeat:.2f} percent. Answer table mein saare 12 business questions aur har answer ki SQL query hai. Jaise Q2 cities ko net GMV ke hisaab se rank karta hai aur Q7 sabse kamzor night-margin city dikhata hai.”

## 2:40–3:35 | Experiment result

“Free delivery aur control ko assigned customer ke basis par compare kiya—un users ko bhi include kiya jinhone zero night orders kiye. Night conversion ka treatment difference {conversion['difference_treatment_minus_control']:+.4f} hai; 95 percent confidence interval {conversion['ci_95_low']:+.4f} se {conversion['ci_95_high']:+.4f} tak hai, p-value {_p(conversion['p_value'])}. Night order frequency per assigned user {frequency['difference_treatment_minus_control']:+.4f} orders badli. Order-weighted AOV ka difference INR {aov['difference_treatment_minus_control']:+.2f}, aur fully loaded margin per assigned user ka difference INR {margin['difference_treatment_minus_control']:+.2f} hai. Report mein confidence intervals, randomization checks aur weekly results hain. Yeh intention-to-treat estimate hai—har observed difference ko pakka causal result nahi keh rahe.”

## 3:35–4:15 | Novelty, bonus aur dashboard

“Free-delivery lift week 1 mein {first_lift:+.2f}% se week 8 mein {last_lift:+.2f}% tak aayi—yeh novelty fade hone ka signal ho sakta hai, lekin sirf aath weekly aggregates hain, isliye is trend ko definitive causal test nahi keh sakte. Dashboard mein city, hour band, week aur experiment group filters aur order-level drill-down hai. Bonus mein night users ke daytime orders compare kiye; yeh descriptive association hai, causal result nahi. Four-week forecast sirf aath complete weeks par based hai, isliye range uncertain hai. Ask the Data box common questions ke liye safe rule-based responses deta hai.”

## 4:15–4:45 | Risks aur AI judgment

“Main risks hain short eight-week post-launch window, fixed store-cost allocation ki assumption, aur yeh uncertainty ki experiment effect aage bhi rahega ya nahi. AI ne code aur explanations draft karne mein madad ki, lekin maine important counts raw data aur SQL se verify kiye. AI ki ek galti thi refund ko exact refund ID se join karna; data dekhne par -R suffix mila, use remove karke sahi order links validate kiye. Isliye recommendation sirf order growth nahi, unit economics aur uncertainty dono dekh kar hai.”

## Video ke liye quick answer reference

- Q1 cleaned delivered orders: {answers.loc[1]}
- Q3 night order share: {answers.loc[3]}
- Q6 contribution margin: {answers.loc[6]}
- Q7 weakest night city: {answers.loc[7]}
- Q8 night repeat rate: {answers.loc[8]}
- Q12 assigned-user experiment rate: {q12}
"""
    (output_dir / "video_walkthrough_script.md").write_text(report, encoding="utf-8")


def build_reports(results: dict, output_dir: str | Path) -> None:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Small", parent=styles["BodyText"], fontSize=7.5, leading=9))
    styles["BodyText"].fontSize = 9
    styles["BodyText"].leading = 12
    styles["Heading1"].fontSize = 15
    styles["Heading1"].leading = 18
    styles["Heading2"].fontSize = 11
    styles["Heading2"].leading = 13
    _build_main_report(results, output_dir, styles)
    _build_cfo_memo(results, output_dir, styles)
    _build_video_script(results, output_dir)
