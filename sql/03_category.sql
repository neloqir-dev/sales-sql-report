-- 03 種類ごとの売上と、売上全体に占める割合（直近12か月）
-- クーポンは注文ごとなので、ここでは明細の代金だけで割合を出す（README に書いた）
WITH c AS (
  SELECT p.category, SUM(i.quantity * i.unit_price) AS sales, SUM(i.quantity) AS units
  FROM orders o
  JOIN order_items i ON i.order_id = o.id
  JOIN products p ON p.id = i.product_id
  WHERE o.status = 'paid' AND substr(o.ordered_at, 1, 7) BETWEEN '2025-12' AND '2026-11'
  GROUP BY p.category
)
SELECT category                                         AS 種類,
       sales                                            AS 明細の代金,
       units                                            AS 個数,
       ROUND(100.0 * sales / SUM(sales) OVER (), 1)     AS 割合_パーセント
FROM c
ORDER BY sales DESC;
