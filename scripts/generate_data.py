"""架空の注文データを作り、SQLite のファイル（data/sales.db）に入れる。

見本（架空のデータ）。乱数のたねを決めているので、何度作っても同じデータになる。
季節の山（5月の新茶・7〜8月の水出し・12月の贈り物）や、2年めの伸びは、ここで「入れた」もの。
レポートに出る傾向は、本物の店の発見ではなく、このプログラムが作った形である。
"""
from __future__ import annotations

import argparse
import datetime as dt
import random
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = 20261207
START = dt.date(2024, 12, 1)   # 24か月：2024-12 〜 2026-11
MONTHS = 24

PRODUCTS = [
    ("煎茶 やぶきた 100g", "緑茶", 1080), ("深蒸し煎茶 100g", "緑茶", 1296), ("新茶 一番摘み 80g", "緑茶", 1944),
    ("玉露 50g", "緑茶", 2160), ("抹茶 30g", "緑茶", 1620), ("水出し煎茶 ティーバッグ", "緑茶", 864),
    ("ほうじ茶 100g", "ほうじ茶・番茶", 756), ("焙じ番茶 200g", "ほうじ茶・番茶", 648), ("玄米茶 200g", "ほうじ茶・番茶", 702),
    ("和紅茶 50g", "紅茶", 1188), ("和紅茶 ティーバッグ", "紅茶", 972), ("ゆず和紅茶", "紅茶", 1080),
    ("贈り物 煎茶二種", "贈り物", 3240), ("贈り物 玉露と煎茶", "贈り物", 5400), ("贈り物 季節の三種", "贈り物", 4320),
    ("急須 常滑 300ml", "茶器", 4950), ("湯のみ 二客", "茶器", 3300), ("茶こし", "茶器", 1100),
]
PREFS = ["沖縄", "東京", "大阪", "福岡", "愛知", "北海道", "神奈川", "京都", "広島", "宮城"]
CHANNELS = [("検索", 0.4), ("SNS", 0.25), ("紹介", 0.15), ("広告", 0.2)]

# 月ごとの季節の重み（1〜12月）。5月の新茶・7〜8月・12月の贈り物に山を「入れて」いる
SEASON = {1: 0.9, 2: 0.8, 3: 0.9, 4: 1.0, 5: 1.5, 6: 1.1, 7: 1.2, 8: 1.2, 9: 0.9, 10: 1.0, 11: 1.1, 12: 1.6}
CATEGORY_SEASON = {"緑茶": {5: 2.2, 7: 1.4, 8: 1.4}, "贈り物": {12: 3.5, 7: 1.6}, "紅茶": {1: 1.4, 2: 1.4, 11: 1.3}}


def month_start(i: int) -> dt.date:
    y, m = divmod(START.month - 1 + i, 12)
    return dt.date(START.year + y, m + 1, 1)


def build(path: Path, seed: int = SEED) -> dict:
    rnd = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript((ROOT / "sql" / "schema.sql").read_text(encoding="utf-8"))
    con.executemany("INSERT INTO products (id, name, category, price) VALUES (?, ?, ?, ?)",
                    [(i + 1, *p) for i, p in enumerate(PRODUCTS)])

    customers, orders, items = [], [], []
    order_id = 0
    for mi in range(MONTHS):
        first = month_start(mi)
        nxt = month_start(mi + 1)
        days = (nxt - first).days
        # 新しいお客の数：2年めは少し増える（これも入れた形）
        new_count = int(80 * SEASON[first.month] * (1.0 + 0.25 * (mi >= 12)) + rnd.randint(-8, 8))
        for _ in range(new_count):
            cid = len(customers) + 1
            ch = rnd.choices([c for c, _ in CHANNELS], [w for _, w in CHANNELS])[0]
            customers.append((cid, rnd.choice(PREFS), ch))
            loyal = rnd.random() < (0.45 if ch == "紹介" else 0.3)
            # 最初の注文と、そのあとの注文（何か月かおきに、だんだん来なくなる）
            when = first + dt.timedelta(days=rnd.randrange(days))
            keep = 0.75 if loyal else 0.3
            while when < month_start(MONTHS):
                order_id += 1
                hour = rnd.choices(range(24), [1, 1, 0.5, 0.3, 0.3, 0.5, 1, 2, 3, 3, 3, 4, 5, 4, 3, 3, 3, 3, 4, 6, 8, 9, 7, 3])[0]
                if when.weekday() >= 5 and rnd.random() < 0.3:
                    hour = rnd.choice([9, 10, 11, 14, 15])
                stamp = f"{when.isoformat()} {hour:02d}:{rnd.randrange(60):02d}"
                status = "cancelled" if rnd.random() < 0.03 else "paid"
                n_lines = rnd.choices([1, 2, 3, 4], [0.45, 0.33, 0.15, 0.07])[0]
                weights = [category_weight(p[1], when.month) for p in PRODUCTS]
                chosen = set()
                while len(chosen) < n_lines:
                    chosen.add(rnd.choices(range(len(PRODUCTS)), weights)[0])
                subtotal = 0
                for pi in sorted(chosen):
                    q = rnd.choices([1, 2, 3], [0.75, 0.2, 0.05])[0]
                    items.append((order_id, pi + 1, q, PRODUCTS[pi][2]))
                    subtotal += q * PRODUCTS[pi][2]
                coupon = 300 if rnd.random() < 0.12 else 0
                shipping = 0 if subtotal >= 5000 else 550
                orders.append((order_id, cid, stamp, status, min(coupon, subtotal - 1), shipping))
                if rnd.random() > keep:
                    break
                when = when + dt.timedelta(days=rnd.randint(25, 110))
    orders.sort(key=lambda o: (o[2], o[0]))
    con.executemany("INSERT INTO customers VALUES (?, ?, ?)", customers)
    con.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)", orders)
    con.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?)", items)
    con.commit()
    con.close()
    return {"customers": len(customers), "orders": len(orders), "items": len(items)}


def category_weight(category: str, month: int) -> float:
    return CATEGORY_SEASON.get(category, {}).get(month, 1.0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="架空の注文データを作る")
    ap.add_argument("--out", default=str(ROOT / "data" / "sales.db"))
    args = ap.parse_args()
    counts = build(Path(args.out))
    print(f"{args.out} を作りました：お客 {counts['customers']}・注文 {counts['orders']}・注文の明細 {counts['items']}")
