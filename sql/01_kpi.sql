-- 01 まとめの数字：直近12か月（2025-12〜2026-11）と、その前の12か月
-- 売上は order_sales（支払い済みの「商品の代金 − クーポン」、送料なし）
WITH periods(label, first_month, last_month) AS (
  VALUES ('直近12か月', '2025-12', '2026-11'),
         ('その前の12か月', '2024-12', '2025-11')
),
p AS (
  SELECT periods.label, periods.first_month, periods.last_month,
         COALESCE(SUM(s.sales), 0)     AS sales,
         COUNT(s.order_id)             AS orders,
         COUNT(DISTINCT s.customer_id) AS customers
  FROM periods
  LEFT JOIN order_sales s ON s.month BETWEEN periods.first_month AND periods.last_month
  GROUP BY periods.label
)
SELECT label                                   AS 期間,
       sales                                   AS 売上,
       orders                                  AS 注文数,
       customers                               AS お客の数,
       CAST(ROUND(1.0 * sales / orders) AS INTEGER) AS 平均の注文額,
       first_month                             AS 始まりの月,
       last_month                              AS 終わりの月
FROM p
ORDER BY label = 'その前の12か月';
