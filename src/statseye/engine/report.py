"""A standalone calibration and score report for any scorecard. No network requests."""

from html import escape
from pathlib import Path

from .scoring import Scorecard

_STYLE = """
.viz-root{color-scheme:light;--plane:#f9f9f9;--surface:#ffffff;--ink:#191919;--ink-2:#666666;
--grid:#e7e7e7;--axis:#c2c2c2;--border:rgba(11,11,11,.10);--series-1:#257de0}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{
color-scheme:dark;--plane:#0b0b0b;--surface:#191919;--ink:#efefef;--ink-2:#9c9c9c;--grid:#303030;
--axis:#474747;--border:rgba(255,255,255,.10);--series-1:#338ced}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--plane:#0b0b0b;--surface:#191919;
--ink:#efefef;--ink-2:#9c9c9c;--grid:#303030;--axis:#474747;--border:rgba(255,255,255,.10);
--series-1:#338ced}
html,body{margin:0}
.viz-root{background:var(--plane);color:var(--ink);min-height:100vh;padding:32px 24px 48px;
font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;box-sizing:border-box}
.wrap{max-width:1080px;margin:0 auto}
h1{font-size:22px;font-weight:600;margin:0 0 4px}
h2{font-size:16px;font-weight:600;margin:36px 0 4px}
h3{font-size:14px;font-weight:600;margin:0}
p{margin:0;color:var(--ink-2)}
.card{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:16px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:6px 12px 6px 0;text-align:right;border-bottom:1px solid var(--grid)}
th{font-weight:500;color:var(--ink-2)}
th:first-child,td:first-child{text-align:left}
tr:last-child td{border-bottom:0}
.scores{margin-top:12px;overflow-x:auto}
.charts{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px;
margin-top:16px}
svg{display:block;width:100%;height:auto;margin-top:8px;overflow:visible}
svg text{font:12px system-ui,-apple-system,"Segoe UI",sans-serif;fill:var(--ink-2)}
.grid{stroke:var(--grid);stroke-width:1}
.axis{stroke:var(--axis);stroke-width:1}
.ideal{stroke:var(--ink-2);stroke-width:1.5;stroke-dasharray:6 4}
.line{fill:none;stroke:var(--series-1);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.dot{fill:var(--series-1);stroke:var(--surface);stroke-width:2}
.hit{fill:transparent;cursor:default;outline:none}
.hit:hover+.dot,.hit:focus+.dot{stroke:var(--ink)}
details{margin-top:8px}
summary{cursor:pointer;color:var(--ink-2)}
#tip{position:fixed;pointer-events:none;background:var(--surface);color:var(--ink);
border:1px solid var(--border);border-radius:6px;padding:8px 10px;font-size:12px;
box-shadow:0 4px 16px rgba(0,0,0,.16);display:none;white-space:nowrap;z-index:2}
#tip b{display:block;font-size:14px;font-weight:600}
#tip span{color:var(--ink-2);display:block}
"""

_SCRIPT = """
const tip=document.getElementById('tip');
function show(e){const d=e.currentTarget.dataset;tip.replaceChildren();
const b=document.createElement('b');b.textContent=d.observed+' observed';tip.append(b);
for(const t of [d.forecast+' forecast on average',d.n+' forecasts between '+d.range]){
const s=document.createElement('span');s.textContent=t;tip.append(s)}
const r=e.currentTarget.getBoundingClientRect();tip.style.display='block';
const w=tip.offsetWidth;let x=r.right+8;if(x+w>innerWidth-8)x=r.left-w-8;
tip.style.left=Math.max(8,x)+'px';tip.style.top=Math.max(8,r.top-8)+'px'}
function hide(){tip.style.display='none'}
for(const el of document.querySelectorAll('.hit')){el.addEventListener('pointerenter',show);
el.addEventListener('focus',show);el.addEventListener('pointerleave',hide);
el.addEventListener('blur',hide)}
"""


def _number(value, digits=4):
    return "–" if value is None else f"{value:.{digits}f}"


def _percent(value):
    return f"{100 * value:.1f}%"


def _diagram(record) -> str:
    """Observed frequency against mean forecast, one dot per probability bin."""
    size, left, top = 220, 44, 8
    width, height = left + size + 16, top + size + 40

    def x(p):
        return left + size * p

    def y(p):
        return top + size * (1 - p)

    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        'aria-label="Observed frequency against forecast probability">'
    ]
    for tick in (0, 0.25, 0.5, 0.75, 1):
        parts.append(f'<line class="grid" x1="{left}" x2="{x(1)}" y1="{y(tick)}" y2="{y(tick)}"/>')
        parts.append(
            f'<text x="{left - 8}" y="{y(tick) + 4}" text-anchor="end">{100 * tick:.0f}%</text>'
        )
        parts.append(
            f'<text x="{x(tick)}" y="{y(0) + 18}" text-anchor="middle">{100 * tick:.0f}%</text>'
        )
    parts.append(f'<line class="axis" x1="{left}" x2="{x(1)}" y1="{y(0)}" y2="{y(0)}"/>')
    parts.append(f'<line class="ideal" x1="{x(0)}" y1="{y(0)}" x2="{x(1)}" y2="{y(1)}"/>')
    parts.append(f'<text x="{left + 6}" y="{top + 13}">Dashed line: perfect calibration</text>')
    parts.append(
        f'<text x="{left + size / 2}" y="{height - 4}" text-anchor="middle">'
        "Forecast probability</text>"
    )
    bins = record["calibration"]
    if len(bins) > 1:
        path = " ".join(f"{x(b['forecast']):.1f},{y(b['observed']):.1f}" for b in bins)
        parts.append(f'<polyline class="line" points="{path}"/>')
    for b in bins:
        cx, cy = f"{x(b['forecast']):.1f}", f"{y(b['observed']):.1f}"
        parts.append(
            f'<circle class="hit" tabindex="0" r="12" cx="{cx}" cy="{cy}" '
            f'data-observed="{_percent(b["observed"])}" data-forecast="{_percent(b["forecast"])}" '
            f'data-n="{b["n"]:,}" data-range="{100 * b["low"]:.0f}% and {100 * b["high"]:.0f}%"/>'
            f'<circle class="dot" r="4.5" cx="{cx}" cy="{cy}"/>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _bins(record) -> str:
    rows = "".join(
        f"<tr><td>{100 * b['low']:.0f}–{100 * b['high']:.0f}%</td><td>{b['n']:,}</td>"
        f"<td>{_percent(b['forecast'])}</td><td>{_percent(b['observed'])}</td></tr>"
        for b in record["calibration"]
    )
    return (
        "<details><summary>Table</summary><table><thead><tr><th>Forecast range</th>"
        "<th>Forecasts</th><th>Mean forecast</th><th>Observed</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></details>"
    )


def render(summary: dict | Scorecard, *, title: str, note: str = "") -> str:
    """Return one self-contained HTML page for a scorecard summary."""
    if isinstance(summary, Scorecard):
        summary = summary.summary()
    body = [f"<h1>{escape(title)}</h1>"]
    counts = f"{summary['pending']:,} forecasts awaiting results"
    if summary["unscored"]:
        counts += f" · {summary['unscored']:,} questions without a recorded outcome"
    graded = summary.get("outcomes", {})
    if graded.get("released"):
        counts += f" · {graded['released']:,} graded on results released by the scoring bound"
    if graded.get("supplied"):
        counts += f" · {graded['supplied']:,} graded on outcomes supplied by the caller"
    body.append(
        f"<p>{escape(note)}{' · ' if note else ''}{counts}. Lower scores are better. "
        "Rows for a whole quantity, such as the result, use the multi-class half Brier score.</p>"
    )
    for group, families in summary["groups"].items():
        body.append(f"<h2>{escape(group)}</h2>")
        rows = "".join(
            f"<tr><td>{escape(family)}</td><td>{r['scored']:,}</td>"
            f"<td>{_number(r.get('brier', r.get('half_brier')))}</td>"
            f"<td>{_number(r['log_loss'])}</td><td>{_number(r.get('rps'))}</td>"
            f"<td>{'–' if r.get('observed_rate') is None else _percent(r['observed_rate'])}</td>"
            f"<td>{r['zero_probability']:,}</td></tr>"
            for family, r in families.items()
        )
        body.append(
            '<div class="card scores"><table><thead><tr><th>Question</th><th>Scored</th>'
            "<th>Brier</th><th>Log loss</th><th>Ranked probability</th><th>Observed rate</th>"
            f"<th>Zero-probability outcomes</th></tr></thead><tbody>{rows}</tbody></table></div>"
        )
        charts = [
            f'<div class="card"><h3>{escape(family)}</h3>'
            f"<p>{r['scored']:,} forecasts · Brier {_number(r['brier'])}</p>"
            f"{_diagram(r)}{_bins(r)}</div>"
            for family, r in families.items()
            if r["kind"] == "event" and r["calibration"]
        ]
        if charts:
            body.append(f'<div class="charts">{"".join(charts)}</div>')
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{_STYLE}</style></head>"
        f'<body><div class="viz-root"><div class="wrap">{"".join(body)}</div>'
        f'<div id="tip"></div></div><script>{_SCRIPT}</script></body></html>'
    )


def save(summary: dict | Scorecard, path: str | Path, *, title: str, note: str = "") -> Path:
    """Write the report to a new file. Existing files are never overwritten."""
    path = Path(path)
    with path.open("x", encoding="utf-8") as out:
        out.write(render(summary, title=title, note=note))
    return path
