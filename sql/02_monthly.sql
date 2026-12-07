-- 02 月ごとの売上と、前の年の同じ月とのちがい（LAG で12か月前を引く）
WITH m AS (
  SELECT month, SUM(sales) AS sales, COUNT(*) AS orders
  FROM order_sales
  GROUP BY month
)
SELECT month                                         AS 月,
       sales                                         AS 売上,
       orders                                        AS 注文数,
       LAG(sales, 12) OVER (ORDER BY month)          AS 前の年の同じ月,
       ROUND(100.0 * (sales - LAG(sales, 12) OVER (ORDER BY month))
             / LAG(sales, 12) OVER (ORDER BY month), 1) AS 前の年との差_パーセント
FROM m
ORDER BY month;
