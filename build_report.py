"""Build the Pine Meadow Brolay season report PDF.

Usage:  python build_report.py            -> writes Brolay_<season>.pdf next to this file
"""
from __future__ import annotations

import io
from datetime import date, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, NextPageTemplate,
                                PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle)

from brolay_stats import HIT, MISS, PUSH, Season, fmt_american, short_team
from league_stats import League, rate

HERE = Path(__file__).parent
DATA = HERE / "brolay_data.json"
LEAGUE = HERE / "nfl_games.json"
LOGO = HERE / "nfl_logo.png"
NAME = "Pine Meadow Brolay"

# ---------------------------------------------------------------- palette
INK = colors.HexColor("#0b0b0b")
INK2 = colors.HexColor("#52514e")
MUTED = colors.HexColor("#8a8985")
RULE = colors.HexColor("#e3e2dd")
PANEL = colors.HexColor("#f4f4f1")
BLUE = colors.HexColor("#2a78d6")
ORANGE = colors.HexColor("#eb6834")
GOOD = colors.HexColor("#008300")
GOOD_BG = colors.HexColor("#e4f3e4")
BAD = colors.HexColor("#c93a39")
BAD_BG = colors.HexColor("#fbe7e7")
PEND_BG = colors.HexColor("#ededea")
HEAT_PUSH = colors.HexColor("#6b6a66")  # push tile in the season heatmap

PAGE_W = letter[0] - 1.5 * inch  # usable width at 0.75in margins
LAND = landscape(letter)
PAGE_W_L = LAND[0] - 1.5 * inch  # usable width on landscape pages

# ---------------------------------------------------------------- styles
def style(name, **kw):
    base = dict(fontName="Helvetica", fontSize=10, leading=13, textColor=INK)
    base.update(kw)
    return ParagraphStyle(name, **base)

S = dict(
    title=style("title", fontName="Helvetica-Bold", fontSize=30, leading=34),
    subtitle=style("subtitle", fontSize=16, leading=20, textColor=INK2),
    tag=style("tag", fontSize=10.5, leading=14, textColor=INK2),
    h1=style("h1", fontName="Helvetica-Bold", fontSize=22, leading=26),
    h2=style("h2", fontName="Helvetica-Bold", fontSize=13, leading=16, spaceBefore=6),
    body=style("body"),
    small=style("small", fontSize=8.5, leading=11, textColor=INK2),
    muted=style("muted", fontSize=9, leading=12, textColor=MUTED),
    kpi_label=style("kpi_label", fontSize=8, leading=10, textColor=INK2),
    kpi_value=style("kpi_value", fontName="Helvetica-Bold", fontSize=22, leading=26),
    kpi_sub=style("kpi_sub", fontSize=8.5, leading=11, textColor=MUTED),
    cell=style("cell", fontSize=9.5, leading=12),
    cell_b=style("cell_b", fontName="Helvetica-Bold", fontSize=9.5, leading=12),
    cell_c=style("cell_c", fontSize=9.5, leading=12, alignment=TA_CENTER),
    verdict=style("verdict", fontSize=11, leading=15),
)

def P(text, st="body"):
    return Paragraph(text, S[st])


def money(x: float | None, signed=False) -> str:
    if x is None:
        return "-"
    s = f"${abs(x):,.2f}"
    if signed and x > 0:
        return "+" + s
    if x < 0:
        return "-" + s
    return s


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def base_table(data, col_widths, header=True):
    t = Table(data, colWidths=col_widths, repeatRows=1 if header else 0, hAlign="LEFT")
    cmds = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, -2), 0.5, RULE),
    ]
    if header:
        cmds += [
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8),
            ("TEXTCOLOR", (0, 0), (-1, 0), INK2),
            ("LINEBELOW", (0, 0), (-1, 0), 1, INK),
        ]
    t.setStyle(TableStyle(cmds))
    return t


# ---------------------------------------------------------------- charts
def _fig_to_image(fig, width=PAGE_W, height=None):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    img = Image(buf)
    ratio = img.imageHeight / img.imageWidth
    img.drawWidth = width
    img.drawHeight = height or width * ratio
    return img


def _style_axes(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#c9c8c2")
    ax.tick_params(colors="#52514e", labelsize=9, length=0)
    ax.grid(axis="y", color="#e3e2dd", linewidth=0.8)
    ax.set_axisbelow(True)


def chart_cumulative_net(points):
    weeks = [w for w, _ in points]
    vals = [v for _, v in points]
    fig, ax = plt.subplots(figsize=(7, 2.6))
    ax.axhline(0, color="#9a9a94", linewidth=1)
    ax.plot(weeks, vals, color="#2a78d6", linewidth=2, marker="o", markersize=6,
            markerfacecolor="#2a78d6", markeredgecolor="white", markeredgewidth=1.5)
    ax.annotate(money(vals[-1], signed=True), (weeks[-1], vals[-1]),
                textcoords="offset points", xytext=(8, 0), va="center",
                fontsize=9, color="#0b0b0b", fontweight="bold")
    ax.set_xticks(weeks)
    ax.set_xlabel("Week", fontsize=9, color="#52514e")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax.set_xlim(min(weeks) - 0.5, max(weeks) + 1.2)
    _style_axes(ax)
    return _fig_to_image(fig)


def chart_implied_vs_actual(rows):
    names = [r["person"] for r in rows]
    implied = [100 * (r["avg_implied"] or 0) for r in rows]
    actual = [100 * (r["rate"] or 0) for r in rows]
    x = range(len(names))
    w = 0.28
    fig, ax = plt.subplots(figsize=(7, 2.8))
    b1 = ax.bar([i - w / 2 - 0.02 for i in x], implied, w, color="#eb6834", label="Book's implied hit %")
    b2 = ax.bar([i + w / 2 + 0.02 for i in x], actual, w, color="#2a78d6", label="Actual hit %")
    for bars in (b1, b2):
        for b in bars:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 1.5,
                    f"{b.get_height():.0f}%", ha="center", va="bottom", fontsize=8.5, color="#0b0b0b")
    ax.set_xticks(list(x))
    ax.set_xticklabels(names, fontsize=10)
    ax.set_ylim(0, 110)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.legend(frameon=False, fontsize=9, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.15))
    _style_axes(ax)
    return _fig_to_image(fig)


# categorical slots 1-4 (validated adjacent order), assigned to members in fixed order
PERSON_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]


def chart_team_frequency(season: Season):
    """Legs per team, stacked by who backed it, record at the bar end. Most-backed on top."""
    table = season.team_table()
    teams = [short_team(r["team"]) for r in table][::-1]
    rows = table[::-1]
    fig, ax = plt.subplots(figsize=(7, 0.19 * len(rows) + 0.9))
    left = [0] * len(rows)
    for i, p in enumerate(season.members):
        vals = [r["by_person"].get(p, 0) for r in rows]
        ax.barh(range(len(rows)), vals, left=left, height=0.68, color=PERSON_COLORS[i % 4],
                edgecolor="white", linewidth=1.2, label=p)
        left = [a + b for a, b in zip(left, vals)]
    for y, r in enumerate(rows):
        rec = f"{r['hits']}-{r['misses']}" + (f"-{r['pushes']}" if r["pushes"] else "")
        ax.text(r["legs"] + 0.08, y, f"{r['legs']}   {rec}", va="center", fontsize=8, color="#0b0b0b")
    d = season.dispersion()
    even = d["legs"] / d["league"]
    ax.axvline(even, color="#8a8985", linewidth=1, linestyle=(0, (3, 3)))
    ax.text(even + 0.06, 0, f"even spread: {even:.1f} per team", fontsize=7.5,
            color="#52514e", va="center")
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels(teams, fontsize=8.5)
    ax.set_ylim(-0.6, len(rows) + 0.2)
    ax.set_xlim(0, max(r["legs"] for r in rows) + 1.3)
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.set_xlabel("Legs backed (label: legs, then record)", fontsize=8.5, color="#52514e")
    ax.legend(frameon=False, fontsize=8.5, loc="lower center", ncol=len(season.members),
              bbox_to_anchor=(0.5, 1.0), handlelength=1.2)
    _style_axes(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color="#e3e2dd", linewidth=0.8)
    return _fig_to_image(fig)


# ---------------------------------------------------------------- sections
def kpi_tiles(cells, width=PAGE_W):
    """A row of grey tiles: (label, value, sub, value color)."""
    n = len(cells)
    row = []
    for label, val, sub, col in cells:
        size = 22  # shrink long values (team names) until they fit on one line in the tile
        while size > 12 and stringWidth(val, "Helvetica-Bold", size) > width / n - 26:
            size -= 1
        vs = ParagraphStyle("kv", parent=S["kpi_value"], textColor=col, fontSize=size, leading=26)
        row.append([[Paragraph(label, S["kpi_label"])], [Paragraph(val, vs)], [Paragraph(sub, S["kpi_sub"])]])
    t = Table([[Table(c, colWidths=[width / n - 12]) for c in row]], colWidths=[width / n] * n)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PANEL),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LINEAFTER", (0, 0), (-2, -1), 0.75, colors.white),
    ]))
    return t


def record_str(hits, misses):
    return f"{hits}-{misses}"


def team_kpis(season: Season):
    d = season.dispersion()
    mb = d["most_backed"]
    return kpi_tiles([
        ("TEAMS BACKED", f"{d['teams_backed']} of {d['league']}", f"across {d['legs']} legs", INK),
        ("MOST BACKED", short_team(mb["team"]), f"{mb['legs']} legs, {record_str(mb['hits'], mb['misses'])}", INK),
        (f"TOP {d['top_n']} SHARE", pct(d["top_share"]), f"of all legs ({pct(d['even_top_share'])} if even)", INK),
        ("NEVER BACKED", str(len(d["never_backed"])), "teams nobody has picked", INK),
    ])


def habits_table(season: Season):
    data = [["Name", "Teams used", "Repeats", "Go-to team", "Favorites", "Home"]]
    for p in season.members:
        h = season.habits(p)
        g = h["go_to"]
        if not g:
            go = "None, all different"
        elif len(g) == 1:
            go = f"{short_team(g[0]['team'])} \u00d7{g[0]['legs']} ({record_str(g[0]['hits'], g[0]['misses'])})"
        else:
            go = ", ".join(short_team(x["team"]) for x in g) + f" (\u00d7{g[0]['legs']} each)"
        data.append([Paragraph(p, S["cell_b"]), f"{h['teams']} of {h['legs']}", h["repeats"],
                     Paragraph(go, S["cell"]), pct(h["fav_share"]), pct(h["home_share"])])
    t = base_table(data, [0.9 * inch, 0.9 * inch, 0.7 * inch, 2.6 * inch, 0.8 * inch, 0.8 * inch])
    t.setStyle(TableStyle([("ALIGN", (1, 0), (2, -1), "CENTER"), ("ALIGN", (4, 0), (5, -1), "CENTER")]))
    return t


def division_table(season: Season):
    even = 1 / 8
    data = [["Division", "Legs", "Share", "vs. even", "Record"]]
    for r in season.division_table():
        diff = None if r["share"] is None else r["share"] - even
        data.append([Paragraph(r["division"], S["cell_b"]), r["legs"], pct(r["share"]),
                     "-" if diff is None else f"{100 * diff:+.0f} pts", record_str(r["hits"], r["misses"])])
    t = base_table(data, [1.4 * inch, 0.8 * inch, 0.8 * inch, 0.9 * inch, 0.9 * inch])
    t.setStyle(TableStyle([("ALIGN", (1, 0), (-1, -1), "CENTER")]))
    return t


BREAKEVEN_110 = 110 / 210  # hit rate needed to break even on -110 legs
MIN_CHART_LEGS = 3  # settled legs a split needs before it gets a bar


def _split_rec(h, m, p=0):
    return f"{h}-{m}" + (f"-{p}" if p else "")


def chart_splits(splits):
    """Hit rate per bucket, grouped (Points / Venue / Kickoff), with the -110 break-even line."""
    labels, rates, recs, ys, group_ys = [], [], [], [], []
    y, prev = 0.0, None
    for r in splits:
        if r["hits"] + r["misses"] < MIN_CHART_LEGS:  # tiny samples stay in the table only
            continue
        if prev is not None and r["group"] != prev:
            y += 0.6  # gap between groups
        if r["group"] != prev:
            group_ys.append((y, r["group"]))
        prev = r["group"]
        labels.append(r["label"]); rates.append(100 * r["rate"]); ys.append(y)
        recs.append(_split_rec(r["hits"], r["misses"], r["pushes"]))
        y += 1
    fig, ax = plt.subplots(figsize=(7, 0.25 * y + 0.5))
    ax.barh(ys, rates, height=0.62, color=PERSON_COLORS[0], edgecolor="white", linewidth=1.2)
    for yy, rate, rec in zip(ys, rates, recs):
        ax.text(rate + 1, yy, f"{rate:.0f}%  ({rec})", va="center", fontsize=8.5, color="#0b0b0b",
                bbox=dict(facecolor="white", edgecolor="none", pad=1.0), zorder=3)
    be = 100 * BREAKEVEN_110
    ax.axvline(be, color="#52514e", linewidth=1, linestyle=(0, (3, 3)))
    ax.text(be + 0.8, ys[-1] + 0.75, f"break-even {be:.1f}%", fontsize=7.5, color="#52514e", va="center")
    ax.set_yticks(ys)
    ax.set_yticklabels(labels, fontsize=9)
    for gy, g in group_ys:
        ax.text(-0.01, gy - 0.62, g.upper(), transform=ax.get_yaxis_transform(), ha="right",
                fontsize=7, color="#8a8985", fontweight="bold")
    ax.invert_yaxis()
    ax.set_ylim(ys[-1] + 1.1, -1.0)
    ax.set_xlim(0, 112)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    _style_axes(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color="#e3e2dd", linewidth=0.8)
    return _fig_to_image(fig)


def splits_table(season: Season, splits):
    """Rows = situation, columns = each member's record, then the group's record and hit rate."""
    data = [["Situation"] + season.members + ["All", "Hit %"]]
    cmds = [("ALIGN", (1, 0), (-1, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
    prev = None
    for r in splits:
        if r["group"] != prev:
            data.append([r["group"].upper()] + [""] * (len(season.members) + 2))
            g = len(data) - 1
            cmds += [("SPAN", (0, g), (-1, g)), ("FONTNAME", (0, g), (-1, g), "Helvetica-Bold"),
                     ("FONTSIZE", (0, g), (-1, g), 7.5), ("TEXTCOLOR", (0, g), (-1, g), MUTED),
                     ("ALIGN", (0, g), (-1, g), "LEFT"), ("TOPPADDING", (0, g), (-1, g), 6)]
            prev = r["group"]
        cells = [_split_rec(*r["by_person"][p]) if sum(r["by_person"][p]) else "-" for p in season.members]
        data.append([Paragraph(r["label"], S["cell_b"])] + cells
                    + [_split_rec(r["hits"], r["misses"], r["pushes"]), pct(r["rate"])])
        cmds.append(("FONTNAME", (-2, len(data) - 1), (-1, len(data) - 1), "Helvetica-Bold"))
    n = len(season.members)
    t = base_table(data, [1.5 * inch] + [0.85 * inch] * n + [0.8 * inch, 0.7 * inch])
    t.setStyle(TableStyle(cmds))
    return t


def status_label(status: str) -> tuple[str, colors.Color, colors.Color]:
    return {
        "won": ("CASHED", GOOD, GOOD_BG),
        "lost": ("LOST", BAD, BAD_BG),
        "pending": ("IN PROGRESS", INK2, PEND_BG),
        "void": ("VOID", INK2, PEND_BG),
    }[status]


def kpi_row(season: Season):
    r = season.record()
    rec = f"{r['wins']}-{r['losses']}"
    open_note = f"{r['pending']} open" if r["pending"] else "no open bets"
    net_color = GOOD if r["net"] > 0 else BAD if r["net"] < 0 else INK
    return kpi_tiles([
        ("PARLAY RECORD", rec, open_note, INK),
        ("WAGERED", money(r["wagered"]), f"{money(r['at_risk'])} at risk", INK),
        ("PAID OUT", money(r["paid_out"]), f"{len(season.settled_weeks)} settled", INK),
        ("NET", money(r["net"], signed=True), "settled weeks", net_color),
    ])


def leaderboard_table(season: Season):
    head = ["#", "Name", "Hits", "Miss", "Push", "Open", "Hit %", "Avg odds", "Streak", "Best run"]
    data = [head]
    for i, r in enumerate(season.leaderboard(), 1):
        data.append([str(i), Paragraph(r["person"], S["cell_b"]), r["hits"], r["misses"], r["pushes"],
                     r["pending"], pct(r["rate"]),
                     fmt_american(r["avg_odds"]) if r["avg_odds"] is not None else "-",
                     r["current_streak"], f"{r['longest_hit_streak']}W" if r["longest_hit_streak"] else "-"])
    widths = [0.3, 1.2, 0.55, 0.55, 0.55, 0.55, 0.65, 0.8, 0.65, 0.75]
    t = base_table(data, [w * inch for w in widths])
    t.setStyle(TableStyle([("ALIGN", (2, 0), (-1, -1), "CENTER"), ("FONTSIZE", (0, 1), (-1, -1), 9.5)]))
    return t


def risk_table(season: Season):
    rows = sorted((season.person_stats(p) for p in season.members),
                  key=lambda r: r["avg_implied"] if r["avg_implied"] is not None else 1)
    data = [["Name", "Avg implied", "Actual", "Edge", "Risk rank"]]
    for i, r in enumerate(rows, 1):
        edge = None if r["rate"] is None or r["avg_implied"] is None else r["rate"] - r["avg_implied"]
        edge_s = "-" if edge is None else f"{100 * edge:+.0f} pts"
        data.append([Paragraph(r["person"], S["cell_b"]), pct(r["avg_implied"]), pct(r["rate"]), edge_s,
                     f"{i} of {len(rows)}" + ("  (biggest swings)" if i == 1 else "")])
    t = base_table(data, [1.2 * inch, 1.1 * inch, 0.9 * inch, 0.9 * inch, 2.2 * inch])
    t.setStyle(TableStyle([("ALIGN", (1, 0), (3, -1), "CENTER")]))
    return t


def awards_tally(season: Season):
    data = [["Name", "MVP", "Blown Layup", "Sole anchor"]]
    for p in season.members:
        r = season.person_stats(p)
        data.append([Paragraph(p, S["cell_b"]), r["mvps"], r["blown_layups"], r["sole_anchors"]])
    t = base_table(data, [1.2 * inch, 0.9 * inch, 0.9 * inch, 1.1 * inch])
    t.setStyle(TableStyle([("ALIGN", (1, 0), (-1, -1), "CENTER")]))
    return t


REG_SEASON_WEEKS = 18


def picks_grid(season: Season):
    """Rows = every regular-season week, columns = each member's pick, then the parlay W/L."""
    by_week = {w.week: w for w in season.weeks}
    last = max(by_week, default=0)
    first = season.weeks[0] if season.weeks else None
    # heatmap fills: solid status colours, white text (both clear 4.5:1 against white type)
    fill = {HIT: GOOD, MISS: BAD, PUSH: HEAT_PUSH}
    wl = {"won": ("W", GOOD), "lost": ("L", BAD), "pending": ("Open", None), "void": ("Void", HEAT_PUSH)}
    pick_st = ParagraphStyle("pick", parent=S["cell"], fontSize=8.5, leading=10.5, alignment=TA_CENTER)
    pick_on = ParagraphStyle("pick_on", parent=pick_st, fontName="Helvetica-Bold", textColor=colors.white)
    wk_st = ParagraphStyle("wk", parent=S["cell_b"], fontSize=9, leading=10.5)
    n = len(season.members)

    data = [["Week"] + season.members + ["W/L"]]
    cmds = [("ALIGN", (-1, 0), (-1, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ("ALIGN", (1, 0), (-1, -1), "CENTER")]
    for wk in range(1, max(REG_SEASON_WEEKS, last) + 1):
        r = len(data)
        w = by_week.get(wk)
        when = w.date if w else (first.date + timedelta(weeks=wk - first.week) if first else None)
        label = Paragraph(f"{wk} <font size=7.5 color='#8a8985'>{when.strftime('%b %d').replace(' 0', ' ') if when else ''}</font>", wk_st)
        if w:
            cells = []
            for i, p in enumerate(season.members):
                leg = next((l for l in w.legs if l.person == p), None)
                if leg is None:
                    cells.append("")
                    continue
                line = leg.pick[len(leg.team):].strip()
                on = leg.result in fill
                cells.append(Paragraph(f"{short_team(leg.team)} {line}".strip(), pick_on if on else pick_st))
                cmds.append(("BACKGROUND", (1 + i, r), (1 + i, r), fill[leg.result] if on else PANEL))
            txt, col = wl[w.status]
            data.append([label] + cells + [txt])
            cmds += [("FONTNAME", (-1, r), (-1, r), "Helvetica-Bold"),
                     ("BACKGROUND", (-1, r), (-1, r), col or PANEL),
                     ("TEXTCOLOR", (-1, r), (-1, r), colors.white if col else INK2)]
        else:
            note = "No parlay" if wk < last else ""
            data.append([label, note] + [""] * (n - 1) + [""])
            cmds += [("SPAN", (1, r), (n, r)), ("TEXTCOLOR", (1, r), (n, r), MUTED),
                     ("BACKGROUND", (1, r), (-1, r), PANEL), ("ALIGN", (1, r), (n, r), "LEFT"),
                     ("FONTNAME", (1, r), (n, r), "Helvetica-Oblique"), ("FONTSIZE", (1, r), (n, r), 8.5)]

    # white gutters between tiles, so every cell reads as its own square
    cmds.append(("GRID", (1, 1), (-1, len(data) - 1), 2, colors.white))

    # season record row
    r = len(data)
    recs = []
    for p in season.members:
        s = season.person_stats(p)
        recs.append(f"{s['hits']}-{s['misses']}" + (f"-{s['pushes']}" if s["pushes"] else ""))
    rec = season.record()
    data.append([Paragraph("Record", S["cell_b"])] + recs + [f"{rec['wins']}-{rec['losses']}"])
    cmds += [("LINEABOVE", (0, r), (-1, r), 1, INK), ("FONTNAME", (1, r), (-1, r), "Helvetica-Bold"),
             ("ALIGN", (1, r), (-1, r), "CENTER"), ("TOPPADDING", (0, r), (-1, r), 6)]

    week_w, wl_w = 0.85 * inch, 0.6 * inch
    t = base_table(data, [week_w] + [(PAGE_W - week_w - wl_w) / n] * n + [wl_w])
    t.setStyle(TableStyle(cmds))
    return t


def week_page(w, season: Season):
    label, fg, bg = status_label(w.status)
    header = Table([[Paragraph(f"Week {w.week}", S["h1"]),
                     Paragraph(f'<font color="{fg.hexval()}"><b>{label}</b></font>',
                               ParagraphStyle("pill", parent=S["cell_c"], fontSize=9))]],
                   colWidths=[PAGE_W - 1.3 * inch, 1.3 * inch])
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (1, 0), (1, 0), bg),
        ("TOPPADDING", (1, 0), (1, 0), 6), ("BOTTOMPADDING", (1, 0), (1, 0), 6),
    ]))
    story = [header, P(w.date.strftime("%A, %B %d, %Y").replace(" 0", " "), "tag"), Spacer(1, 10)]

    data = [["Who", "Pick", "Game", "Type", "Odds", "Implied", "Result"]]
    cmds = [("ALIGN", (4, 0), (-1, -1), "CENTER")]
    for i, l in enumerate(w.legs, 1):
        res = {HIT: "HIT", MISS: "MISS", PUSH: "PUSH", None: "OPEN"}[l.result]
        game = (f'{l.opponent or "-"}<br/><font size="8.5" color="{INK2.hexval()}">'
                f'{l.score or "Not final"}</font>')
        data.append([Paragraph(l.person, S["cell_b"]), Paragraph(l.pick, S["cell"]),
                     Paragraph(game, S["cell"]), l.type.title(),
                     fmt_american(l.odds), pct(l.implied), res])
        col = {HIT: (GOOD, GOOD_BG), MISS: (BAD, BAD_BG)}.get(l.result, (INK2, PEND_BG))
        cmds += [("TEXTCOLOR", (6, i), (6, i), col[0]), ("BACKGROUND", (6, i), (6, i), col[1]),
                 ("FONTNAME", (6, i), (6, i), "Helvetica-Bold"), ("FONTSIZE", (6, i), (6, i), 8.5)]
    t = base_table(data, [0.65 * inch, 1.95 * inch, 1.8 * inch, 0.6 * inch, 0.55 * inch,
                          0.7 * inch, 0.75 * inch])
    t.setStyle(TableStyle(cmds))
    story += [t, Spacer(1, 14)]

    to_win = w.potential_payout - w.stake
    box = [[Paragraph("Parlay", S["kpi_label"]),
            Paragraph(f"<b>{fmt_american(w.combined_american)}</b>", S["cell"]),
            Paragraph("Stake", S["kpi_label"]), Paragraph(f"<b>{money(w.stake)}</b>", S["cell"]),
            Paragraph("Pays", S["kpi_label"]),
            Paragraph(f"<b>{money(w.potential_payout)}</b>  <font color='#8a8985'>(to win {money(to_win)})</font>", S["cell"])]]
    bt = Table(box, colWidths=[0.6 * inch, 0.9 * inch, 0.6 * inch, 0.9 * inch, 0.6 * inch, 3.4 * inch])
    bt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    story += [bt, Spacer(1, 14)]

    if w.status == "won":
        v = (f"Cashed. {money(w.stake)} became <b>{money(w.payout)}</b>, {money(w.payout / len(season.members))} each. "
             f"MVP: {w.mvp.person} with {w.mvp.pick} at {fmt_american(w.mvp.odds)}.")
    elif w.status == "lost":
        names = [f"{a.person} ({a.pick})" for a in w.anchors]
        who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        hits = [l for l in w.legs if l.result == HIT]
        v = f"Sunk by {who}. {money(w.stake)} gone."
        if len(names) == 1 and len(hits) == len(w.legs) - 1:
            v += f" The other {len(hits)} legs all hit, so this one stings."
        if w.blown_layup:
            v += f" Blown Layup: {w.blown_layup.person}, whose {fmt_american(w.blown_layup.odds)} pick was the safest miss."
    elif w.status == "void":
        v = "Every leg pushed. Stake refunded."
    else:
        open_n = sum(l.result is None for l in w.legs)
        v = f"Games in progress. {open_n} of {len(w.legs)} legs still open. Pays {money(w.potential_payout)} if the rest hit."
    story.append(P(v, "verdict"))
    if w.note:
        story += [Spacer(1, 8), P(w.note, "small")]
    return story


def title_block(season: Season):
    """NFL logo beside the report name; text only if the logo file is missing."""
    text = [Paragraph(NAME.upper(), S["title"]), Paragraph(f"{season.year} Season", S["subtitle"])]
    if not LOGO.exists():
        return KeepTogether(text)
    size = 1.0 * inch
    t = Table([[Image(str(LOGO), width=size, height=size), text]],
              colWidths=[size + 0.15 * inch, PAGE_W - size - 0.15 * inch])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


# ---------------------------------------------------------------- league (landscape)
# diverging cover-rate tints: green good for the side backed, red bad, untinted around 50%
TINT_STRONG_GOOD, TINT_GOOD = colors.HexColor("#b4dfb4"), colors.HexColor("#dff0df")
TINT_BAD, TINT_STRONG_BAD = colors.HexColor("#f8dede"), colors.HexColor("#efb3b3")
MIN_TINT_GAMES = 3


def cover_tint(rec):
    r = rate(rec)
    if r is None or rec[0] + rec[1] < MIN_TINT_GAMES:
        return None
    if r >= 0.65:
        return TINT_STRONG_GOOD
    if r >= 0.55:
        return TINT_GOOD
    if r > 0.45:
        return None
    return TINT_BAD if r > 0.35 else TINT_STRONG_BAD


def rec_s(rec) -> str:
    return "-" if not any(rec) else _split_rec(*rec)


def team_board_table(league: League, season: Season):
    head = ["#", "Team", "Straight up", "ATS", "Cover %", "Home", "Away", "As fav", "As dog",
            "vs line", "O/U", "We backed", "Faded"]
    data, cmds = [head], [("ALIGN", (2, 0), (-1, -1), "CENTER"), ("FONTSIZE", (0, 1), (-1, -1), 8),
                          ("FONTNAME", (1, 1), (1, -1), "Helvetica-Bold"),
                          ("LEADING", (0, 1), (-1, -1), 8.8),  # 32 teams must fit one landscape page
                          ("TOPPADDING", (0, 1), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 1), (-1, -1), 1.6)]
    for i, r in enumerate(league.with_picks(season), 1):
        backed = f"{r['backed']}  ({rec_s(r['backed_rec'])})" if r["backed"] else "-"
        data.append([str(i), short_team(r["team"]), rec_s(r["su"]), rec_s(r["ats"]),
                     pct(r["cover_rate"]), rec_s(r["home"]), rec_s(r["away"]), rec_s(r["fav"]), rec_s(r["dog"]),
                     "-" if r["vs_line"] is None else f"{round(r['vs_line'], 1) + 0.0:+.1f}", rec_s(r["ou"]), backed,
                     str(r["faded"]) if r["faded"] else "-"])
        row = len(data) - 1
        for col, rec in ((3, r["ats"]), (4, r["ats"]), (5, r["home"]), (6, r["away"]), (7, r["fav"]), (8, r["dog"])):
            t = cover_tint(rec)
            if t is not None:
                cmds.append(("BACKGROUND", (col, row), (col, row), t))
        cmds.append(("FONTNAME", (4, row), (4, row), "Helvetica-Bold"))
    widths = [0.3, 1.2, 0.8, 0.8, 0.65, 0.72, 0.72, 0.72, 0.72, 0.65, 0.65, 0.95, 0.5]
    scale = (PAGE_W_L - 12) / (sum(widths) * inch)
    t = base_table(data, [w * inch * scale for w in widths])
    t.setStyle(TableStyle(cmds))
    return t


def chart_spread_size(buckets, width):
    labels = [f"{b['bucket']} pts" for b in buckets]
    su = [100 * (rate(b["fav_su"]) or 0) for b in buckets]
    ats = [100 * (rate(b["fav_ats"]) or 0) for b in buckets]
    x = range(len(buckets))
    w = 0.36
    fig, ax = plt.subplots(figsize=(5.4, 2.15))
    b1 = ax.bar([i - w / 2 - 0.02 for i in x], su, w, color=PERSON_COLORS[1], label="Favorite won outright")
    b2 = ax.bar([i + w / 2 + 0.02 for i in x], ats, w, color=PERSON_COLORS[0], label="Favorite covered")
    for bars in (b1, b2):
        for b in bars:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 1.5, f"{b.get_height():.0f}%",
                    ha="center", va="bottom", fontsize=8, color="#0b0b0b")
    ax.axhline(50, color="#52514e", linewidth=1, linestyle=(0, (3, 3)))
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylim(0, 105)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.legend(frameon=False, fontsize=8.5, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.17))
    _style_axes(ax)
    return _fig_to_image(fig, width=width)


def spread_size_table(buckets):
    data = [["Spread (pts)", "Games", "Fav won", "Fav covered", "Cover %", "Fav wins by"]]
    for b in buckets:
        data.append([b["bucket"], b["games"], rec_s(b["fav_su"]),
                     rec_s(b["fav_ats"]), pct(rate(b["fav_ats"])),
                     "-" if b["avg_margin"] is None else f"{b['avg_margin']:.1f} (line {b['avg_spread']:.1f})"])
    t = base_table(data, [0.85 * inch, 0.55 * inch, 0.7 * inch, 0.85 * inch, 0.65 * inch, 1.2 * inch])
    t.setStyle(TableStyle([("ALIGN", (1, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 3),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold")]))
    return t


def grouped_table(rows, head, widths, group_key="group"):
    """Rows with a group label get a small caps header row whenever the group changes."""
    data, cmds, prev = [head], [("ALIGN", (1, 0), (-1, -1), "CENTER"),
                                ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)], None
    for group, cells in rows:
        if group != prev:
            data.append([group.upper()] + [""] * (len(head) - 1))
            g = len(data) - 1
            cmds += [("SPAN", (0, g), (-1, g)), ("FONTNAME", (0, g), (-1, g), "Helvetica-Bold"),
                     ("FONTSIZE", (0, g), (-1, g), 7.5), ("TEXTCOLOR", (0, g), (-1, g), MUTED),
                     ("ALIGN", (0, g), (-1, g), "LEFT"), ("TOPPADDING", (0, g), (-1, g), 5)]
            prev = group
        data.append(cells)
    t = base_table(data, widths)
    t.setStyle(TableStyle(cmds))
    return t


def situations_table(league: League):
    rows = [(r["group"], [Paragraph(r["label"], S["cell_b"]), rec_s(r["rec"]), pct(r["rate"])])
            for r in league.situations()]
    return grouped_table(rows, ["Situation", "Record", "Rate"], [2.1 * inch, 1.0 * inch, 0.7 * inch])


def us_vs_league_table(league: League, season: Season):
    data = [["Kind of bet", "Our legs", "Hit %", "League ATS", "Cover %"]]
    for r in league.us_vs_league(season):
        data.append([Paragraph(r["label"], S["cell_b"]), rec_s(r["us"]), pct(r["us_rate"]),
                     rec_s(r["league"]), pct(r["league_rate"])])
    t = base_table(data, [1.75 * inch, 0.75 * inch, 0.6 * inch, 0.95 * inch, 0.7 * inch])
    t.setStyle(TableStyle([("ALIGN", (1, 0), (-1, -1), "CENTER"),
                           ("FONTNAME", (2, 1), (2, -1), "Helvetica-Bold")]))
    return t


def team_callouts(league: League, season: Season):
    rows = league.with_picks(season)
    line = lambda r, extra: (f"<b>{short_team(r['team'])}</b>: {rec_s(r['ats'])} ATS ({pct(r['cover_rate'])}), {extra}")
    blocks = [
        ("Covering teams we've ignored",
         [line(r, f"backed {r['backed']}x") for r in rows
          if (r["cover_rate"] or 0) >= 0.60 and r["backed"] <= 1]),
        ("Teams we keep backing that don't cover",
         [line(r, f"we're {rec_s(r['backed_rec'])} on them") for r in sorted(rows, key=lambda r: r["cover_rate"] or 0)
          if r["backed"] >= 2 and (r["cover_rate"] or 0) < 0.45]),
        ("Teams we keep fading that cover",
         [line(r, f"picked against {r['faded']}x") for r in rows
          if r["faded"] >= 3 and (r["cover_rate"] or 0) >= 0.55]),
    ]
    out = []
    for title, items in blocks:
        out += [Paragraph(title, S["h2"]), Spacer(1, 2)]
        out += [P(i, "cell") for i in items] or [P("None right now.", "muted")]
        out.append(Spacer(1, 10))
    return out


def two_columns(left, right, left_w):
    t = Table([[left, right]], colWidths=[left_w, PAGE_W_L - left_w])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (0, 0), 18), ("RIGHTPADDING", (1, 0), (1, 0), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def league_section(league: League, season: Season) -> list:
    if not league.games:
        return []
    last = max(g.week for g in league.games)
    h = league.headline()
    margins = {label: (n, tot) for label, n, tot in league.key_margins()}
    story = [NextPageTemplate("landscape"), PageBreak(),
             Paragraph("Team board: against the spread", S["h1"]), Spacer(1, 2),
             P(f"All {h['games']} games through Week {last} on DraftKings closing lines (via ESPN), best cover rate "
               "first. <font color='#2f7d32'><b>Green</b></font> covers 55%+ in that spot, "
               "<font color='#c93a39'><b>red</b></font> 45% or less; under 3 games stays plain. "
               "vs line: average points a team beat the spread by.", "small"),
             Spacer(1, 6), team_board_table(league, season)]

    # ---- league trends
    buckets = league.spread_buckets()
    left_w = 5.2 * inch
    left = [Paragraph("By spread size", S["h2"]), Spacer(1, 2),
            chart_spread_size(buckets, left_w - 24), Spacer(1, 4), spread_size_table(buckets),
            P("Dashed line: 50%. Favorites usually win; whether they cover is close to a coin flip.", "small")]
    right = [Paragraph("Situations", S["h2"]), Spacer(1, 4), situations_table(league),
             P("Records against the spread for the side named; Totals are over-under.", "small")]
    story += [PageBreak(), Paragraph("League trends", S["h1"]), Spacer(1, 6),
              kpi_tiles([
                  ("FAVORITES COVER", pct(rate(h["fav_ats"])), rec_s(h["fav_ats"]), INK),
                  ("HOME TEAMS COVER", pct(rate(h["home_ats"])), rec_s(h["home_ats"]), INK),
                  ("OVERS HIT", pct(rate(h["overs"])), rec_s(h["overs"]), INK),
                  ("UPSETS", pct(h["upsets"] / h["fav_games"]), f"dog won outright {h['upsets']} of {h['fav_games']}", INK),
                  ("DECIDED BY 3 OR FEWER", pct(margins["3 or fewer"][0] / margins["3 or fewer"][1]),
                   f"{margins['Exactly 3'][0]} by exactly 3", INK),
              ], width=PAGE_W_L), Spacer(1, 10),
              two_columns(left, right, left_w)]

    # ---- us against the league
    finish = ", ".join(f"{label.lower()} {pct(n / tot)}" for label, (n, tot) in margins.items())
    left = [Paragraph("Our picks vs. the league", S["h2"]), Spacer(1, 4), us_vs_league_table(league, season),
            P("Our legs use the line we took; the league uses closing lines. At -110 we need 52.4% to "
              "break even.", "small"), Spacer(1, 14),
            Paragraph("How games finish", S["h2"]), Spacer(1, 2),
            P(f"Margins this season: {finish}. Half-points around 3 and 7 matter most.", "cell")]
    story += [PageBreak(), Paragraph("You vs. the board", S["h1"]), Spacer(1, 2),
              P("Where our picks line up with what's actually covering, and the teams we're misreading.", "tag"),
              Spacer(1, 12), two_columns(left, team_callouts(league, season), 5.0 * inch)]
    return story


# ---------------------------------------------------------------- document
def on_page(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(0.75 * inch, 0.5 * inch, f"{NAME} {doc.season_year}")
    canvas.drawRightString(canvas._pagesize[0] - 0.75 * inch, 0.5 * inch, f"Page {doc.page}")
    canvas.restoreState()


def build(data_path: Path = DATA, out_path: Path | None = None) -> Path:
    season = Season.load(data_path)
    out_path = out_path or HERE / f"Brolay_{season.year}.pdf"
    doc = BaseDocTemplate(str(out_path), pagesize=letter, title=f"{NAME} {season.year}",
                          author=f"The {NAME} Group")

    def template(tid, size):
        # same geometry as SimpleDocTemplate: 0.75in margins, 0.8in bottom, 6pt frame padding
        frame = Frame(0.75 * inch, 0.8 * inch, size[0] - 1.5 * inch, size[1] - 1.55 * inch, id=tid)
        return PageTemplate(id=tid, frames=[frame], onPage=on_page, pagesize=size)

    doc.addPageTemplates([template("portrait", letter), template("landscape", LAND)])
    doc.season_year = season.year
    names = " · ".join(season.members)
    story = []

    # ---- page 1: season summary
    story += [title_block(season), Spacer(1, 4),
              P(f"{names}. ${season.stake_per_person:.0f} each, one leg each, every Sunday.", "tag"),
              P(f"Through Week {season.weeks[-1].week if season.weeks else 0}. "
                f"Updated {date.today().strftime('%B %d, %Y').replace(' 0', ' ')}.", "muted"),
              Spacer(1, 16), kpi_row(season), Spacer(1, 18),
              Paragraph("Season leaderboard", S["h2"]), Spacer(1, 4), leaderboard_table(season),
              P("Ranked by hit rate on settled legs. Streak is current run of hits (W) or misses (L). "
                "Avg odds is the average price each person takes.", "small"), Spacer(1, 18),
              Paragraph("Bankroll", S["h2"]), Spacer(1, 4)]
    pts = season.cumulative_net()
    if pts:
        story.append(chart_cumulative_net(pts))
        story.append(P("Cumulative net after each settled week.", "small"))
    else:
        story.append(P("Bankroll chart appears once the first parlay settles.", "muted"))

    # ---- page 2: who picks well
    story += [PageBreak(), Paragraph("Who picks well", S["h1"]), Spacer(1, 4),
              P("The book's implied hit rate is what the odds say should happen. Actual is what did. "
                "Beating your implied rate means you're finding value; taking long shots is fine if you cash them.", "tag"),
              Spacer(1, 12)]
    rows = [season.person_stats(p) for p in season.members]
    if any(r["rate"] is not None for r in rows):
        story += [chart_implied_vs_actual(rows), Spacer(1, 8)]
    else:
        story += [P("Implied vs. actual chart appears once legs settle.", "muted"), Spacer(1, 8)]
    story += [Paragraph("Risk appetite", S["h2"]), Spacer(1, 4), risk_table(season),
              P("Lower implied probability means longer odds. Edge is actual minus implied, in percentage points.", "small"),
              Spacer(1, 18)]
    story += [Paragraph("Awards", S["h2"]), Spacer(1, 4),
              P("<b>MVP</b>: longest-odds leg that hit. <b>Blown Layup</b>: safest-odds leg that missed. "
                "<b>Sole anchor</b>: the only miss in a losing week.", "small"), Spacer(1, 6),
              awards_tally(season)]

    # ---- page 3: the whole season on one grid
    story += [PageBreak(), Paragraph("Season picks", S["h1"]), Spacer(1, 4),
              P("Every pick, every week. <font color='#008300'><b>Green</b></font> is a hit, "
                "<font color='#c93a39'><b>red</b></font> a miss, dark grey a push. W/L is the parlay.", "tag"),
              Spacer(1, 10),
              picks_grid(season)]

    # ---- who we bet on
    if season.all_legs:
        d = season.dispersion()
        mb = d["most_backed"]
        story += [PageBreak(), Paragraph("Who we bet on", S["h1"]), Spacer(1, 4),
                  P(f"{d['teams_backed']} of {d['league']} teams backed in {d['legs']} legs, but the top "
                    f"{d['top_n']} take {pct(d['top_share'])} of all picks ({pct(d['even_top_share'])} if spread evenly). "
                    f"The {short_team(mb['team'])} lead with {mb['legs']}.", "tag"),
                  Spacer(1, 12), team_kpis(season), Spacer(1, 12),
                  chart_team_frequency(season),
                  P("Each bar is one team, split by who backed it. The dashed line is where every team would sit "
                    "if picks were spread evenly across the league.", "small"),
                  PageBreak(),
                  Paragraph("Picking habits", S["h2"]), Spacer(1, 4), habits_table(season),
                  P("Teams used: different teams out of legs picked. Repeats: legs on a team that person had "
                    "already backed. Go-to team: most-backed, with record. Favorites and Home are shares of "
                    "that person's legs.", "small"), Spacer(1, 18),
                  Paragraph("By division", S["h2"]), Spacer(1, 4), division_table(season),
                  P("Even is 12.5% per division (4 of 32 teams).", "small"), Spacer(1, 18)]
        if d["never_backed"]:
            story += [Paragraph("Fresh teams", S["h2"]), Spacer(1, 4),
                      P("Nobody has backed these yet: " + ", ".join(d["never_backed"]) + ".")]

    # ---- betting splits: points, venue, kickoff window
    splits = season.splits()
    if any(r["rate"] is not None for r in splits):
        story += [PageBreak(), Paragraph("Betting splits", S["h1"]), Spacer(1, 4),
                  P("How we do by the kind of bet: getting or laying points, home or away, and when the game "
                    f"kicks off. At -110 you need to hit {100 * BREAKEVEN_110:.1f}% just to break even.", "tag"),
                  Spacer(1, 10), chart_splits(splits),
                  P("Group hit rate on settled legs, record in brackets. Dashed line: -110 break-even. "
                    f"Splits with fewer than {MIN_CHART_LEGS} settled legs are in the table only.", "small"),
                  Spacer(1, 14), splits_table(season, splits),
                  P("+ points: the team was the underdog on the spread. - points: the favorite. "
                    "Kickoff times are Eastern; Night covers Sunday and Monday night games. "
                    "Neutral site: an international or neutral-venue game.", "small")]

    # ---- the league: every team against the spread (landscape)
    if LEAGUE.exists():
        story += league_section(League.load(LEAGUE), season)
        story.append(NextPageTemplate("portrait"))

    # ---- one page per week, newest first
    for w in reversed(season.weeks):
        story.append(PageBreak())
        story += week_page(w, season)

    doc.build(story)
    return out_path


if __name__ == "__main__":
    print("wrote", build())
