"""SQL の答えを、Python で別に数え直して確かめる（同じまちがいを両方でしないよう、SQL を使わずに数える）"""
from __future__ import annotations

import collections
import re
import shutil
import sqlite3
import subprocess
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
            con = sqlite3.connect(Path(d) / "x.db")
            dump = list(con.iterdump())
            con.close()
        self.assertEqual(again, self.counts)
        self.assertEqual(dump, list(self.con.iterdump()), "件数だけでなく、中身も1行ずつ同じ")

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

    def test_レポートの数字が_数え直した答えと同じ(self):
        page = build_report.build(self.db, Path(self.tmp.name) / "numbers.html")
        sel = [p for p in self.paid if RECENT[0] <= p[2] <= RECENT[1]]
        sales = sum(p[4] for p in sel)
        tiles = dict(re.findall(r'class="tl">([^<]+)</span><span class="tv">([^<]+)<', page))
        self.assertEqual(tiles, {"売上": f"¥{sales:,}", "注文数": f"{len(sel):,}",
                                 "お客の数": f"{len({p[1] for p in sel}):,}", "平均の注文額": f"¥{round(sales / len(sel)):,}"})
        monthly = collections.Counter()
        for p in self.paid:
            monthly[p[2]] += p[4]
        self.assertEqual(points(page), {m: f"¥{v:,}" for m, v in monthly.items()})
        self.assertEqual(sum(heat(page, "sec5")), len(sel))

    def test_公開するレポートは_今のコードで作った物と同じ(self):
        page = build_report.build(self.db, Path(self.tmp.name) / "same.html")
        self.assertEqual((ROOT / "docs" / "index.html").read_text(encoding="utf-8"), page)


def points(page):
    """月ごとのグラフの点：{月: 金額}"""
    return dict(re.findall(r'data-tip="(?:直近12か月|その前の12か月)・(\d{4}-\d{2})：([^"]+)"', page))


def heat(page, sec):
    part = page.split(f'id="{sec}"')[1].split("</table>")[0]
    return [int(v.replace(",", "")) for v in re.findall(r'heat"[^>]*>([\d,]+)<', part)]


DEL = ("DELETE FROM order_items WHERE order_id IN (SELECT id FROM orders WHERE {0});"
       "DELETE FROM orders WHERE {0};")


class UnusualDataTest(unittest.TestCase):
    """本物の店で起きそうな、見本とちがう形のデータ"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "sales.db"
        generate_data.build(self.db)

    def change(self, sql):
        con = sqlite3.connect(self.db)
        con.executescript(sql)
        con.commit()
        con.close()

    def rows(self, name):
        con = sqlite3.connect(self.db)
        try:
            return build_report.run(con, name)[1]
        finally:
            con.close()

    def page(self):
        return build_report.build(self.db, self.dir / "out.html")

    def use_sql(self, changes):
        """期間を書きかえた sql/ の写しを使う"""
        new = self.dir / "sql"
        shutil.copytree(ROOT / "sql", new)
        for name, pairs in changes.items():
            text = (new / name).read_text(encoding="utf-8")
            text = re.sub(r"'(\d{4}-\d{2})'", lambda m: f"'{pairs.get(m[1], m[1])}'", text)
            (new / name).write_text(text, encoding="utf-8")
        old = build_report.SQL
        build_report.SQL = new
        self.addCleanup(setattr, build_report, "SQL", old)

    NEXT = {"2025-12": "2026-01", "2026-11": "2026-12", "2024-12": "2025-01", "2025-11": "2025-12"}
    ADD = ("INSERT INTO orders VALUES (900001, 1, '2026-12-10 10:00', 'paid', 0, 0);"
           "INSERT INTO order_items VALUES (900001, 14, 1000, 5400);")

    def test_期間を1か月進めると_グラフと文も進む(self):
        self.change(self.ADD)
        names = ("01_kpi.sql", "03_category.sql", "05_weekday_hour.sql", "06_abc.sql")
        self.use_sql({**{n: self.NEXT for n in names}, "04_cohort.sql": {"2026-05": "2026-06"}})
        page = self.page()
        self.assertIn("直近12か月（2026-01〜2026-12）", page)
        self.assertIn("その前の12か月（2025-01〜2025-12）", page)
        self.assertIn("いちばん多い月は 2026-12（¥5,400,000）", page)
        self.assertIn("2024年12月〜2026年12月の注文", page)
        self.assertEqual(points(page)["2026-12"], "¥5,400,000")
        self.assertNotIn("前からのお客", page)

    def test_期間の書きかえ忘れがあれば_作らずに名前を出す(self):
        self.change(self.ADD)
        self.use_sql({n: self.NEXT for n in ("01_kpi.sql", "03_category.sql", "05_weekday_hour.sql")})
        with self.assertRaises(build_report.ReportError) as e:
            self.page()
        self.assertIn("06_abc.sql", str(e.exception))
        self.assertIn("04_cohort.sql", str(e.exception))
        self.assertNotIn("03_category.sql", str(e.exception))

    def test_注文の無い月があっても_前の年の同じ月とくらべる(self):
        for gap in ("2026-02", "2025-06"):
            with self.subTest(gap):
                generate_data.build(self.db)
                self.change(DEL.format(f"ordered_at LIKE '{gap}%'"))
                rows = self.rows("02_monthly.sql")
                sales = {r[0]: r[1] for r in rows}
                self.assertEqual(len(rows), 24)
                self.assertEqual(sales[gap], 0)
                for r in rows[12:]:
                    prev = sales[f"{int(r[0][:4]) - 1}{r[0][4:]}"]
                    self.assertEqual(r[3], prev, r[0])
                    if prev:
                        self.assertAlmostEqual(r[4], round1(100 * (r[1] - prev) / prev), places=6)
                    else:
                        self.assertIsNone(r[4])
                self.assertEqual(points(self.page())[gap], "¥0")

    def test_2年分そろわない店でも作れる(self):
        for start, n in (("2025-06", 18), ("2025-12", 12), ("2026-08", 4)):
            with self.subTest(start):
                generate_data.build(self.db)
                self.change(DEL.format(f"ordered_at < '{start}'"))
                page = self.page()
                self.assertEqual(len(points(page)), n)
                self.assertEqual(page.count("その前の12か月がそろっていません"), 4)
                self.assertNotIn("その前の12か月より", page)

    def test_注文が1件も無ければ_理由を出して止まる(self):
        self.change("DELETE FROM order_items; DELETE FROM orders;")
        with self.assertRaisesRegex(build_report.ReportError, "支払い済みの注文がありません"):
            self.page()

    def test_ありえない日時を見つけて_レポートに注意を出す(self):
        for bad in ("2026-10-05 27:00", "2026-10-05 10:60", "2026-02-30 10:00", "2026-04-31 10:00"):
            with self.subTest(bad):
                generate_data.build(self.db)
                self.assertNotIn('class="warn"', self.page())
                self.change(f"UPDATE orders SET ordered_at = '{bad}' WHERE id IN (SELECT id FROM orders WHERE status = 'paid' LIMIT 5);")
                self.assertEqual(self.rows("07_checks.sql")[1][1], 5)
                self.assertRegex(self.page(), 'class="warn"[^>]*>[^<]*日時の形がちがう注文 5件')

    def test_売上が大きくても小さくても_目もりは8つまで(self):
        for sales in (0, 40, 900, 15_000, 1_544_378, 31_064_260, 2_000_000_000):
            with self.subTest(sales):
                svg = build_report.line_chart([f"2026-{m:02d}" for m in range(1, 13)], [sales] * 12, [None] * 12)
                lines = svg.count('class="grid"')
                self.assertTrue(2 <= lines <= 9, lines)
                ticks = re.findall(r'text-anchor="end">([^<]+)<', svg)
                self.assertEqual(len(set(ticks)), lines, "目もりの字が重ならない")

    def test_とても小さい種類の棒も_正しい形(self):
        svg = build_report.bar_chart([("大", 98_172_000, 1, 99.9), ("小", 100, 1, 0.0), ("中", 1_200_000, 1, 1.2)])
        self.assertNotIn("--", "".join(re.findall(r' d="([^"]+)"', svg)))
        self.assertIn("h2.0 v20 h-2.0 z", svg)

    def test_データの場所をまちがえたら_ファイルを作らずに止まる(self):
        wrong = self.dir / "無い.db"
        got = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_report.py"), "--db", str(wrong), "--out", str(self.dir / "x.html")],
                             capture_output=True, text=True, encoding="utf-8", env={"PYTHONIOENCODING": "utf-8"})
        self.assertNotEqual(got.returncode, 0)
        self.assertIn("データのファイルがありません", got.stderr)
        self.assertNotIn("Traceback", got.stderr)
        self.assertFalse(wrong.exists())
        self.assertFalse((self.dir / "x.html").exists())


class LookTest(unittest.TestCase):
    def test_色つきの表の字は_地の色との差が4_5以上(self):
        def light(c):
            v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            v = [a / 12.92 if a <= 0.04045 else ((a + 0.055) / 1.055) ** 2.4 for a in v]
            return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
        for i in range(len(build_report.BLUE_RAMP)):
            bg, fg = build_report.ramp(i, 0, len(build_report.BLUE_RAMP) - 1)
            a, b = sorted((light(bg), light(fg)), reverse=True)
            self.assertGreaterEqual((a + 0.05) / (b + 0.05), 4.5, bg)

    def test_押す所と_グラフの字を小さくしない(self):
        css = (ROOT / "docs" / "report.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"summary \{[^}]*min-height: 44px")
        self.assertRegex(css, r"\.chart \{[^}]*min-width: 760px")


if __name__ == "__main__":
    unittest.main()
