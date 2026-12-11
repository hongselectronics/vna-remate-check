"""Render an offline, printable report of a cable remate study."""

from decimal import Decimal, DecimalException, ROUND_CEILING, ROUND_FLOOR
from html import escape


_COLORS = ("#115e72", "#976225", "#765b96", "#386c46", "#b44555", "#4c659b")
_DASHES = ("", "8 3", "2 3", "8 3 2 3")


def _number(value):
    """Preserve significant digits without padding a column with trailing zeros."""
    value = Decimal(str(value))
    if not value:
        return "0"
    if -5 <= value.adjusted() <= 9:
        whole, dot, fraction = format(value, "f").partition(".")
        fraction = fraction.rstrip("0")
        return whole + dot + fraction if fraction else whole
    mantissa, exponent = format(value, "E").split("E")
    if "." in mantissa:
        mantissa = mantissa.rstrip("0").rstrip(".")
    return f"{mantissa}e{int(exponent)}"


def _frequency_scale(value):
    for scale, unit in ((10**9, "GHz"), (10**6, "MHz"), (10**3, "kHz")):
        if value >= scale:
            return scale, unit
    return 1, "Hz"


def _frequency_label(value):
    scale, unit = _frequency_scale(value)
    # Shift SI units exactly, including long decimal frequencies from a CSV.
    sign, digits, exponent = value.as_tuple()
    scaled = Decimal((sign, digits, exponent - (len(str(scale)) - 1)))
    return f"{_number(scaled)} {unit}"


def _tick_labels(values, digits):
    return [_number(Decimal(format(value, f".{digits}g"))) for value in values]


class _PlotRangeError(ValueError):
    """A numeric range cannot be represented on the chart axes."""


def _vertical_ticks(low, high):
    if high == low:
        padding = max(abs(low) / 20, Decimal("0.05"))
        low, high = low - padding, high + padding
    rough = (high - low) / 4
    decade = Decimal(1).scaleb(rough.adjusted())
    step = next(multiplier * decade for multiplier in (1, 2, 5, 10)
                if multiplier * decade >= rough)
    start = (low / step).to_integral_value(rounding=ROUND_FLOOR) * step
    end = (high / step).to_integral_value(rounding=ROUND_CEILING) * step
    count = (end - start) / step
    if not 1 <= count <= 8:
        raise _PlotRangeError
    return [start + i * step for i in range(int(count) + 1)]


def _run_style(index):
    return _COLORS[index % len(_COLORS)], _DASHES[(index // len(_COLORS)) % len(_DASHES)]


def _chart(study):
    points = study.points
    x_min, x_max = points[0].frequency_hz, points[-1].frequency_hz
    y_min = min(study.limit_db, min(point.lower_db for point in points))
    y_max = max(study.limit_db, max(point.upper_db for point in points))
    y_ticks = _vertical_ticks(y_min, y_max)
    left, right, top, bottom = 100, 790, 25, 232

    def x(value):
        if x_min == x_max:
            return (left + right) / 2
        return left + (right - left) * float((value - x_min) / (x_max - x_min))

    def y(value):
        return bottom - (bottom - top) * float((value - y_ticks[0]) / (y_ticks[-1] - y_ticks[0]))

    def pair(point, value):
        return f"{x(point.frequency_hz):.2f},{y(value):.2f}"

    elements = ['<svg class="plot" viewBox="0 0 860 295" role="img" '
                'aria-labelledby="plot-title plot-desc" xmlns="http://www.w3.org/2000/svg">',
                '<title id="plot-title">Insertion loss by frequency and remate</title>',
                '<desc id="plot-desc">Each trace represents one remate. The shaded band '
                'includes the user-supplied allowance. A dashed line marks the limit. '
                'The table below contains every plotted measurement and bound.</desc>']
    y_labels = _tick_labels(y_ticks, 7)
    y_title = "Insertion loss (dB)"
    if len(set(y_labels)) < len(y_labels):
        y_labels = _tick_labels([tick - study.limit_db for tick in y_ticks], 7)
        y_title = "Loss relative to limit (dB)"
    for tick, label in zip(y_ticks, y_labels):
        level = y(tick)
        elements.append(f'<path class="grid" d="M{left} {level:.2f}H{right}"/>'
                        f'<text x="{left - 11}" y="{level + 4:.2f}" text-anchor="end">{label}</text>')
    scale, unit = _frequency_scale(x_max)
    x_offsets = [Decimal(0)] if x_min == x_max else [i * (x_max - x_min) / 4 for i in range(5)]
    x_labels = _tick_labels([(x_min + offset) / scale for offset in x_offsets], 7)
    x_title = f"Frequency ({unit}, linear)"
    if len(set(x_labels)) < len(x_labels):
        # A narrow span near a high carrier can make absolute tick labels identical.
        scale, unit = _frequency_scale(x_max - x_min)
        x_labels = _tick_labels([offset / scale for offset in x_offsets], 7)
        x_title = f"Offset from first frequency ({unit}, linear)"
    for i, label in enumerate(x_labels):
        pos = (left + right) / 2 if len(x_labels) == 1 else left + i * (right - left) / 4
        elements.append(f'<path class="grid" d="M{pos:.2f} {top}V{bottom}"/>'
                        f'<text x="{pos:.2f}" y="{bottom + 20}" text-anchor="middle">{label}</text>')
    if len(points) == 1:
        point = points[0]
        elements.append(f'<path d="M{pair(point, point.upper_db)} L{pair(point, point.lower_db)}" '
                        'stroke="#a3c8ce" stroke-width="9"/>')
    else:
        edge = [pair(p, p.upper_db) for p in points]
        edge.extend(pair(p, p.lower_db) for p in reversed(points))
        elements.append(f'<polygon points="{" ".join(edge)}" fill="#d6e8eb" fill-opacity=".80" '
                        'stroke="#8db5be" stroke-width="1"/>')

    for i, name in enumerate(study.runs):
        color, dash = _run_style(i)
        locations = [pair(p, p.losses_db[i]) for p in points]
        elements.append(f'<g><title>{escape(name)}</title>')
        if len(points) > 1:
            elements.append(f'<polyline points="{" ".join(locations)}" fill="none" '
                            f'stroke="{color}" stroke-width="2" stroke-dasharray="{dash or "none"}"/>')
        # With dense sweeps the polyline itself resolves the trace at screen resolution.
        if len(points) <= 100:
            for p in points:
                elements.append(f'<circle cx="{x(p.frequency_hz):.2f}" cy="{y(p.losses_db[i]):.2f}" '
                                f'r="2.9" fill="{color}"/>')
        elements.append('</g>')
    limit_y = y(study.limit_db)
    elements.append(f'<path d="M{left} {limit_y:.2f}H{right}" stroke="#7f342f" '
                    'stroke-width="2.2" stroke-dasharray="7 5"/>')
    elements.append(f'<text x="{(left + right) / 2}" y="282" text-anchor="middle">{x_title}</text>'
                    '<text x="0" y="0" transform="translate(20 130) rotate(-90)" '
                    f'text-anchor="middle">{y_title}</text></svg>')
    return "".join(elements)


_CSS = """
*{box-sizing:border-box}
:root{color-scheme:light;--ink:#192f36;--muted:#496167;--line:#ccdadb;--teal:#115e72}
body{margin:0;background:#f3f6f5;color:var(--ink);font:16px/1.5 Inter,"Segoe UI",Arial,sans-serif}
main{max-width:1120px;margin:34px auto;padding:0 28px}
header,section{background:white;border:1px solid var(--line);padding:24px 30px}
header{border-top:5px solid var(--teal)}
section{margin-top:18px}
.heading{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}
h1,h2,p,figure,dl,dd{margin:0}
h1{font-size:clamp(1.6rem,4vw,2.55rem);line-height:1.1;letter-spacing:-.045em}
h2{font-size:1.22rem;letter-spacing:-.02em}
.description{margin-top:12px;max-width:80ch;white-space:pre-line;overflow-wrap:anywhere}
.status{display:inline-block;padding:.18em .65em;border-radius:20px;font-size:.82em;
font-weight:700;letter-spacing:.045em;border:1px solid currentColor}
.pass{background:#e0f1e4;color:#275d38}.review{background:#fff2d6;color:#7b4a0c}
.fail{background:#fae8e4;color:#853a32}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px 20px;
margin-top:22px;padding-top:16px;border-top:1px solid var(--line)}
dt,figcaption,.note{color:var(--muted);font-size:.875rem}dd{font-size:1.18rem;font-weight:650}
.minor{display:block;color:var(--muted);font-weight:400;font-size:.8rem}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;margin:12px 0;color:var(--muted);font-size:.85rem}
.legend span{display:inline-flex;align-items:center;gap:6px;overflow-wrap:anywhere;max-width:100%}
.swatch{width:22px;height:0;flex:none;border-top:3px solid var(--swatch)}
.band{height:10px;border:1px solid #8db5be;background:#d6e8eb}.limit{border-top:2px dashed #7f342f}
.scroll{overflow-x:auto}.plot{display:block;width:100%;min-width:560px}
.plot text{font:13px Inter,"Segoe UI",Arial,sans-serif;fill:var(--muted)}.grid{stroke:#d6e0df;stroke-width:1}
table{border-collapse:collapse;width:100%;margin-top:12px;font-size:.87rem;font-variant-numeric:tabular-nums}
th,td{padding:8px 10px;text-align:right;white-space:nowrap;border-bottom:1px solid var(--line)}
thead th{background:#ecf2f2;color:var(--muted);vertical-align:bottom}
th:first-child,td:last-child,th:last-child{text-align:left}tbody th{font-weight:550}
tbody tr:nth-child(even){background:#f7f9f8}.note{margin-top:8px}.rules{max-width:86ch;margin-top:8px}
@media(max-width:650px){main{margin:12px auto;padding:0 10px}header,section{padding:18px 16px}}
@media print{body{background:white;font-size:11pt}main{max-width:none;padding:0;margin:0}
header,section{padding:10px 0;border:0}section{margin-top:7px}figure,dl{break-inside:avoid}
.scroll{overflow:visible}.plot{min-width:0}table{font-size:8pt}th,td{padding:4px;white-space:normal}
thead{display:table-header-group}tr{break-inside:avoid}*{print-color-adjust:exact}}
"""


def _status(verdict):
    return f'<span class="status {escape(verdict.lower())}">{escape(verdict)}</span>'


def render_html(study, *, description=""):
    """Return a self-contained HTML report for an analyzed study."""
    largest_spread = max(study.points, key=lambda point: point.spread_db)
    counts = {v: sum(p.verdict == v for p in study.points) for v in ("PASS", "REVIEW", "FAIL")}
    legend = ['<span><i class="swatch band"></i>Range with allowance</span>',
              '<span><i class="swatch limit"></i>Loss limit</span>']
    for i, name in enumerate(study.runs):
        color, dash = _run_style(i)
        line = "dashed" if dash else "solid"
        legend.append(f'<span><i class="swatch" style="--swatch:{color};border-top-style:{line}"></i>'
                      f'{escape(name)}</span>')
    run_headers = "".join(f'<th scope="col">{escape(name)}</th>' for name in study.runs)
    rows = []
    for point in study.points:
        values = (*point.losses_db, point.lower_db, point.upper_db, point.spread_db)
        cells = "".join(f"<td>{_number(v)}</td>" for v in values)
        rows.append(f'<tr><th scope="row">{_number(point.frequency_hz)}</th>{cells}'
                    f'<td>{_status(point.verdict)}</td></tr>')
    description_html = f'<p class="description">{escape(description)}</p>' if description else ""
    try:
        chart_html = _chart(study)
    except (DecimalException, _PlotRangeError):
        chart_html = '<p>The numeric range exceeds the chart scale. See the exact values in the table.</p>'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VNA remate study | {escape(study.verdict)}</title><style>{_CSS}</style></head>
<body><main><header>
<div class="heading"><h1>VNA remate study</h1>{_status(study.verdict)}</div>{description_html}
<dl><div><dt>Insertion-loss limit</dt><dd>{_number(study.limit_db)} dB</dd></div>
<div><dt>User-supplied allowance</dt><dd>±{_number(study.allowance_db)} dB</dd></div>
<div><dt>Remate sweeps</dt><dd>{len(study.runs)}</dd></div>
<div><dt>Largest remate spread</dt><dd>{_number(largest_spread.spread_db)} dB
<span class="minor">at {_frequency_label(largest_spread.frequency_hz)}</span></dd></div></dl></header>
<section><h2>Insertion loss across remates</h2><figure><div class="legend">{''.join(legend)}</div>
<div class="scroll">{chart_html}</div><figcaption>Insertion loss is −S21 (dB).
Lines connect samples. Verdicts apply at the sampled frequencies.</figcaption></figure></section>
<section><h2>Measurement results</h2><p class="note">{len(study.points)} frequency points ·
{counts['PASS']} pass · {counts['REVIEW']} review · {counts['FAIL']} fail. All loss values are in dB.</p>
<div class="scroll"><table aria-label="Insertion loss per sweep and decision bounds">
<thead><tr><th scope="col">Frequency (Hz)</th>{run_headers}<th scope="col">Lower bound</th>
<th scope="col">Upper bound</th><th scope="col">Spread</th><th scope="col">Verdict</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div></section>
<section><h2>Decision rule</h2><p class="rules">At each frequency, subtract the allowance from the
smallest measured loss and add it to the largest. A point passes if the upper bound is at or below
the limit. It fails if the lower bound exceeds the limit. All other points require review.</p>
<p class="rules">Any failing point makes the study fail. Otherwise, any point requiring review makes
the study require review. The study passes when every point passes.</p></section></main></body></html>"""
