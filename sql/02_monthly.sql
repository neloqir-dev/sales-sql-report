-- 02 月ごとの売上と、前の年の同じ月とのちがい（LAG で12か月前を引く）
-- 注文の無い月も 0 円の行として並べる。行が抜けると、LAG の「12行前」が「12か月前」とずれるため
WITH RECURSIVE m AS (
  SELECT month, SUM(sales) AS sales, COUNT(*) AS orders
  FROM order_sales
  GROUP BY month
),
calendar(month) AS (
  SELECT MIN(month) FROM m
  UNION ALL
  SELECT strftime('%Y-%m', month || '-01', '+1 month') FROM calendar
  WHERE month < (SELECT MAX(month) FROM m)
),
f AS (
  SELECT c.month, COALESCE(m.sales, 0) AS sales, COALESCE(m.orders, 0) AS orders
  FROM calendar c
  LEFT JOIN m ON m.month = c.month
)
SELECT month                                         AS 月,
       sales                                         AS 売上,
       orders                                        AS 注文数,
       LAG(sales, 12) OVER (ORDER BY month)          AS 前の年の同じ月,
       ROUND(100.0 * (sales - LAG(sales, 12) OVER (ORDER BY month))
             / LAG(sales, 12) OVER (ORDER BY month), 1) AS 前の年との差_パーセント
FROM f
ORDER BY month;
