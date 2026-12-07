-- 04 初めて買った月ごとの「また買った人」の割合（コホート）
-- 初めて買った月を 0 か月めとして、1・2・3・6 か月めに注文があった人の割合
WITH first AS (
  SELECT customer_id, MIN(month) AS cohort
  FROM order_sales
  GROUP BY customer_id
),
activity AS (
  SELECT DISTINCT f.cohort, s.customer_id,
         (CAST(substr(s.month, 1, 4) AS INTEGER) * 12 + CAST(substr(s.month, 6, 2) AS INTEGER))
       - (CAST(substr(f.cohort, 1, 4) AS INTEGER) * 12 + CAST(substr(f.cohort, 6, 2) AS INTEGER)) AS months_after
  FROM order_sales s
  JOIN first f ON f.customer_id = s.customer_id
),
size AS (SELECT cohort, COUNT(*) AS n FROM first GROUP BY cohort)
SELECT size.cohort AS 初めて買った月,
       size.n      AS 人数,
       ROUND(100.0 * SUM(a.months_after = 1) / size.n, 1) AS 一か月め,
       ROUND(100.0 * SUM(a.months_after = 2) / size.n, 1) AS 二か月め,
       ROUND(100.0 * SUM(a.months_after = 3) / size.n, 1) AS 三か月め,
       ROUND(100.0 * SUM(a.months_after = 6) / size.n, 1) AS 六か月め
FROM size
JOIN activity a ON a.cohort = size.cohort
WHERE size.cohort <= '2026-05'   -- 6か月めまで見られる月だけ
GROUP BY size.cohort
ORDER BY size.cohort;
