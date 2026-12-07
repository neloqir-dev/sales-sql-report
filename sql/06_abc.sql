-- 06 商品の ABC 分析（直近12か月）：売上の多い順に足していき、70% までを A、90% までを B、残りを C
WITH s AS (
  SELECT p.id, p.name, p.category, SUM(i.quantity * i.unit_price) AS sales
  FROM orders o
  JOIN order_items i ON i.order_id = o.id
  JOIN products p ON p.id = i.product_id
  WHERE o.status = 'paid' AND substr(o.ordered_at, 1, 7) BETWEEN '2025-12' AND '2026-11'
  GROUP BY p.id
),
r AS (
  SELECT *,
         SUM(sales) OVER (ORDER BY sales DESC, id ROWS UNBOUNDED PRECEDING) AS running,
         SUM(sales) OVER () AS total
  FROM s
)
SELECT name                                        AS 商品,
       category                                    AS 種類,
       sales                                       AS 明細の代金,
       ROUND(100.0 * running / total, 1)           AS 足した割合_パーセント,
       CASE WHEN 1.0 * (running - sales) / total < 0.70 THEN 'A'
            WHEN 1.0 * (running - sales) / total < 0.90 THEN 'B'
            ELSE 'C' END                           AS 区分
FROM r
ORDER BY sales DESC, id;
