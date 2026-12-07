-- 01 まとめの数字：直近12か月（2025-12〜2026-11）と、その前の12か月
-- 売上は order_sales（支払い済みの「商品の代金 − クーポン」、送料なし）
WITH periods(label, first_month, last_month) AS (
  VALUES ('直近12か月', '2025-12', '2026-11'),
         ('その前の12か月', '2024-12', '2025-11')
),
p AS (
  SELECT periods.label,
         SUM(s.sales)                  AS sales,
         COUNT(*)                      AS orders,
         COUNT(DISTINCT s.customer_id) AS customers
  FROM periods
  JOIN order_sales s ON s.month BETWEEN periods.first_month AND periods.last_month
  GROUP BY periods.label
)
SELECT label                                   AS 期間,
       sales                                   AS 売上,
       orders                                  AS 注文数,
       customers                               AS お客の数,
       CAST(ROUND(1.0 * sales / orders) AS INTEGER) AS 平均の注文額
FROM p
ORDER BY label = 'その前の12か月';
