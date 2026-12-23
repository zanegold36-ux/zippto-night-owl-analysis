-- Q1
SELECT COUNT(*) AS delivered_orders
FROM cleaned_delivered_orders;

-- Q2
WITH refund_by_order AS (
    SELECT base_order_id, SUM(refund_gmv) AS refund_gmv
    FROM linked_refunds GROUP BY base_order_id
)
SELECT o.city, SUM(o.gmv - COALESCE(r.refund_gmv, 0)) AS net_gmv
FROM cleaned_delivered_orders o
LEFT JOIN refund_by_order r ON r.base_order_id = o.order_id
WHERE o.created_at_ist >= '2026-09-28 00:00:00'
GROUP BY o.city
ORDER BY net_gmv DESC;

-- Q3
SELECT 100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*) AS night_share_pct
FROM cleaned_delivered_orders
WHERE created_at_ist >= '2026-09-28 00:00:00';

-- Q4
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       AVG(gmv) AS average_order_value, COUNT(*) AS orders
FROM cleaned_delivered_orders
WHERE created_at_ist >= '2026-09-28 00:00:00'
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 0 ELSE 1 END;

-- Q5
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END) AS on_time_pct,
       COUNT(*) AS orders
FROM cleaned_delivered_orders
WHERE created_at_ist >= '2026-09-28 00:00:00'
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 0 ELSE 1 END;

-- Q6
SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
       (SUM(variable_margin) - CASE WHEN is_night = 1
          THEN (SELECT SUM(cost_inr) FROM store_night_costs) ELSE 0 END) / COUNT(*) AS contribution_margin_per_order,
       COUNT(*) AS orders
FROM cleaned_delivered_orders
WHERE created_at_ist >= '2026-09-28 00:00:00'
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 0 ELSE 1 END;

-- Q7
SELECT o.city,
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
LIMIT 1;

-- Q8
WITH customer_nights AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM cleaned_delivered_orders
    WHERE created_at_ist >= '2026-09-28 00:00:00' AND is_night = 1
    GROUP BY customer_id
)
SELECT 100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*) AS repeat_rate_pct,
       COUNT(*) AS night_customers,
       SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers
FROM customer_nights;

-- Q9
WITH refund_by_order AS (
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
ORDER BY CASE period WHEN 'Night' THEN 0 ELSE 1 END;

-- Q10
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders;

-- Q11
SELECT SUM(raw_timestamp_utc) AS raw_utc_rows
FROM raw_orders;

-- Q12
WITH night_orders AS (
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
ORDER BY a.experiment_group;
