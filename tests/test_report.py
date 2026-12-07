"""SQL の答えを、Python で別に数え直して確かめる（同じまちがいを両方でしないよう、SQL を使わずに数える）"""
from __future__ import annotations

import collections
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_report  # noqa: E402
import generate_data  # noqa: E402

RECENT = ("2025-12", "2026-11")


def round1(x: float) -> float:
    """SQLite の ROUND(x, 1) と同じく、5 は切り上げる（Python の round は偶数に寄せるので使わない）"""
    from decimal import ROUND_HALF_UP, Decimal
    return float(Decimal(repr(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
BEFORE = ("2024-12", "2025-11")


class ReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "sales.db"
        cls.counts = generate_data.build(cls.db)
        cls.con = sqlite3.connect(cls.db)
        raw = cls.con.execute("SELECT id, customer_id, ordered_at, status, coupon_discount FROM orders").fetchall()
        items = cls.con.execute("SELECT order_id, product_id, quantity, unit_price FROM order_items").fetchall()
        cls.cat = dict(cls.con.execute("SELECT id, category FROM products"))
        cls.name = dict(cls.con.execute("SELECT id, name FROM products"))
        by_order = collections.defaultdict(list)
        for oid, pid, q, up in items:
            by_order[oid].append((pid, q, up))
        cls.paid = []  # (order_id, customer, month, at, sales, lines)
        for oid, cid, at, status, coupon in raw:
            if status != "paid":
                continue
            lines = by_order[oid]
            cls.paid.append((oid, cid, at[:7], at, sum(q * up for _, q, up in lines) - coupon, lines))

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        cls.tmp.cleanup()

    def q(self, name):
        cols, rows, _ = build_report.run(self.con, name)
        return cols, rows

    def test_データは毎回同じ_たねを決めているので(self):
        with tempfile.TemporaryDirectory() as d:
            again = generate_data.build(Path(d) / "x.db")
        self.assertEqual(again, self.counts)

    def test_01_まとめ(self):
        _, rows = self.q("01_kpi.sql")
        for label, (a, b) in (("直近12か月", RECENT), ("その前の12か月", BEFORE)):
            sel = [p for p in self.paid if a <= p[2] <= b]
            row = next(r for r in rows if r[0] == label)
            self.assertEqual(row[1], sum(p[4] for p in sel))
            self.assertEqual(row[2], len(sel))
            self.assertEqual(row[3], len({p[1] for p in sel}))
            self.assertEqual(row[4], round(row[1] / row[2]))

    def test_02_月ごと_前の年との差(self):
        _, rows = self.q("02_monthly.sql")
        monthly = collections.Counter()
        for p in self.paid:
            monthly[p[2]] += p[4]
        self.assertEqual([r[0] for r in rows], sorted(monthly))
        for i, r in enumerate(rows):
            self.assertEqual(r[1], monthly[r[0]])
            if i < 12:
                self.assertIsNone(r[3])
            else:
                prev = monthly[rows[i - 12][0]]
                self.assertEqual(r[3], prev)
                self.assertAlmostEqual(r[4], round1(100 * (r[1] - prev) / prev), places=6)

    def test_03_種類ごとの割合は足して100(self):
        _, rows = self.q("03_category.sql")
        want = collections.Counter()
        for p in self.paid:
            if RECENT[0] <= p[2] <= RECENT[1]:
                for pid, q, up in p[5]:
                    want[self.cat[pid]] += q * up
        self.assertEqual({r[0]: r[1] for r in rows}, dict(want))
        self.assertAlmostEqual(sum(r[3] for r in rows), 100.0, delta=0.3)

    def test_04_コホート(self):
        _, rows = self.q("04_cohort.sql")
        months = collections.defaultdict(set)
        for p in self.paid:
            months[p[1]].add(p[2])
        first = {c: min(ms) for c, ms in months.items()}

        def idx(m):
            return int(m[:4]) * 12 + int(m[5:7])

        for r in rows:
            members = [c for c, f in first.items() if f == r[0]]
            self.assertEqual(r[1], len(members))
            for col, k in ((2, 1), (3, 2), (4, 3), (5, 6)):
                hit = sum(1 for c in members if any(idx(m) - idx(r[0]) == k for m in months[c]))
                self.assertAlmostEqual(r[col], round1(100 * hit / len(members)), places=6, msg=f"{r[0]} {k}か月め")
        self.assertEqual(rows[-1][0], "2026-05")

    def test_05_曜日と時間帯の合計は注文数(self):
        import datetime as dt
        _, rows = self.q("05_weekday_hour.sql")
        want = collections.Counter()
        for p in self.paid:
            if RECENT[0] <= p[2] <= RECENT[1]:
                d = dt.date.fromisoformat(p[3][:10])
                want[((d.weekday() + 1) % 7, int(p[3][11:13]) // 3 * 3)] += 1
        self.assertEqual({(r[0], r[1]): r[2] for r in rows}, dict(want))

    def test_06_ABC(self):
        _, rows = self.q("06_abc.sql")
        sales = collections.Counter()
        for p in self.paid:
            if RECENT[0] <= p[2] <= RECENT[1]:
                for pid, q, up in p[5]:
                    sales[pid] += q * up
        order = sorted(sales, key=lambda k: (-sales[k], k))
        total = sum(sales.values())
        run = 0
        for pid, r in zip(order, rows):
            before = run
            run += sales[pid]
            self.assertEqual(r[0], self.name[pid])
            self.assertEqual(r[4], "A" if before / total < 0.7 else "B" if before / total < 0.9 else "C")
        self.assertEqual(rows[-1][3], 100.0)

    def test_07_データの確かめは0(self):
        _, rows = self.q("07_checks.sql")
        for label, n in rows:
            if "参考" not in label:
                self.assertEqual(n, 0, label)

    def test_SQL_は読むだけ(self):
        for f in sorted((ROOT / "sql").glob("0*.sql")):
            text = f.read_text(encoding="utf-8").upper()
            for word in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "ATTACH", "PRAGMA"):
                self.assertNotRegex(text, rf"\b{word}\b", f"{f.name} に {word}")

    def test_レポートに全部の節と_見本の表示がある(self):
        out = Path(self.tmp.name) / "index.html"
        page = build_report.build(self.db, out)
        for h in ("直近12か月のまとめ", "月ごとの売上", "種類ごとの売上", "また買った人の割合", "曜日と時間帯", "ABC 分析", "データの確かめ"):
            self.assertIn(h, page)
        self.assertIn("見本（架空のデータ）", page)
        self.assertEqual(page.count("この集計の SQL を見る"), 7)
        self.assertNotIn("<script>", page.split('<script src="report.js">')[0], "外の JS を足していない")


if __name__ == "__main__":
    unittest.main()
