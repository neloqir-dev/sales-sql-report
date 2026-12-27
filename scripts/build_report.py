"""sql/ の集計を data/sales.db に対して流し、表とグラフのレポート（docs/index.html）を作る。

外のライブラリは使わない（Python の標準の sqlite3 と、手で書いた SVG）。
グラフの色は、dataviz の決まりの見本の色（青 #257de0・橙 #f47230、連続の値は青の濃淡）。
"""
from __future__ import annotations

import argparse
import html
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SQL = ROOT / "sql"
BLUE_RAMP = ["#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced", "#2475d4", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"]
WEEKDAYS = ["日", "月", "火", "水", "木", "金", "土"]


class ReportError(Exception):
    """レポートを作れない理由（使う人に、そのまま見せる文）"""


def add_months(month: str, n: int) -> str:
    y, m = divmod(int(month[:4]) * 12 + int(month[5:7]) - 1 + n, 12)
    return f"{y:04d}-{m + 1:02d}"


def month_ja(month: str) -> str:
    return f"{int(month[:4])}年{int(month[5:7])}月"


def open_db(db: Path) -> sqlite3.Connection:
    """読むだけで開く（場所をまちがえた時に、空のファイルを作らない）"""
    if not db.is_file() or db.stat().st_size == 0:
        raise ReportError(f"データのファイルがありません（または空です）：{db}")
    return sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)


def check_periods(first: str, last: str, before: tuple[str, str]) -> None:
    """期間は 01_kpi.sql に合わせる。ほかの SQL の書きかえ忘れがあれば、まちがった数字を出さずに止める"""
    wrong = []
    if add_months(first, 11) != last or before != (add_months(first, -12), add_months(first, -1)):
        wrong.append("01_kpi.sql（12か月と、その前の12か月になっていない）")
    for name in ("03_category.sql", "05_weekday_hour.sql", "06_abc.sql"):
        found = re.findall(r"BETWEEN '(\d{4}-\d{2})' AND '(\d{4}-\d{2})'", (SQL / name).read_text(encoding="utf-8"))
        if found != [(first, last)]:
            wrong.append(f"{name}（{first}〜{last} でない）")
    limit = add_months(last, -6)
    if re.findall(r"<= '(\d{4}-\d{2})'", (SQL / "04_cohort.sql").read_text(encoding="utf-8")) != [limit]:
        wrong.append(f"04_cohort.sql（{limit} まででない）")
    if wrong:
        raise ReportError("SQL の期間がそろっていません：" + "、".join(wrong))


def run(con: sqlite3.Connection, name: str):
    text = (SQL / name).read_text(encoding="utf-8")
    cur = con.execute(text)
    return [d[0] for d in cur.description], cur.fetchall(), text


def yen(n) -> str:
    return "—" if n is None else f"¥{int(n):,}"


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def table(cols, rows, fmt=None, caption=None) -> str:
    fmt = fmt or {}
    head = "".join(f'<th scope="col">{esc(c.replace("_パーセント", "（%）"))}</th>' for c in cols)
    body = ""
    for r in rows:
        cells = []
        for c, v in zip(cols, r):
            text = fmt[c](v) if c in fmt else ("—" if v is None else (f"{v:,}" if isinstance(v, int) else v))
            num = isinstance(v, (int, float))
            cells.append(f'<td class="{"num" if num else ""}">{esc(text)}</td>')
        body += "<tr>" + "".join(cells) + "</tr>"
    cap = f"<caption>{esc(caption)}</caption>" if caption else ""
    return f'<div class="table-wrap"><table>{cap}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def sql_block(text: str) -> str:
    return f"<details><summary>この集計の SQL を見る</summary><pre><code>{esc(text.strip())}</code></pre></details>"


def ramp(v: float, lo: float, hi: float) -> tuple[str, str]:
    """値を青の濃淡に。濃い所は白い文字"""
    t = 0 if hi == lo else (v - lo) / (hi - lo)
    i = min(len(BLUE_RAMP) - 1, max(0, round(t * (len(BLUE_RAMP) - 1))))
    return BLUE_RAMP[i], ("#ffffff" if i >= 7 else "#191919")


def nice_step(vmax: float) -> int:
    """目もりの間かく。線が多くなりすぎないよう、1・2・5 の倍で選ぶ（目もりは8つまで）"""
    unit = 100
    while True:
        for k in (1, 2, 5):
            if vmax // (k * unit) + 1 <= 8:
                return k * unit
        unit *= 10


def line_chart(months, recent, before) -> str:
    """直近12か月（青・実線）と、その前の12か月（橙・点線）。軸は1つ。データの無い月（None）は点を打たない"""
    w, h, l, r, t, b = 760, 300, 64, 116, 16, 36
    vmax = max([v for v in recent + before if v is not None], default=0)
    step = nice_step(vmax)
    top = (vmax // step + 1) * step
    x = lambda i: l + i * (w - l - r) / 11
    y = lambda v: t + (h - t - b) * (1 - v / top)
    grid = ""
    for g in range(0, top + 1, step):
        grid += f'<line x1="{l}" x2="{w - r}" y1="{y(g):.1f}" y2="{y(g):.1f}" class="grid"/>'
        grid += f'<text x="{l - 8}" y="{y(g) + 4:.1f}" class="tick" text-anchor="end">{f"{g // 10000:,}万" if step >= 10000 else f"{g:,}"}</text>'
    labels = "".join(f'<text x="{x(i):.1f}" y="{h - 12}" class="tick" text-anchor="middle">{int(m[5:])}月</text>' for i, m in enumerate(months))

    def series(vals, cls, name, period_months):
        seen = [(i, v) for i, v in enumerate(vals) if v is not None]
        if not seen:
            return ""
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in seen)
        out = f'<polyline points="{pts}" class="{cls}" fill="none"/>'
        for i, v in seen:
            tip = f"{name}・{period_months[i]}：{yen(v)}"
            out += f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4" class="pt {cls}"/>'
            out += f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="12" class="hit" tabindex="0" data-tip="{esc(tip)}" aria-label="{esc(tip)}"/>'
        last = seen[-1][1]
        out += f'<text x="{x(11) + 10:.1f}" y="{y(last) + 4:.1f}" class="direct">{name}</text>'
        return out

    prev_months = [add_months(m, -12) for m in months]
    svg = (f'<svg viewBox="0 0 {w} {h}" role="img" aria-labelledby="c1t" class="chart">'
           f'<title id="c1t">月ごとの売上。直近12か月と、その前の12か月</title>'
           f'<line x1="{l}" x2="{w - r}" y1="{y(0):.1f}" y2="{y(0):.1f}" class="axis"/>{grid}{labels}'
           f'{series(before, "s2", "その前の12か月", prev_months)}{series(recent, "s1", "直近12か月", months)}</svg>')
    legend = (f'<div class="legend"><span><i class="key s1"></i>直近12か月（{months[0]}〜{months[-1]}）</span>'
              f'<span><i class="key s2 dashed"></i>その前の12か月（{prev_months[0]}〜{prev_months[-1]}）</span></div>')
    return legend + f'<div class="chart-scroll" tabindex="0" aria-label="月ごとの売上のグラフ（横に動かせます）">{svg}</div>'


def bar_chart(rows) -> str:
    """種類ごとの明細の代金（1つの系列なので凡例なし）"""
    # 右のあきは、いちばん長い金額の字が入る広さにする（全角 13・半角 8 で見つもる）
    longest = max(sum(13 if ord(ch) > 255 else 8 for ch in f"{yen(v)}（{share}%）") for _, v, _, share in rows)
    w, row_h, l, r = 760, 40, 132, max(150, longest + 12)
    h = row_h * len(rows) + 8
    vmax = max(v for _, v, _, _ in rows)
    out = f'<svg viewBox="0 0 {w} {h}" role="img" aria-labelledby="c2t" class="chart"><title id="c2t">種類ごとの売上（直近12か月）</title>'
    for i, (cat, v, _units, share) in enumerate(rows):
        yy = 4 + i * row_h
        bw = max(2, (w - l - r) * v / vmax)
        tip = f"{cat}：{yen(v)}（{share}%）"
        out += f'<text x="{l - 10}" y="{yy + 23}" class="label" text-anchor="end">{esc(cat)}</text>'
        # 角の丸みが入らない細い棒は、ただの四角にする
        shape = (f"h{bw - 4:.1f} a4,4 0 0 1 4,4 v12 a4,4 0 0 1 -4,4 h-{bw - 4:.1f} z" if bw >= 8 else f"h{bw:.1f} v20 h-{bw:.1f} z")
        out += f'<path d="M{l},{yy + 8} {shape}" class="bar s1fill" tabindex="0" data-tip="{esc(tip)}" aria-label="{esc(tip)}"/>'
        out += f'<text x="{l + bw + 8:.1f}" y="{yy + 23}" class="value">{yen(v)}（{share}%）</text>'
    return f'<div class="chart-scroll" tabindex="0" aria-label="種類ごとの売上のグラフ（横に動かせます）">{out}</svg></div>'


def heat_table(cols, rows, value_cols, fmt, caption) -> str:
    vals = [r[cols.index(c)] for r in rows for c in value_cols if r[cols.index(c)] is not None]
    if not vals:
        return '<p class="sub">データの期間が短いので、まだ出せません。</p>'
    lo, hi = min(vals), max(vals)
    head = "".join(f'<th scope="col">{esc(c)}</th>' for c in cols)
    body = ""
    for r in rows:
        tds = ""
        for c, v in zip(cols, r):
            if c in value_cols and v is not None:
                bg, fg = ramp(v, lo, hi)
                tds += f'<td class="num heat" style="background:{bg};color:{fg}">{esc(fmt(v))}</td>'
            elif c == cols[0]:
                tds += f'<th scope="row">{esc(v)}</th>'
            else:
                tds += f'<td class="num">{esc(f"{v:,}" if isinstance(v, int) else v)}</td>'
        body += f"<tr>{tds}</tr>"
    return f'<div class="table-wrap"><table class="heatmap"><caption>{esc(caption)}</caption><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def build(db: Path, out: Path) -> str:
    con = open_db(db)
    k_cols, k_rows, k_sql = run(con, "01_kpi.sql")
    m_cols, m_rows, m_sql = run(con, "02_monthly.sql")
    c_cols, c_rows, c_sql = run(con, "03_category.sql")
    h_cols, h_rows, h_sql = run(con, "04_cohort.sql")
    w_cols, w_rows, w_sql = run(con, "05_weekday_hour.sql")
    a_cols, a_rows, a_sql = run(con, "06_abc.sql")
    q_cols, q_rows, q_sql = run(con, "07_checks.sql")
    con.close()

    recent, before = k_rows[0], k_rows[1]
    first, last = recent[5], recent[6]
    check_periods(first, last, (before[5], before[6]))
    if not recent[2]:
        raise ReportError(f"直近12か月（{first}〜{last}）に、支払い済みの注文がありません")
    data_first, data_last = m_rows[0][0], m_rows[-1][0]
    for m in (data_first, data_last):
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m or ""):
            raise ReportError("日時の形がちがう注文があります。sql/07_checks.sql で確かめて、直してください")
    comparable = data_first <= before[5]   # その前の12か月が、始まりの月からそろっているか

    def delta(i):
        if not comparable or not before[i]:
            return '<span class="delta">その前の12か月がそろっていません</span>'
        d = 100.0 * (recent[i] - before[i]) / before[i]
        return f'<span class="delta">その前の12か月より {"+" if d >= 0 else ""}{d:.1f}%</span>'

    tiles = (f'<div class="tiles">'
             f'<div class="tile"><span class="tl">売上</span><span class="tv">{yen(recent[1])}</span>{delta(1)}</div>'
             f'<div class="tile"><span class="tl">注文数</span><span class="tv">{recent[2]:,}</span>{delta(2)}</div>'
             f'<div class="tile"><span class="tl">お客の数</span><span class="tv">{recent[3]:,}</span>{delta(3)}</div>'
             f'<div class="tile"><span class="tl">平均の注文額</span><span class="tv">{yen(recent[4])}</span>{delta(4)}</div></div>')

    months = [add_months(first, i) for i in range(12)]
    monthly = {r[0]: r[1] for r in m_rows}

    def month_sales(m):   # データの始まりより前は None（分からない）、始まったあとの注文の無い月は 0
        return None if m < data_first else monthly.get(m, 0)

    recent_m = [(m, month_sales(m)) for m in months if month_sales(m) is not None]
    peak = max(recent_m, key=lambda r: r[1])
    low = min(recent_m, key=lambda r: r[1])
    chart1 = line_chart(months, [month_sales(m) for m in months], [month_sales(add_months(m, -12)) for m in months])

    # 曜日×時間帯：行が曜日、列が時間帯
    bands = sorted({r[1] for r in w_rows})
    grid = {(r[0], r[1]): r[2] for r in w_rows}
    wh_cols = ["曜日"] + [f"{b}〜{b + 3}時" for b in bands]
    wh_rows = [[WEEKDAYS[d] + "曜"] + [grid.get((d, b), 0) for b in bands] for d in range(7)]
    busiest = max(((d, b) for d in range(7) for b in bands), key=lambda k: grid.get(k, 0))

    a_count = {c: sum(1 for r in a_rows if r[4] == c) for c in "ABC"}
    top_cat = c_rows[0]

    notes = [
        f"直近12か月の売上は {yen(recent[1])}。いちばん多い月は {peak[0]}（{yen(peak[1])}）、少ない月は {low[0]}（{yen(low[1])}）。",
        f"種類では「{top_cat[0]}」が {top_cat[3]}% でいちばん大きい。",
        f"注文がいちばん多いのは {WEEKDAYS[busiest[0]]}曜の {busiest[1]}〜{busiest[1] + 3}時。",
        f"商品 {len(a_rows)} 品のうち、売上の 70% までを {a_count['A']} 品（A）が占める。",
    ]
    notes_html = "".join(f"<li>{esc(n)}</li>" for n in notes)

    if not comparable:
        start_note = f"また、データは {month_ja(data_first)}から始まるので、その前の12か月とはくらべていません。"
    elif data_first == before[5]:
        start_note = (f"また、データは {month_ja(data_first)}から始まるので、その前の12か月には「前からのお客」がほとんどいません。"
                      "そのため、伸びが大きく見えています（本物のデータなら、始まりの月をそろえて比べます）。")
    else:
        start_note = ""
    bad = [f"{r[0]} {r[1]:,}件" for r in q_rows if r[1] and "参考" not in r[0]]
    warn_html = (f'<p class="warn" role="note">データの確かめで、0 でない所があります：{esc("、".join(bad))}。'
                 '下の数字は、正しくないかもしれません。</p>\n') if bad else ""

    page = f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>売上の分析レポート（見本・架空のデータ）</title>
<link rel="stylesheet" href="report.css">
</head>
<body>
<div class="banner" role="note">見本（架空のデータ）：店・お客・注文はすべて、プログラムで作った架空のものです。傾向も、作るときに入れた形です。</div>
<main class="viz-root">
<header>
  <h1>売上の分析レポート：茶の葉 こもれび（架空のお茶のネットの店）</h1>
  <p class="sub">{month_ja(data_first)}〜{month_ja(data_last)}の注文（{sum(r[2] for r in m_rows):,}件、支払い済み）を SQLite に入れ、SQL で集計しました。売上は「商品の代金 − クーポン」（送料なし、取り消しは除く）。</p>
{warn_html}</header>

<section id="sec1" aria-labelledby="s1"><h2 id="s1">直近12か月のまとめ</h2>{tiles}
<ul class="notes">{notes_html}</ul>
<p class="caveat">上の文は、集計の結果から自動で書いたものです。データが架空なので、店の判断には使えません（季節の山などは、データを作るときに入れた形です）。{start_note}</p>
{sql_block(k_sql)}</section>

<section id="sec2" aria-labelledby="s2"><h2 id="s2">月ごとの売上</h2>
<p class="sub">直近12か月と、その前の12か月を、同じ月で並べています。点にカーソルを合わせる（またはタブで移る）と金額が出ます。</p>
{chart1}
<details><summary>表で見る（{len(m_rows)}か月）</summary>{table(m_cols, m_rows, {"売上": yen, "前の年の同じ月": yen, "前の年との差_パーセント": lambda v: "—" if v is None else f"{v:+.1f}%"})}</details>
{sql_block(m_sql)}</section>

<section id="sec3" aria-labelledby="s3"><h2 id="s3">種類ごとの売上（直近12か月）</h2>
<p class="sub">明細の代金で数えています（クーポンは注文ごとなので、種類には分けていません）。</p>
{bar_chart(c_rows)}
<details><summary>表で見る</summary>{table(c_cols, c_rows, {"明細の代金": yen})}</details>
{sql_block(c_sql)}</section>

<section id="sec4" aria-labelledby="s4"><h2 id="s4">初めて買った月ごとの、また買った人の割合</h2>
<p class="sub">初めて買った月を 0 か月めとして、その月に注文があった人の割合（%）。色が濃いほど高い。6か月めまで見られる月だけ。</p>
{heat_table(h_cols, h_rows, ["一か月め", "二か月め", "三か月め", "六か月め"], lambda v: f"{v:.1f}%", "初めて買った月ごとの、また買った人の割合（%）")}
{sql_block(h_sql)}</section>

<section id="sec5" aria-labelledby="s5"><h2 id="s5">曜日と時間帯ごとの注文の数（直近12か月）</h2>
<p class="sub">色が濃いほど多い。</p>
{heat_table(wh_cols, wh_rows, wh_cols[1:], lambda v: f"{v:,}", "曜日と時間帯ごとの注文の数")}
{sql_block(w_sql)}</section>

<section id="sec6" aria-labelledby="s6"><h2 id="s6">商品の ABC 分析（直近12か月）</h2>
<p class="sub">売上の多い順に足していき、70% までを A、90% までを B、残りを C にしました。</p>
{table(a_cols, a_rows, {"明細の代金": yen, "足した割合_パーセント": lambda v: f"{v:.1f}%"}, "商品の ABC 分析")}
{sql_block(a_sql)}</section>

<section id="sec7" aria-labelledby="s7"><h2 id="s7">データの確かめ</h2>
<p class="sub">集計の前に流す確かめです。取り消しの数のほかは、0 なら問題なし。</p>
{table(q_cols, q_rows)}
{sql_block(q_sql)}</section>
</main>
<div id="tip" class="tip" role="tooltip" hidden></div>
<script src="report.js"></script>
</body>
</html>
"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return page


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="レポートを作る")
    ap.add_argument("--db", default=str(ROOT / "data" / "sales.db"))
    ap.add_argument("--out", default=str(ROOT / "docs" / "index.html"))
    a = ap.parse_args()
    try:
        build(Path(a.db), Path(a.out))
    except ReportError as e:
        sys.exit(f"レポートを作れませんでした。{e}")
    print(f"{a.out} を書きました")
