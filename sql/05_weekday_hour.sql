-- 05 曜日と時間帯ごとの注文の数（直近12か月）。strftime('%w') は 0=日曜
SELECT CAST(strftime('%w', ordered_at) AS INTEGER)                AS 曜日,
       CAST(substr(ordered_at, 12, 2) AS INTEGER) / 3 * 3         AS 時間帯の始め,
       COUNT(*)                                                   AS 注文数
FROM order_sales
WHERE month BETWEEN '2025-12' AND '2026-11'
GROUP BY 1, 2
ORDER BY 1, 2;
