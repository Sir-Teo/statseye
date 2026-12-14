"""Standalone historical scenario report. No external scripts or requests."""

from html import escape

CSS = """
*{box-sizing:border-box}
body{color:#152934;background:#f3f5f3;font:16px/1.54 system-ui,sans-serif;margin:0}
main{max-width:1100px;margin:auto;padding:24px}
header{background:#102f3a;color:white;padding:32px;border-radius:14px}
small,th{font:600 12px/1.6 system-ui,sans-serif;text-transform:uppercase;letter-spacing:.08em}
header small{color:#91e0cf}
h1{font-size:clamp(25px,4vw,40px);letter-spacing:-.04em;line-height:1.2;margin:.45em 0}
h2{letter-spacing:-.03em;margin:1.6em 0 .3em} h3{font-size:17px;margin:1.4em 0 .5em}
p{max-width:78ch;margin:.4em 0 1em} header p{color:#c9dde0;margin:0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(205px,1fr));gap:14px;margin:16px 0}
article,.scroll{background:white;border:1px solid #dae3e2;border-radius:12px}
article{padding:18px} article b{display:block;font-weight:650;font-size:28px;letter-spacing:-.03em}
article span,footer{font-size:14px;color:#405d6c}
.scroll{overflow-x:auto;margin:12px 0}
table{border-collapse:collapse;width:100%;white-space:nowrap;font-variant-numeric:tabular-nums}
td,th{padding:9px 14px;text-align:right;border-bottom:1px solid #edf0ef}
th{color:#4c626a;background:#f8faf9} th:first-child,td:first-child{text-align:left}
tr:last-child td{border:0} tr:hover{background:#f5f8f8}
.up{color:#057566}.down{color:#a23523}.marked{background:#fff1e9}
input{position:absolute;opacity:0}label{display:inline-block;cursor:pointer;border-radius:8px;padding:8px 20px;font-weight:600}
input:checked+label{background:#123a46;color:white} input:focus-visible+label{outline:3px solid #d88730}
section{display:none}#a:checked~#base,#b:checked~#changed{display:block}
.court{font-size:13px}.court td{padding:5px 0;min-width:12px}
.court td:first-child,.court th:first-child{position:sticky;left:0;background:white;padding:4px 12px;min-width:170px}
.court th{text-align:center}.court td i{display:block;height:14px;background:#edf1f1}
.court td.on i{background:#0c8275}.court.away td.on i{background:#5763a1}
.court td.split{border-left:2px solid #c1cecf}
footer{margin:24px 0 10px} @media(max-width:600px){main{padding:12px}header{padding:18px}}
"""


def table(d, j):
    a, b = (d["runs"][k]["mean_box"][j] for k in ("baseline", "scenario"))
    rows = []
    for who, before, after in zip(d["rosters"][j], a, b, strict=False):
        if max(before[0], after[0]) < 0.05 and who["override"] is None:
            continue
        cells = ""
        for col in (0, 1, 5):
            diff = after[col] - before[col]
            color = "up" if diff > 0.05 else "down" if diff < -0.05 else ""
            cells += f'<td>{before[col]:.1f}</td><td>{after[col]:.1f}</td><td class="{color}">{diff:+.1f}</td>'
        highlight = "marked" if who["override"] is not None else ""
        rows.append(
            (
                -abs(after[1] - before[1]),
                f'<tr class="{highlight}"><td>{escape(who["name"])}</td>{cells}</tr>',
            )
        )
    return (
        '<div class="scroll"><table><thead><tr><th>Player</th>'
        + "".join(f"<th>{k} · base</th><th>Case</th><th>Δ</th>" for k in ("Min", "Pts", "FGA"))
        + "</tr></thead><tbody>"
        + "".join(v for _, v in sorted(rows))
        + "</tbody></table></div>"
    )


def court(d, run, j):
    trace = run["trace"]
    css = "court away" if j else "court"
    headers = "".join(f'<th colspan="12">Q{i + 1}</th>' for i in range(4))
    headers += "".join(f'<th colspan="5">OT{i + 1}</th>' for i in range(trace[-1][0]))
    body = []
    for i, p in enumerate(d["rosters"][j]):
        played = [i in r[5 + 5 * j : 10 + 5 * j] for r in trace]
        if not any(played):
            continue
        cells = ""
        for t, (r, on) in enumerate(zip(trace, played, strict=True)):
            split = "split" if (r[1] % 12 == 0) else ""
            tip = f"Minute {t + 1} · {r[3]}–{r[4]} · {escape(p['name'])} " + ("on" if on else "off")
            cells += f'<td class="{split} {"on" if on else ""}" title="{tip}"><i></i></td>'
        body.append(
            (played.index(True), f"<tr><td>{escape(p['name'])} · {sum(played)}</td>{cells}</tr>")
        )
    return (
        f'<div class="scroll"><table class="{css}"><thead><tr><th>Player · min</th>{headers}</tr></thead><tbody>'
        + "".join(v for _, v in sorted(body))
        + "</tbody></table></div>"
    )


def render(d):
    home, away = map(escape, d["teams"])
    changes = ", ".join(
        f"{escape(p['name'])} {p['play']:.1%} → {p['override']:.1%}"
        for roster in d["rosters"]
        for p in roster
        if p["override"] is not None
    )
    baseline, scenario = (d["runs"][k] for k in ("baseline", "scenario"))
    cards = ""
    for k, r in (("Baseline", baseline), ("Scenario", scenario)):
        cards += f"<article><small>{k} · home win</small><b>{r['home_win']:.2%}</b><span>Mean score {r['score'][0]:.1f} – {r['score'][1]:.1f}</span></article>"
    cards += f"<article><small>Home win change</small><b>{100 * d['win_delta']:+.2f} pp</b><span>Sampling SE {100 * d['simulation_se']:.2f} pp</span></article>"
    traces = ""
    for key, r in (("base", baseline), ("changed", scenario)):
        end = r["trace"][-1]
        traces += f'<section id="{key}"><h3>Sample final · {home} {end[3]} – {end[4]} {away}</h3>'
        for j, club in enumerate((home, away)):
            traces += f"<h3>{club}</h3>" + court(d, r, j)
        traces += "</section>"
    model = escape(d.get("model", "W290"))
    method = (
        "The last two regulation minutes use previous scoring sequences selected by the simulated lead."
        if model == "W305"
        else ""
    )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>StatsEye · {home} vs {away}</title><style>{CSS}</style><main>
<header><small>StatsEye / Historical NBA scenario / {escape(d["asof"][:10])}</small>
<h1>{home} vs {away}</h1><p>{changes or "Unchanged participation"} · {d["draws"]:,} paired simulations at T−15</p></header>
<div class="cards">{cards}</div>
<p>Home scores appear first. The standard error covers random simulation noise only.
The model holds the scoring environment, other players’ availability and per-minute skill inputs fixed.
These changes are hypothetical and do not establish the effect of an injury.{(" " + method) if method else ""}</p>
<h2>Projected workload</h2><p>Means include missed games as zeros. Players are sorted by absolute change in points.
FGA counts field goal attempts. Reserves cover players missing from the candidate list.</p>
<h3>{away}</h3>{table(d, 1)}<h3>{home}</h3>{table(d, 0)}
<h2>One simulated game</h2><p>Colored minutes show each player on court. Hover for the score.
These are the first draws from each simulation, separate from the averages above.</p>
<input type="radio" id="a" name="case"><label for="a">Baseline</label>
<input type="radio" id="b" name="case" checked><label for="b">Scenario</label>
{traces}
<footer>Research model {model} · Game {escape(d["event"])} · Seed {d["seed"]} · {escape(d["asof"])}.
One-minute lineup steps and simplified possession rules. In historical tests the simulator
underpredicted overtime and trailed the analytic forecasts for winners and points.</footer></main></html>"""
