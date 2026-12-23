"""Reproducible cleaning, SQL answers, experiment analysis, and bonus analyses."""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Dict, Iterable, Tuple

import numpy as np
import pandas as pd
from scipy import stats


LAUNCH = pd.Timestamp("2026-09-28 00:00:00")
NIGHT_START_HOUR = 0
NIGHT_END_HOUR = 4
CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


QUERY_SQL = {
    1: """SELECT COUNT(*) AS delivered_orders
FROM cleaned_delivered_orders;""",
    2: """WITH refund_by_order AS (
    SELECT base_order_id, SUM(refund_gmv) AS refund_gmv
    FROM linked_refunds GROUP BY base_order_id
)
SELECT o.city, SUM(o.gmv - COALESCE(r.refund_gmv, 0)) AS net_gmv
FROM cleaned_delivered_orders o
LEFT JOIN refund_by_order r ON r.base_order_id = o.order_id
WHERE o.created_at_ist >= '2026-09-28 00:00:00'
GROUP BY o.city
ORDER BY net_gmv DESC;""",
    3: """SELECT 100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*) AS night_share_pct
FROM cleaned_delivered_orders
WHERE created_at_ist >= '2026-09-28 00:00:00';""",
    4: """SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       AVG(gmv) AS average_order_value, COUNT(*) AS orders
FROM cleaned_delivered_orders
WHERE created_at_ist >= '2026-09-28 00:00:00'
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 0 ELSE 1 END;""",
    5: """SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END) AS on_time_pct,
       COUNT(*) AS orders
FROM cleaned_delivered_orders
WHERE created_at_ist >= '2026-09-28 00:00:00'
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 0 ELSE 1 END;""",
    6: """SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       (SUM(variable_margin) - CASE WHEN is_night = 1
          THEN (SELECT SUM(cost_inr) FROM store_night_costs) ELSE 0 END) / COUNT(*) AS contribution_margin_per_order,
       COUNT(*) AS orders
FROM cleaned_delivered_orders
WHERE created_at_ist >= '2026-09-28 00:00:00'
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 0 ELSE 1 END;""",
    7: """SELECT o.city,
       (SUM(o.variable_margin) - COALESCE(c.store_cost_inr, 0)) / COUNT(*) AS night_margin_per_order,
       COUNT(*) AS night_orders
FROM cleaned_delivered_orders o
LEFT JOIN (
    SELECT city, SUM(cost_inr) AS store_cost_inr
    FROM store_night_costs GROUP BY city
) c ON c.city = o.city
WHERE o.created_at_ist >= '2026-09-28 00:00:00' AND o.is_night = 1
GROUP BY o.city
ORDER BY night_margin_per_order ASC
LIMIT 1;""",
    8: """WITH customer_nights AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM cleaned_delivered_orders
    WHERE created_at_ist >= '2026-09-28 00:00:00' AND is_night = 1
    GROUP BY customer_id
)
SELECT 100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*) AS repeat_rate_pct,
       COUNT(*) AS night_customers,
       SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers
FROM customer_nights;""",
    9: """WITH refund_by_order AS (
    SELECT base_order_id, SUM(refund_gmv) AS refund_gmv
    FROM linked_refunds GROUP BY base_order_id
)
SELECT CASE WHEN o.is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       100.0 * SUM(COALESCE(r.refund_gmv, 0)) / SUM(o.gmv) AS refund_rate_pct,
       SUM(COALESCE(r.refund_gmv, 0)) AS refunded_gmv,
       SUM(o.gmv) AS gmv
FROM cleaned_delivered_orders o
LEFT JOIN refund_by_order r ON r.base_order_id = o.order_id
WHERE o.created_at_ist >= '2026-09-28 00:00:00'
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 0 ELSE 1 END;""",
    10: """SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders;""",
    11: """SELECT SUM(raw_timestamp_utc) AS raw_utc_rows
FROM raw_orders;""",
    12: """WITH night_orders AS (
    SELECT customer_id, COUNT(*) AS night_order_count
    FROM cleaned_delivered_orders
    WHERE created_at_ist >= '2026-09-28 00:00:00' AND is_night = 1
    GROUP BY customer_id
)
SELECT a.experiment_group, COUNT(*) AS assigned_users,
       SUM(COALESCE(n.night_order_count, 0)) AS night_orders,
       1.0 * SUM(COALESCE(n.night_order_count, 0)) / COUNT(*) AS night_orders_per_assigned_user
FROM experiment_assignment a
LEFT JOIN night_orders n ON n.customer_id = a.customer_id
GROUP BY a.experiment_group
ORDER BY a.experiment_group;""",
}


def canonical_city(value: object) -> str:
    key = str(value).strip().lower()
    if key not in CITY_ALIASES:
        raise ValueError(f"Unmapped city value: {value!r}")
    return CITY_ALIASES[key]


def parse_created_at_ist(value: str) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is not None:
        return timestamp.tz_convert("Asia/Kolkata").tz_localize(None)
    return timestamp


def hour_band(hour: int) -> str:
    if NIGHT_START_HOUR <= hour < NIGHT_END_HOUR:
        return "Night"
    if 4 <= hour <= 5:
        return "Early morning"
    if 6 <= hour <= 21:
        return "Day"
    return "Late evening"


def calculate_net_revenue(
    gmv: pd.Series,
    discount: pd.Series,
    refund_gmv: pd.Series,
    delivery_fee: pd.Series,
    gross_margin_rate: float,
) -> pd.Series:
    return (gmv - discount - refund_gmv) * gross_margin_rate + delivery_fee


def _read_inputs(data_dir: Path) -> Tuple[pd.DataFrame, ...]:
    required = [
        "orders.csv",
        "customers.csv",
        "stores.csv",
        "riders.csv",
        "experiment_assignment.csv",
        "cost_rider_by_hour.csv",
        "cost_sheet.json",
    ]
    missing = [name for name in required if not (data_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing input files in {data_dir}: {', '.join(missing)}"
        )
    raw = pd.read_csv(data_dir / "orders.csv", dtype=str, keep_default_na=False)
    customers = pd.read_csv(data_dir / "customers.csv", dtype=str)
    stores = pd.read_csv(data_dir / "stores.csv", dtype=str)
    riders = pd.read_csv(data_dir / "riders.csv", dtype=str)
    assignment = pd.read_csv(data_dir / "experiment_assignment.csv", dtype=str)
    rider_costs = pd.read_csv(data_dir / "cost_rider_by_hour.csv")
    with (data_dir / "cost_sheet.json").open(encoding="utf-8") as file:
        cost_sheet = json.load(file)
    return raw, customers, stores, riders, assignment, rider_costs, cost_sheet


def _prepare_data(data_dir: Path) -> Dict[str, object]:
    raw, customers, stores, riders, assignment, rider_costs, cost_sheet = _read_inputs(
        data_dir
    )
    raw["raw_timestamp_utc"] = raw["created_at"].str.endswith("Z").astype(int)
    raw["city_raw"] = raw["city"]
    raw["city"] = raw["city"].map(canonical_city)
    raw["created_at_ist"] = pd.to_datetime(
        [parse_created_at_ist(value) for value in raw["created_at"]]
    )
    for column in ["gmv", "discount", "delivery_fee", "promised_minutes"]:
        raw[column] = pd.to_numeric(raw[column], errors="raise")
    raw["delivered_minutes"] = pd.to_numeric(raw["delivered_minutes"], errors="coerce")
    raw["is_test"] = raw["is_test"].str.strip().str.lower().eq("true")

    semantic_columns = [
        "customer_id",
        "store_id",
        "rider_id",
        "city",
        "created_at_ist",
        "status",
        "gmv",
        "discount",
        "delivery_fee",
        "promo_code",
        "promised_minutes",
        "delivered_minutes",
        "is_test",
    ]
    duplicated = raw["order_id"].duplicated(keep=False)
    if duplicated.any():
        conflicts = (
            raw.loc[duplicated]
            .groupby("order_id")[semantic_columns]
            .nunique(dropna=False)
            .gt(1)
            .any(axis=1)
        )
        if conflicts.any():
            examples = list(conflicts[conflicts].index[:5])
            raise ValueError(
                "Duplicate order IDs disagree after city/time normalization: "
                + ", ".join(examples)
            )
    duplicate_rows_removed = int(raw["order_id"].duplicated().sum())
    duplicate_rows_by_status = (
        raw.loc[raw["order_id"].duplicated(keep="first")]
        .groupby("status")
        .size()
        .to_dict()
    )
    city_rows_normalized = int((raw["city_raw"] != raw["city"]).sum())
    raw_utc_rows = int(raw["raw_timestamp_utc"].sum())
    raw_unique = raw.drop_duplicates("order_id", keep="first").copy()

    stores["city_raw"] = stores["city"]
    stores["city"] = stores["city"].map(canonical_city)
    stores["night_enabled"] = stores["night_enabled"].str.lower().eq("true")
    assignment["experiment_group"] = assignment["experiment_group"].str.lower()

    store_lookup = stores.set_index("store_id")["city"]
    raw_unique["store_city"] = raw_unique["store_id"].map(store_lookup)
    store_city_mismatches = int(
        (raw_unique["store_city"].notna() & (raw_unique["store_city"] != raw_unique["city"])).sum()
    )
    if store_city_mismatches:
        raise ValueError(f"{store_city_mismatches} rows disagree with store city.")

    hour = raw_unique["created_at_ist"].dt.hour
    raw_unique["hour"] = hour
    raw_unique["date"] = raw_unique["created_at_ist"].dt.strftime("%Y-%m-%d")
    raw_unique["hour_band"] = hour.map(hour_band)
    raw_unique["is_night"] = ((hour >= NIGHT_START_HOUR) & (hour < NIGHT_END_HOUR)).astype(int)
    raw_unique["is_launch_period"] = raw_unique["created_at_ist"] >= LAUNCH
    raw_unique["week_number"] = np.where(
        raw_unique["is_launch_period"],
        ((raw_unique["created_at_ist"] - LAUNCH).dt.days // 7 + 1),
        0,
    ).astype(int)
    raw_unique["week_label"] = raw_unique["week_number"].map(
        lambda week: f"Launch week {week:02d}" if week else "Pre-launch"
    )

    delivered = raw_unique.loc[
        (raw_unique["status"] == "DELIVERED") & ~raw_unique["is_test"]
    ].copy()
    all_delivered = raw_unique.loc[raw_unique["status"] == "DELIVERED"].copy()
    refund_rows = raw_unique.loc[raw_unique["status"] == "REFUNDED"].copy()
    refund_rows["base_order_id"] = refund_rows["order_id"].str.replace(
        r"-R$", "", regex=True
    )
    refund_rows["refund_gmv"] = -refund_rows["gmv"]
    delivery_link = all_delivered[
        ["order_id", "customer_id", "city", "store_id", "created_at_ist", "is_test"]
    ].rename(
        columns={
            "order_id": "base_order_id",
            "customer_id": "order_customer_id",
            "city": "order_city",
            "store_id": "order_store_id",
            "created_at_ist": "order_created_at_ist",
            "is_test": "order_is_test",
        }
    )
    refunds = refund_rows.merge(delivery_link, on="base_order_id", how="left", validate="many_to_one")
    linked_refunds_any = refunds["order_created_at_ist"].notna()
    refund_customer_mismatches = int(
        (linked_refunds_any & (refunds["customer_id"] != refunds["order_customer_id"])).sum()
    )
    refund_store_mismatches = int(
        (linked_refunds_any & (refunds["store_id"] != refunds["order_store_id"])).sum()
    )
    if refund_customer_mismatches or refund_store_mismatches:
        raise ValueError(
            "Refund base-ID links disagree with the original customer or store: "
            f"{refund_customer_mismatches} customer mismatches, "
            f"{refund_store_mismatches} store mismatches."
        )
    if (refund_rows["gmv"] >= 0).any():
        raise ValueError("Refund rows must have negative GMV.")
    eligible_refunds = refunds.loc[
        linked_refunds_any
        & ~refunds["order_is_test"].fillna(True)
        & ~refunds["is_test"]
    ].copy()
    eligible_refunds["order_id"] = eligible_refunds["base_order_id"]
    eligible_refunds["city"] = eligible_refunds["order_city"]
    eligible_refunds["created_at_ist"] = eligible_refunds["order_created_at_ist"]
    eligible_refunds["hour"] = eligible_refunds["created_at_ist"].dt.hour
    eligible_refunds["is_night"] = (
        (eligible_refunds["hour"] >= NIGHT_START_HOUR)
        & (eligible_refunds["hour"] < NIGHT_END_HOUR)
    ).astype(int)
    eligible_refunds["hour_band"] = eligible_refunds["hour"].map(hour_band)
    eligible_refunds["is_launch_period"] = eligible_refunds["created_at_ist"] >= LAUNCH

    refund_by_order = eligible_refunds.groupby("base_order_id", as_index=False).agg(
        refund_gmv=("refund_gmv", "sum"),
        refund_rows=("order_id", "size"),
    )
    delivered = delivered.merge(
        refund_by_order,
        left_on="order_id",
        right_on="base_order_id",
        how="left",
        validate="one_to_one",
    )
    delivered["refund_gmv"] = delivered["refund_gmv"].fillna(0.0)
    delivered["refund_rows"] = delivered["refund_rows"].fillna(0).astype(int)
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_gmv"]

    rider_costs["hour"] = rider_costs["hour"].astype(int)
    rider_cost_map = rider_costs.set_index("hour")["rider_cost_per_order"].to_dict()
    if set(range(24)) - set(rider_cost_map):
        raise ValueError("Rider cost sheet must define all 24 hours.")
    delivered["rider_cost"] = delivered["hour"].map(rider_cost_map).astype(float)
    delivered["net_revenue"] = calculate_net_revenue(
        delivered["gmv"],
        delivered["discount"],
        delivered["refund_gmv"],
        delivered["delivery_fee"],
        float(cost_sheet["gross_margin_on_goods"]),
    )
    delivered["packaging_cost"] = float(cost_sheet["packaging_cost_per_order"])
    delivered["variable_margin"] = (
        delivered["net_revenue"] - delivered["rider_cost"] - delivered["packaging_cost"]
    )
    delivered["on_time"] = (
        delivered["delivered_minutes"] <= delivered["promised_minutes"]
    ).astype(int)
    delivered = delivered.merge(
        assignment[["customer_id", "experiment_group"]],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )

    customers["city"] = customers["city"].map(canonical_city)
    customers["signup_date"] = pd.to_datetime(customers["signup_date"])
    assignment["assigned_at"] = pd.to_datetime(assignment["assigned_at"])

    observed_end = raw_unique["created_at_ist"].max().normalize()
    start_date = LAUNCH.normalize()
    night_dates = pd.date_range(start_date, observed_end, freq="D")
    enabled_stores = stores.loc[stores["night_enabled"], ["store_id", "city"]]
    night_cost = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    store_night_costs = enabled_stores.assign(_key=1).merge(
        pd.DataFrame({"date": night_dates.strftime("%Y-%m-%d"), "_key": 1}),
        on="_key",
    ).drop(columns="_key")
    store_night_costs["cost_inr"] = night_cost
    occupied_store_nights = set(
        zip(
            delivered.loc[
                delivered["is_launch_period"] & (delivered["is_night"] == 1),
                "store_id",
            ],
            delivered.loc[
                delivered["is_launch_period"] & (delivered["is_night"] == 1),
                "date",
            ],
        )
    )
    store_night_costs["store_night_has_order"] = [
        int((store_id, date) in occupied_store_nights)
        for store_id, date in zip(store_night_costs["store_id"], store_night_costs["date"])
    ]

    prelaunch = delivered.loc[delivered["created_at_ist"] < LAUNCH].copy()
    postlaunch = delivered.loc[delivered["is_launch_period"]].copy()
    night_orders = postlaunch.loc[postlaunch["is_night"] == 1].copy()
    day_orders = postlaunch.loc[postlaunch["is_night"] == 0].copy()

    quality = [
        ("Raw order rows", len(raw), len(raw), "No source rows changed."),
        ("Duplicate order rows removed", duplicate_rows_removed, 0, "Deduplicated on order_id after normalizing city and timestamp."),
        ("Duplicate delivered rows removed", int(duplicate_rows_by_status.get("DELIVERED", 0)), 0, "Delivered duplicate copies removed by order_id."),
        ("Duplicate refund rows removed", int(duplicate_rows_by_status.get("REFUNDED", 0)), 0, "Refund duplicate copies removed by refund transaction ID."),
        ("Duplicate cancelled rows removed", int(duplicate_rows_by_status.get("CANCELLED", 0)), 0, "Cancelled duplicate copies removed by order_id."),
        ("Distinct order IDs before cleaning", raw["order_id"].nunique(), raw_unique["order_id"].nunique(), "One canonical row retained per order_id."),
        ("Rows with non-canonical city spelling", city_rows_normalized, 0, "Mapped all raw spellings to the four canonical cities."),
        ("Distinct raw city spellings", raw["city_raw"].nunique(), raw_unique["city"].nunique(), "Normalized spelling/case/whitespace and known aliases."),
        ("UTC-stamped raw rows", raw_utc_rows, 0, "Converted UTC Z timestamps to IST; naive app timestamps interpreted as IST."),
        ("Delivered order rows (raw)", int((raw["status"] == "DELIVERED").sum()), int((raw_unique["status"] == "DELIVERED").sum()), "Remove delivered duplicate rows before test-order exclusion."),
        ("Test rows removed (raw rows)", int(raw["is_test"].sum()), 0, "Excluded test orders from all business metrics after deduplication."),
        ("Distinct test orders after deduplication", int(raw_unique["is_test"].sum()), 0, "One row per test order_id, then excluded."),
        ("Clean delivered orders", len(delivered), len(delivered), "Delivered, unique, non-test orders."),
        ("Refund transaction rows", int((raw["status"] == "REFUNDED").sum()), int((raw_unique["status"] == "REFUNDED").sum()), "Deduplicate negative refund rows by transaction ID."),
        ("Refund rows linked to any delivered order", int(linked_refunds_any.sum()), int(linked_refunds_any.sum()), "Joined after stripping the -R suffix."),
        ("Refund link customer/store mismatches", refund_customer_mismatches + refund_store_mismatches, 0, "Validated refund links against original order customer and store."),
        ("Refund rows linked to eligible delivered orders", len(eligible_refunds), len(eligible_refunds), "Matched to non-test delivered orders."),
        ("Cancelled order rows (raw)", int((raw["status"] == "CANCELLED").sum()), int((raw_unique["status"] == "CANCELLED").sum()), "Deduplicate; cancelled orders are excluded from delivered-order metrics."),
        ("Unique cancelled orders excluded", int((raw_unique["status"] == "CANCELLED").sum()), 0, "Cancelled orders are not delivered and are excluded from business metrics."),
        ("Store-night cost rows included", len(store_night_costs), len(store_night_costs), "All enabled stores for every launch-to-data-end date, including nights with zero orders."),
        ("Store-nights with zero night orders", int((store_night_costs["store_night_has_order"] == 0).sum()), int((store_night_costs["store_night_has_order"] == 0).sum()), "Fixed costs retained in contribution margin."),
    ]
    quality_df = pd.DataFrame(
        quality, columns=["issue", "rows_before", "rows_after_or_included", "fix_or_definition"]
    )

    return {
        "raw": raw,
        "raw_unique": raw_unique,
        "orders": delivered,
        "refunds": eligible_refunds,
        "all_refunds": refunds,
        "customers": customers,
        "stores": stores,
        "riders": riders,
        "assignment": assignment,
        "store_night_costs": store_night_costs,
        "prelaunch_orders": prelaunch,
        "postlaunch_orders": postlaunch,
        "night_orders": night_orders,
        "day_orders": day_orders,
        "quality": quality_df,
        "cost_sheet": cost_sheet,
        "duplicate_rows_removed": duplicate_rows_removed,
        "raw_utc_rows": raw_utc_rows,
        "refund_linked_any": int(linked_refunds_any.sum()),
        "refund_unmatched": int((~linked_refunds_any).sum()),
        "refund_customer_mismatches": refund_customer_mismatches,
        "refund_store_mismatches": refund_store_mismatches,
        "store_city_mismatches": store_city_mismatches,
        "observed_end": observed_end,
    }


def _sqlite_frame(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    for column in result.columns:
        if pd.api.types.is_datetime64_any_dtype(result[column]):
            result[column] = result[column].dt.strftime("%Y-%m-%d %H:%M:%S")
        elif result[column].dtype == "bool":
            result[column] = result[column].astype(int)
    return result


def _run_sql(data: Dict[str, object], output_dir: Path) -> Dict[int, pd.DataFrame]:
    conn = sqlite3.connect(":memory:")
    raw = data["raw"]
    raw_table = raw[["order_id", "raw_timestamp_utc"]].copy()
    _sqlite_frame(raw_table).to_sql("raw_orders", conn, index=False, if_exists="replace")
    orders = data["orders"].copy()
    orders["created_at_ist"] = orders["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    sql_orders = orders[
        [
            "order_id", "customer_id", "store_id", "city", "created_at_ist",
            "date", "hour", "hour_band", "week_number", "week_label", "is_night",
            "gmv", "discount", "delivery_fee", "promised_minutes",
            "delivered_minutes", "on_time", "refund_gmv", "net_gmv",
            "variable_margin", "experiment_group",
        ]
    ]
    sql_orders.to_sql("cleaned_delivered_orders", conn, index=False, if_exists="replace")
    refunds = data["refunds"].copy()
    refunds["created_at_ist"] = refunds["created_at_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    refunds[["base_order_id", "refund_gmv", "created_at_ist", "city", "is_night"]].to_sql(
        "linked_refunds", conn, index=False, if_exists="replace"
    )
    _sqlite_frame(data["store_night_costs"][["store_id", "city", "date", "cost_inr"]]).to_sql(
        "store_night_costs", conn, index=False, if_exists="replace"
    )
    assignment = data["assignment"][["customer_id", "experiment_group"]]
    assignment.to_sql("experiment_assignment", conn, index=False, if_exists="replace")

    results = {}
    query_strings = []
    for number, query in QUERY_SQL.items():
        result = pd.read_sql_query(query, conn)
        results[number] = result
        query_strings.append(f"-- Q{number}\n{query.strip()}")
    (output_dir / "queries.sql").write_text(
        "\n\n".join(query_strings) + "\n", encoding="utf-8"
    )
    conn.close()
    return results


def _welch_effect(treatment: np.ndarray, control: np.ndarray) -> Dict[str, float]:
    treatment = np.asarray(treatment, dtype=float)
    control = np.asarray(control, dtype=float)
    difference = float(treatment.mean() - control.mean())
    var_t = treatment.var(ddof=1)
    var_c = control.var(ddof=1)
    se2 = var_t / len(treatment) + var_c / len(control)
    se = math.sqrt(se2)
    df = se2**2 / (
        (var_t / len(treatment)) ** 2 / (len(treatment) - 1)
        + (var_c / len(control)) ** 2 / (len(control) - 1)
    )
    critical = stats.t.ppf(0.975, df)
    p_value = stats.ttest_ind(treatment, control, equal_var=False).pvalue
    return {
        "treatment": float(treatment.mean()),
        "control": float(control.mean()),
        "difference": difference,
        "ci_low": difference - critical * se,
        "ci_high": difference + critical * se,
        "p_value": float(p_value),
        "method": "Welch two-sample t-test on assigned-user outcomes",
    }


def _proportion_effect(treatment: np.ndarray, control: np.ndarray) -> Dict[str, float]:
    treatment = np.asarray(treatment, dtype=float)
    control = np.asarray(control, dtype=float)
    p_t, p_c = treatment.mean(), control.mean()
    diff = float(p_t - p_c)
    se = math.sqrt(p_t * (1 - p_t) / len(treatment) + p_c * (1 - p_c) / len(control))
    pooled = (treatment.sum() + control.sum()) / (len(treatment) + len(control))
    null_se = math.sqrt(pooled * (1 - pooled) * (1 / len(treatment) + 1 / len(control)))
    z = diff / null_se if null_se else 0.0
    return {
        "treatment": float(p_t),
        "control": float(p_c),
        "difference": diff,
        "ci_low": diff - 1.96 * se,
        "ci_high": diff + 1.96 * se,
        "p_value": float(2 * stats.norm.sf(abs(z))),
        "method": "Two-proportion z-test; unpooled 95% CI",
    }


def _ratio_effect(
    numerator_t: np.ndarray,
    denominator_t: np.ndarray,
    numerator_c: np.ndarray,
    denominator_c: np.ndarray,
    seed: int,
    resamples: int = 1200,
) -> Dict[str, float]:
    """Cluster bootstrap CI and user-level randomization p-value for a ratio."""
    numerator_t = np.asarray(numerator_t, dtype=float)
    denominator_t = np.asarray(denominator_t, dtype=float)
    numerator_c = np.asarray(numerator_c, dtype=float)
    denominator_c = np.asarray(denominator_c, dtype=float)
    mean_t = numerator_t.sum() / denominator_t.sum()
    mean_c = numerator_c.sum() / denominator_c.sum()
    observed = float(mean_t - mean_c)
    rng = np.random.default_rng(seed)
    boot = np.empty(resamples)
    for index in range(resamples):
        sample_t = rng.integers(0, len(numerator_t), len(numerator_t))
        sample_c = rng.integers(0, len(numerator_c), len(numerator_c))
        boot[index] = (
            numerator_t[sample_t].sum() / denominator_t[sample_t].sum()
            - numerator_c[sample_c].sum() / denominator_c[sample_c].sum()
        )
    combined_num = np.concatenate([numerator_t, numerator_c])
    combined_den = np.concatenate([denominator_t, denominator_c])
    n_t = len(numerator_t)
    perm = np.empty(resamples)
    for index in range(resamples):
        order = rng.permutation(len(combined_num))
        idx_t, idx_c = order[:n_t], order[n_t:]
        perm[index] = (
            combined_num[idx_t].sum() / combined_den[idx_t].sum()
            - combined_num[idx_c].sum() / combined_den[idx_c].sum()
        )
    p_value = (1 + np.sum(np.abs(perm) >= abs(observed))) / (resamples + 1)
    return {
        "treatment": float(mean_t),
        "control": float(mean_c),
        "difference": observed,
        "ci_low": float(np.quantile(boot, 0.025)),
        "ci_high": float(np.quantile(boot, 0.975)),
        "p_value": float(p_value),
        "method": f"Customer-cluster bootstrap 95% CI and {resamples}-draw assignment permutation test",
    }


def _standardized_mean_difference(a: Iterable[float], b: Iterable[float]) -> float:
    a, b = np.asarray(list(a), dtype=float), np.asarray(list(b), dtype=float)
    pooled = math.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
    return float((a.mean() - b.mean()) / pooled) if pooled else 0.0


def _experiment_analysis(data: Dict[str, object], resamples: int = 1200) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    assignment = data["assignment"][["customer_id", "experiment_group"]].copy()
    orders = data["orders"]
    post = orders.loc[orders["is_launch_period"]].copy()
    post_night = post.loc[post["is_night"] == 1]
    user = assignment.copy()
    for frame, prefix in [
        (post_night, "night"),
        (post.loc[post["is_night"] == 0], "day"),
    ]:
        aggregated = frame.groupby("customer_id").agg(
            **{
                f"{prefix}_orders": ("order_id", "count"),
                f"{prefix}_gmv": ("gmv", "sum"),
                f"{prefix}_variable_margin": ("variable_margin", "sum"),
            }
        )
        user = user.merge(aggregated, on="customer_id", how="left", validate="one_to_one")
    user = user.fillna(
        {
            "night_orders": 0,
            "night_gmv": 0.0,
            "night_variable_margin": 0.0,
            "day_orders": 0,
            "day_gmv": 0.0,
            "day_variable_margin": 0.0,
        }
    )
    for column in ["night_orders", "day_orders"]:
        user[column] = user[column].astype(int)
    user["night_converter"] = (user["night_orders"] > 0).astype(int)
    user["night_aov_num"] = user["night_gmv"]
    user["night_aov_den"] = user["night_orders"]
    user["night_margin_per_order_num"] = user["night_variable_margin"]
    user["night_margin_per_order_den"] = user["night_orders"]
    groups = {
        "free_delivery": user.loc[user["experiment_group"] == "free_delivery"],
        "control": user.loc[user["experiment_group"] == "control"],
    }
    treatment, control = groups["free_delivery"], groups["control"]
    fixed_cost_total = float(data["store_night_costs"]["cost_inr"].sum())
    total_night_orders = int(len(post_night))
    fixed_cost_per_night_order = fixed_cost_total / total_night_orders if total_night_orders else 0.0
    user["night_full_margin"] = (
        user["night_variable_margin"] - fixed_cost_per_night_order * user["night_orders"]
    )
    treatment = user.loc[user["experiment_group"] == "free_delivery"]
    control = user.loc[user["experiment_group"] == "control"]

    metrics = []
    metrics.append(("Night conversion", _proportion_effect(treatment["night_converter"], control["night_converter"]), "share of assigned users"))
    metrics.append(("Night orders per assigned user", _welch_effect(treatment["night_orders"], control["night_orders"]), "orders / assigned user"))
    metrics.append(("Night AOV (gross GMV)", _ratio_effect(treatment["night_aov_num"], treatment["night_aov_den"], control["night_aov_num"], control["night_aov_den"], seed=2026, resamples=resamples), "INR / night order"))
    metrics.append(("Variable margin per assigned user", _welch_effect(treatment["night_variable_margin"], control["night_variable_margin"]), "INR / assigned user"))
    metrics.append(("Fully loaded margin per assigned user", _welch_effect(treatment["night_full_margin"], control["night_full_margin"]), "INR / assigned user"))
    metrics.append(("Variable margin per night order", _ratio_effect(treatment["night_variable_margin"], treatment["night_orders"], control["night_variable_margin"], control["night_orders"], seed=2030, resamples=resamples), "INR / night order"))
    metric_rows = []
    for name, effect, unit in metrics:
        metric_rows.append(
            {
                "metric": name,
                "treatment_free_delivery": effect["treatment"],
                "control": effect["control"],
                "difference_treatment_minus_control": effect["difference"],
                "ci_95_low": effect["ci_low"],
                "ci_95_high": effect["ci_high"],
                "p_value": effect["p_value"],
                "unit": unit,
                "method": effect["method"],
            }
        )
    metric_df = pd.DataFrame(metric_rows)

    city_by_user = data["customers"][["customer_id", "city"]].merge(
        assignment, on="customer_id", how="inner"
    )
    city_table = pd.crosstab(city_by_user["city"], city_by_user["experiment_group"])
    chi2, city_p, _, _ = stats.chi2_contingency(city_table)
    pre = data["prelaunch_orders"].groupby("customer_id").size().rename("pre_orders")
    balance = assignment.merge(pre, on="customer_id", how="left").fillna({"pre_orders": 0})
    a = balance.loc[balance["experiment_group"] == "free_delivery", "pre_orders"].to_numpy()
    b = balance.loc[balance["experiment_group"] == "control", "pre_orders"].to_numpy()
    pre_test = stats.ttest_ind(a, b, equal_var=False)
    randomization = pd.DataFrame(
        [
            {
                "check": "Assignment size",
                "free_delivery": len(treatment),
                "control": len(control),
                "difference_or_test": len(treatment) - len(control),
                "p_value": np.nan,
                "interpretation": "Near-even assigned-user counts; analyze by assigned group.",
            },
            {
                "check": "Customer city distribution",
                "free_delivery": "",
                "control": "",
                "difference_or_test": float(chi2),
                "p_value": float(city_p),
                "interpretation": "Pearson chi-square test across canonical customer cities.",
            },
            {
                "check": "Pre-launch delivered orders per assigned user",
                "free_delivery": float(a.mean()),
                "control": float(b.mean()),
                "difference_or_test": float(a.mean() - b.mean()),
                "p_value": float(pre_test.pvalue),
                "interpretation": f"Welch test; SMD={_standardized_mean_difference(a, b):.4f}.",
            },
        ]
    )

    weekly = post_night.groupby(["week_number", "week_label", "experiment_group"]).agg(
        night_orders=("order_id", "count"),
        customers_ordering=("customer_id", "nunique"),
        gmv=("gmv", "sum"),
        variable_margin=("variable_margin", "sum"),
    ).reset_index()
    group_sizes = assignment.groupby("experiment_group")["customer_id"].nunique().to_dict()
    weekly["assigned_users"] = weekly["experiment_group"].map(group_sizes)
    weekly["orders_per_assigned_user"] = weekly["night_orders"] / weekly["assigned_users"]
    weekly["conversion_pct"] = weekly["customers_ordering"] / weekly["assigned_users"] * 100
    weekly["aov"] = weekly["gmv"] / weekly["night_orders"]
    weekly["treatment_lift_pct"] = np.nan
    for week in weekly["week_number"].unique():
        rows = weekly["week_number"] == week
        values = weekly.loc[rows].set_index("experiment_group")["orders_per_assigned_user"]
        if "free_delivery" in values and "control" in values and values["control"]:
            weekly.loc[rows, "treatment_lift_pct"] = (
                values["free_delivery"] / values["control"] - 1
            ) * 100
    return metric_df, randomization, weekly, user


def _bonus_analysis(data: Dict[str, object]) -> Tuple[pd.DataFrame, pd.DataFrame]:
    orders = data["orders"]
    post = orders.loc[orders["is_launch_period"]].copy()
    customer_ids = data["customers"]["customer_id"]
    night_customers = set(post.loc[post["is_night"] == 1, "customer_id"])
    user = pd.DataFrame({"customer_id": customer_ids})
    user["night_user"] = user["customer_id"].isin(night_customers).astype(int)
    day_post = post.loc[post["is_night"] == 0].groupby("customer_id").agg(
        day_orders=("order_id", "count"), day_gmv=("gmv", "sum")
    )
    pre_day = data["prelaunch_orders"].loc[data["prelaunch_orders"]["is_night"] == 0].groupby(
        "customer_id"
    ).size().rename("pre_day_orders")
    user = user.merge(day_post, on="customer_id", how="left").merge(
        pre_day, on="customer_id", how="left"
    ).fillna({"day_orders": 0, "day_gmv": 0.0, "pre_day_orders": 0})
    night_day = user.loc[user["night_user"] == 1, "day_orders"].to_numpy()
    nonnight_day = user.loc[user["night_user"] == 0, "day_orders"].to_numpy()
    effect = _welch_effect(night_day, nonnight_day)
    a_pre = user.loc[user["night_user"] == 1, "pre_day_orders"].to_numpy()
    b_pre = user.loc[user["night_user"] == 0, "pre_day_orders"].to_numpy()
    rows = [
        {
            "comparison": "Post-launch daytime orders per customer",
            "night_users": effect["treatment"],
            "customers_without_night_orders": effect["control"],
            "difference": effect["difference"],
            "ci_95_low": effect["ci_low"],
            "ci_95_high": effect["ci_high"],
            "p_value": effect["p_value"],
            "note": "Descriptive association only; night-user status is self-selected.",
        },
        {
            "comparison": "Pre-launch daytime orders per customer (context)",
            "night_users": float(a_pre.mean()),
            "customers_without_night_orders": float(b_pre.mean()),
            "difference": float(a_pre.mean() - b_pre.mean()),
            "ci_95_low": np.nan,
            "ci_95_high": np.nan,
            "p_value": float(stats.ttest_ind(a_pre, b_pre, equal_var=False).pvalue),
            "note": "Pre-period difference indicates baseline selection; not a causal estimate.",
        },
    ]
    bonus_day = pd.DataFrame(rows)

    launch_weeks = post.loc[post["is_night"] == 1].copy()
    weekly = launch_weeks.groupby("week_number").agg(
        night_orders=("order_id", "count"), customers=("customer_id", "nunique")
    ).reindex(range(1, 10), fill_value=0)
    weekly["week_label"] = [f"Launch week {index:02d}" for index in weekly.index]
    weekly["complete_week"] = weekly.index <= 8
    training = weekly.loc[weekly["complete_week"], "night_orders"].to_numpy(dtype=float)
    x = np.arange(1, len(training) + 1, dtype=float)
    slope, intercept, _, _, _ = stats.linregress(x, training)
    residual = training - (intercept + slope * x)
    residual_se = math.sqrt(float(np.sum(residual**2)) / max(1, len(training) - 2))
    xbar = float(x.mean())
    sxx = float(np.sum((x - xbar) ** 2))
    dof = len(training) - 2
    tcrit = float(stats.t.ppf(0.975, dof))
    forecast_rows = []
    future_x = np.arange(9, 13, dtype=float)
    for horizon, future_week in enumerate(future_x, start=1):
        point = intercept + slope * future_week
        pred_se = residual_se * math.sqrt(
            1 + 1 / len(training) + (future_week - xbar) ** 2 / sxx
        )
        forecast_rows.append(
            {
                "week_number": horizon,
                "week_label": f"Forecast week +{horizon}",
                "forecast_night_orders": max(0.0, point),
                "prediction_interval_95_low": max(0.0, point - tcrit * pred_se),
                "prediction_interval_95_high": max(0.0, point + tcrit * pred_se),
                "method": "OLS linear trend on eight complete launch weeks; 95% prediction interval",
            }
        )
    forecast = pd.DataFrame(forecast_rows)
    horizon_sum = float(future_x.sum())
    aggregate_se = residual_se * math.sqrt(
        len(future_x)
        + len(future_x) ** 2 / len(training)
        + (horizon_sum - len(future_x) * xbar) ** 2 / sxx
    )
    aggregate_center = float(np.sum(intercept + slope * future_x))
    total = {
        "week_number": "4-week total",
        "week_label": "Four-week forecast total",
        "forecast_night_orders": max(0.0, aggregate_center),
        "prediction_interval_95_low": max(0.0, aggregate_center - tcrit * aggregate_se),
        "prediction_interval_95_high": max(0.0, aggregate_center + tcrit * aggregate_se),
        "method": "OLS linear trend on eight complete launch weeks; 95% aggregate prediction interval",
    }
    forecast = pd.concat([forecast, pd.DataFrame([total])], ignore_index=True)
    return bonus_day, forecast


def _format_answers(
    sql_results: Dict[int, pd.DataFrame],
    duplicate_rows_removed: int,
    raw_utc_rows: int,
    experiment: pd.DataFrame,
) -> pd.DataFrame:
    questions = {
        1: "How many delivered orders are there after cleaning (all 16 weeks)?",
        2: "What is net GMV by city since launch, ranked?",
        3: "What share of orders since launch are night orders?",
        4: "What is average GMV order value for night and day orders since launch?",
        5: "What is on-time delivery percentage for night and day since launch?",
        6: "What is contribution margin per order for night and day since launch?",
        7: "Which city has the most negative contribution margin per night order?",
        8: "What is the night repeat rate?",
        9: "What is refunded GMV as a percentage of GMV for night and day?",
        10: "How many duplicate order rows were removed?",
        11: "How many raw rows have timestamps stamped in UTC?",
        12: "How many night orders per assigned user in each experiment group, and what is the lift?",
    }
    exp = experiment.set_index("metric")
    output = []

    def add(number: int, answer: str) -> None:
        output.append(
            {
                "question_number": number,
                "question": questions[number],
                "answer": answer,
                "query": QUERY_SQL[number],
            }
        )

    add(1, f"{int(sql_results[1].iloc[0, 0]):,}")
    city_lines = [
        f"{index + 1}. {row.city}: INR {row.net_gmv:,.2f}"
        for index, row in sql_results[2].iterrows()
    ]
    add(2, "\n".join(city_lines))
    add(3, f"{float(sql_results[3].iloc[0, 0]):.2f}%")
    add(
        4,
        "; ".join(
            f"{row.period}: INR {row.average_order_value:,.2f} (n={int(row.orders):,})"
            for row in sql_results[4].itertuples()
        ),
    )
    add(
        5,
        "; ".join(
            f"{row.period}: {row.on_time_pct:.2f}% (n={int(row.orders):,})"
            for row in sql_results[5].itertuples()
        ),
    )
    add(
        6,
        "; ".join(
            f"{row.period}: INR {row.contribution_margin_per_order:,.2f} (n={int(row.orders):,})"
            for row in sql_results[6].itertuples()
        ),
    )
    city_row = sql_results[7].iloc[0]
    add(7, f"{city_row['city']}: INR {city_row['night_margin_per_order']:,.2f} per night order")
    repeat = sql_results[8].iloc[0]
    add(
        8,
        f"{repeat['repeat_rate_pct']:.2f}% "
        f"({int(repeat['repeat_customers']):,}/{int(repeat['night_customers']):,} night customers)",
    )
    add(
        9,
        "; ".join(
            f"{row.period}: {row.refund_rate_pct:.2f}% "
            f"(refunds INR {row.refunded_gmv:,.2f} / GMV INR {row.gmv:,.2f})"
            for row in sql_results[9].itertuples()
        ),
    )
    add(10, f"{duplicate_rows_removed:,} duplicate rows")
    add(11, f"{raw_utc_rows:,} raw rows")
    q12 = sql_results[12].set_index("experiment_group")
    free = float(q12.loc["free_delivery", "night_orders_per_assigned_user"])
    control = float(q12.loc["control", "night_orders_per_assigned_user"])
    lift = (free / control - 1) * 100 if control else float("nan")
    add(
        12,
        f"Free delivery {free:.4f}; control {control:.4f} night orders/assigned user; "
        f"lift {lift:+.2f}%. Experiment effect and uncertainty are in experiment_metrics.csv.",
    )
    return pd.DataFrame(output)


def run_analysis(
    data_dir: str | Path,
    output_dir: str | Path,
    resamples: int = 1200,
) -> Dict[str, object]:
    data_dir, output_dir = Path(data_dir), Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    data = _prepare_data(data_dir)
    sql_results = _run_sql(data, output_dir)
    experiment, randomization, weekly_experiment, user_metrics = _experiment_analysis(
        data, resamples=resamples
    )
    bonus_day, forecast = _bonus_analysis(data)
    answers = _format_answers(
        sql_results,
        data["duplicate_rows_removed"],
        data["raw_utc_rows"],
        experiment,
    )

    data["quality"].to_csv(output_dir / "data_quality_audit.csv", index=False)
    answers.to_csv(output_dir / "answer_table.csv", index=False)
    experiment.to_csv(output_dir / "experiment_metrics.csv", index=False)
    randomization.to_csv(output_dir / "randomization_checks.csv", index=False)
    weekly_experiment.to_csv(output_dir / "experiment_weekly.csv", index=False)
    bonus_day.to_csv(output_dir / "bonus_daytime_behavior.csv", index=False)
    forecast.to_csv(output_dir / "bonus_4_week_forecast.csv", index=False)
    user_metrics.to_csv(output_dir / "experiment_user_metrics.csv.gz", index=False, compression="gzip")

    orders = data["orders"].copy()
    all_night = orders.loc[orders["is_launch_period"] & (orders["is_night"] == 1)]
    store_cost_by_city = data["store_night_costs"].groupby("city")["cost_inr"].sum()
    night_orders_by_city = all_night.groupby("city").size()
    city_hour_rows = []
    for (city, band), frame in orders.loc[orders["is_launch_period"]].groupby(["city", "hour_band"]):
        fixed = float(store_cost_by_city.get(city, 0.0)) if band == "Night" else 0.0
        count = len(frame)
        city_hour_rows.append(
            {
                "city": city,
                "hour_band": band,
                "orders": count,
                "gross_gmv": frame["gmv"].sum(),
                "net_gmv": frame["net_gmv"].sum(),
                "average_order_value": frame["gmv"].mean(),
                "variable_margin_total": frame["variable_margin"].sum(),
                "night_store_cost_total": fixed,
                "contribution_margin_total": frame["variable_margin"].sum() - fixed,
                "contribution_margin_per_order": (frame["variable_margin"].sum() - fixed) / count if count else np.nan,
            }
        )
    pd.DataFrame(city_hour_rows).to_csv(output_dir / "city_hour_band_economics.csv", index=False)

    launch_orders = orders.loc[orders["is_launch_period"]].copy()
    fixed_cost_total = float(data["store_night_costs"]["cost_inr"].sum())
    total_night_order_count = int((launch_orders["is_night"] == 1).sum())
    fixed_cost_per_order = fixed_cost_total / total_night_order_count if total_night_order_count else 0
    launch_orders["fixed_cost_allocation_per_night_order"] = np.where(
        launch_orders["is_night"] == 1, fixed_cost_per_order, 0.0
    )
    launch_orders["fully_loaded_margin"] = (
        launch_orders["variable_margin"] - launch_orders["fixed_cost_allocation_per_night_order"]
    )
    all_orders_out = launch_orders[
        [
            "order_id", "customer_id", "store_id", "rider_id", "city", "created_at_ist",
            "date", "hour", "hour_band", "week_number", "week_label", "is_night",
            "gmv", "discount", "delivery_fee", "refund_gmv", "net_gmv", "on_time",
            "experiment_group", "net_revenue", "rider_cost", "packaging_cost",
            "variable_margin", "fixed_cost_allocation_per_night_order", "fully_loaded_margin",
        ]
    ]
    all_orders_out.to_csv(
        output_dir / "dashboard_orders.csv.gz", index=False, compression="gzip"
    )
    data["store_night_costs"].to_csv(output_dir / "store_night_costs.csv", index=False)
    data["raw"][["order_id", "city_raw", "city", "created_at", "created_at_ist", "raw_timestamp_utc", "status", "is_test"]].to_csv(
        output_dir / "raw_quality_sample.csv.gz", index=False, compression="gzip"
    )

    result = {
        "data": data,
        "sql_results": sql_results,
        "answers": answers,
        "experiment": experiment,
        "randomization": randomization,
        "weekly_experiment": weekly_experiment,
        "bonus_daytime": bonus_day,
        "forecast": forecast,
        "fixed_cost_total": fixed_cost_total,
        "night_store_nights": len(data["store_night_costs"]),
        "observed_end": data["observed_end"],
        "cleaned_orders_path": output_dir / "dashboard_orders.csv.gz",
    }
    (output_dir / "analysis_summary.json").write_text(
        json.dumps(
            {
                "cleaned_delivered_orders": len(data["orders"]),
                "duplicate_rows_removed": data["duplicate_rows_removed"],
                "raw_utc_rows": data["raw_utc_rows"],
                "refund_linked_any": data["refund_linked_any"],
                "refund_unmatched": data["refund_unmatched"],
                "night_store_cost_total_inr": fixed_cost_total,
                "night_store_nights": len(data["store_night_costs"]),
                "observed_end_ist": str(data["observed_end"].date()),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return result
