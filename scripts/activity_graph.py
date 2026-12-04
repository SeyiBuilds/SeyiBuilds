"""Draw a GitHub contribution line graph as an SVG.

Reads GitHub's public contributions page (the same numbers as the green squares
on the profile, private contributions included when the profile shows them), so
it needs no token and no outside service. A GitHub Action runs it and publishes
the SVG to the `output` branch, which the README shows.

Usage: python activity_graph.py <username> <out.svg> [--days 31] [--html saved_page.html]
"""
import argparse
import html
import math
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timezone

TEAL, POINT, MUTED = "#1f9c8f", "#c9d1d9", "#8b949e"
W, H = 1200, 420
LEFT, RIGHT, TOP, BOTTOM = 80, 40, 80, 70


def fetch(user, tries=4):
    url = f"https://github.com/users/{user}/contributions"
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (activity-graph)"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception as e:  # transient network errors: retry
            last = e
            time.sleep(3)
    sys.exit(f"could not fetch {url}: {last}")


def parse(page):
    """Return {date: count} from the contributions calendar HTML."""
    day_ids = {}
    for td in re.findall(r"<td\b[^>]*\bdata-date=[^>]*>", page):
        d = re.search(r'data-date="([^"]+)"', td)
        i = re.search(r'\bid="([^"]+)"', td)
        if d and i:
            day_ids[i.group(1)] = d.group(1)
    counts = {}
    for for_id, text in re.findall(r'<tool-tip\b[^>]*\bfor="([^"]+)"[^>]*>([^<]*)</tool-tip>', page):
        if for_id in day_ids:
            m = re.match(r"\s*([\d,]+) contributions?", text)
            counts[day_ids[for_id]] = int(m.group(1).replace(",", "")) if m else 0
    return counts


def nice_top(peak, ticks=4):
    raw = max(peak, ticks) / ticks
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    step = max(1, math.ceil(step))
    return step * ticks, step


def smooth_path(pts):
    """Monotone cubic curve through the points (never dips below zero or overshoots)."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    n = len(pts)
    dx = [xs[i + 1] - xs[i] for i in range(n - 1)]
    s = [(ys[i + 1] - ys[i]) / dx[i] for i in range(n - 1)]
    m = [s[0]] + [0 if s[i - 1] * s[i] <= 0 else (s[i - 1] + s[i]) / 2 for i in range(1, n - 1)] + [s[-1]]
    for i in range(n - 1):
        if s[i] == 0:
            m[i] = m[i + 1] = 0
            continue
        a, b = m[i] / s[i], m[i + 1] / s[i]
        if a * a + b * b > 9:
            t = 3 / math.sqrt(a * a + b * b)
            m[i], m[i + 1] = t * a * s[i], t * b * s[i]
    d = f"M{xs[0]:.1f},{ys[0]:.1f}"
    for i in range(n - 1):
        h = dx[i] / 3
        d += (f" C{xs[i] + h:.1f},{ys[i] + m[i] * h:.1f} {xs[i + 1] - h:.1f},{ys[i + 1] - m[i + 1] * h:.1f}"
              f" {xs[i + 1]:.1f},{ys[i + 1]:.1f}")
    return d


def render(user, series):
    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM
    base = TOP + ph
    top, step = nice_top(max(c for _, c in series))
    pts = [(LEFT + pw * i / (len(series) - 1), base - ph * c / top) for i, (_, c) in enumerate(series)]
    line = smooth_path(pts)
    total = sum(c for _, c in series)
    first, last = series[0][0], series[-1][0]
    span = f"{first:%d %b} – {last:%d %b %Y}"
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="Segoe UI, Ubuntu, Helvetica, Arial, sans-serif" role="img" '
        f'aria-label="{html.escape(user)} made {total} contributions from {span}">',
        f"<title>{html.escape(user)}: {total} contributions, {span}</title>",
        '<defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{TEAL}" stop-opacity="0.45"/>'
        f'<stop offset="1" stop-color="{TEAL}" stop-opacity="0.02"/></linearGradient></defs>',
        f'<text x="{W / 2}" y="38" text-anchor="middle" font-size="24" font-weight="600" fill="{TEAL}">'
        f"{html.escape(user)}'s Contribution Graph</text>",
        f'<text x="{W / 2}" y="62" text-anchor="middle" font-size="13" fill="{MUTED}">'
        f"{total} contributions · {span}</text>",
    ]
    for k in range(5):  # y grid and labels
        y = base - ph * k / 4
        out.append(f'<line x1="{LEFT}" y1="{y:.1f}" x2="{W - RIGHT}" y2="{y:.1f}" stroke="{MUTED}" '
                   f'stroke-opacity="0.25" stroke-dasharray="{"0" if k == 0 else "4 4"}"/>')
        out.append(f'<text x="{LEFT - 12}" y="{y + 4:.1f}" text-anchor="end" font-size="12" fill="{MUTED}">{step * k}</text>')
    for (d, _), (x, _) in zip(series, pts):  # x labels: day of month
        out.append(f'<text x="{x:.1f}" y="{base + 22}" text-anchor="middle" font-size="12" fill="{MUTED}">{d.day}</text>')
    out += [
        f'<text x="{W / 2}" y="{H - 14}" text-anchor="middle" font-size="13" fill="{MUTED}">Days</text>',
        f'<text transform="translate(24 {TOP + ph / 2}) rotate(-90)" text-anchor="middle" font-size="13" '
        f'fill="{MUTED}">Contributions</text>',
        f'<path d="{line} L{pts[-1][0]:.1f},{base} L{pts[0][0]:.1f},{base} Z" fill="url(#fill)"/>',
        f'<path d="{line}" fill="none" stroke="{TEAL}" stroke-width="3" stroke-linejoin="round"/>',
    ]
    for (d, c), (x, y) in zip(series, pts):
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{POINT}" stroke="{TEAL}" stroke-width="2"><title>{d:%d %b}: {c}</title></circle>')
    out.append("</svg>")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("user")
    ap.add_argument("out")
    ap.add_argument("--days", type=int, default=31)
    ap.add_argument("--html", help="read a saved contributions page instead of fetching")
    args = ap.parse_args()
    page = open(args.html, encoding="utf-8").read() if args.html else fetch(args.user)
    counts = parse(page)
    if len(counts) < 300:  # GitHub changed the page layout: fail so the old graph stays up
        sys.exit(f"parsed only {len(counts)} days from the contributions page; layout may have changed")
    series = [(date.fromisoformat(d), c) for d, c in sorted(counts.items())][-args.days:]
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(render(args.user, series))
    print(f"wrote {args.out}: {len(series)} days, {sum(c for _, c in series)} contributions, "
          f"generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC")


if __name__ == "__main__":
    main()
