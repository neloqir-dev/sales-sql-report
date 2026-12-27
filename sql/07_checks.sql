-- 07 データの確かめ（集計の前に見る）。どれも 0 なら問題なし（取り消しの割合だけは参考）
SELECT '明細の無い注文' AS 確かめること,
       (SELECT COUNT(*) FROM orders o WHERE NOT EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.id)) AS 数
UNION ALL
-- 数字の並びだけでなく、本当にある日時かも見る（27時や2月30日は、読み直すと元の文字と同じにならない）
SELECT '日時の形がちがう注文',
       (SELECT COUNT(*) FROM orders WHERE ordered_at NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] [0-9][0-9]:[0-9][0-9]'
           OR strftime('%Y-%m-%d %H:%M', ordered_at, '+0 days') IS NOT ordered_at)
UNION ALL
SELECT 'クーポンが代金より大きい注文',
       (SELECT COUNT(*) FROM order_sales WHERE sales <= 0)
UNION ALL
SELECT '商品の値段とちがう単価の明細',
       (SELECT COUNT(*) FROM order_items i JOIN products p ON p.id = i.product_id WHERE i.unit_price <> p.price)
UNION ALL
SELECT '取り消しの注文（参考）',
       (SELECT COUNT(*) FROM orders WHERE status = 'cancelled');
