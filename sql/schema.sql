-- 架空のお茶のネットの店「茶の葉 こもれび」の注文データ（見本・架空のデータ）
PRAGMA foreign_keys = ON;

CREATE TABLE customers (
  id          INTEGER PRIMARY KEY,
  prefecture  TEXT NOT NULL,
  channel     TEXT NOT NULL CHECK (channel IN ('検索', 'SNS', '紹介', '広告'))
);

CREATE TABLE products (
  id        INTEGER PRIMARY KEY,
  name      TEXT NOT NULL,
  category  TEXT NOT NULL,
  price     INTEGER NOT NULL CHECK (price > 0)   -- 税込みの円
);

CREATE TABLE orders (
  id               INTEGER PRIMARY KEY,
  customer_id      INTEGER NOT NULL REFERENCES customers(id),
  ordered_at       TEXT NOT NULL,                -- 日本時間 'YYYY-MM-DD HH:MM'
  status           TEXT NOT NULL CHECK (status IN ('paid', 'cancelled')),
  coupon_discount  INTEGER NOT NULL DEFAULT 0 CHECK (coupon_discount >= 0),
  shipping_fee     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE order_items (
  order_id    INTEGER NOT NULL REFERENCES orders(id),
  product_id  INTEGER NOT NULL REFERENCES products(id),
  quantity    INTEGER NOT NULL CHECK (quantity > 0),
  unit_price  INTEGER NOT NULL CHECK (unit_price > 0),
  PRIMARY KEY (order_id, product_id)
);

CREATE INDEX idx_orders_customer ON orders(customer_id, ordered_at);
CREATE INDEX idx_orders_at ON orders(ordered_at);

-- 売上の決め方（すべての集計でこれを使う）：支払い済みの注文の「商品の代金 − クーポン」。送料は入れない
CREATE VIEW order_sales AS
SELECT o.id AS order_id,
       o.customer_id,
       o.ordered_at,
       substr(o.ordered_at, 1, 7) AS month,
       SUM(i.quantity * i.unit_price) - o.coupon_discount AS sales
FROM orders o
JOIN order_items i ON i.order_id = o.id
WHERE o.status = 'paid'
GROUP BY o.id;
