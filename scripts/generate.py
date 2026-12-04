#!/usr/bin/env python3
"""Build the animated profile cards in assets/ from live GitHub data.

Every card is a 1200-wide SVG. All motion uses native SVG <animate> /
<animateTransform> loops (repeatCount="indefinite"), so it plays inside
GitHub's <img> rendering. Runs daily in GitHub Actions.
Standard library only. Local test: python3 scripts/generate.py --data data.json
"""
import argparse
import base64
import datetime as dt
import html
import json
import math
import os
import random
import re
import sys
import time
import urllib.request

# ---------------------------------------------------------------- config ---
LOGIN = os.environ.get("GH_USER", "nudarofficial")
TAGLINE = "Nudar  |  AI • Marketing • Design"
STACK = ["Python", "SQL", "Machine Learning", "Data Analysis", "Design"]

# Project cards, in README order. Descriptions come from each project's own
# README or channel. "repo" adds a live star count when there is one.
PROJECTS = [
    {"slug": "humanize", "kind": "BUILD · REPO", "title": "humanize", "repo": "humanize", "motif": "humanize",
     "desc": "Turns robotic AI text into natural writing, every fact intact.",
     "meta": "Claude Skill · English + Arabic"},
    {"slug": "water-quality-classifier", "kind": "BUILD · REPO", "title": "Water Quality Classifier",
     "repo": "water-quality-classifier", "motif": "water",
     "desc": "Machine learning model that rates water Safe or Not Safe.",
     "meta": "Python · scikit-learn"},
    {"slug": "student-performance-early-warning-sql", "kind": "BUILD · REPO",
     "title": "Student Performance Early-Warning SQL", "repo": "student-performance-early-warning-sql", "motif": "sql",
     "desc": "MySQL database that flags at-risk students early.",
     "meta": "MySQL · SQL · XML"},
    {"slug": "nudar-official", "kind": "CREATE · BRAND", "title": "Nudar Official", "motif": "nudar",
     "desc": "Tools, ideas and lessons on AI, marketing and design.",
     "meta": "Instagram · TikTok"},
    {"slug": "astrovenx", "kind": "CREATE · CHANNEL", "title": "Astrovenx", "motif": "astro",
     "desc": "Space discoveries and celestial events, in English.",
     "meta": "Instagram · TikTok · YouTube"},
]

# Palette sampled from the logo (cobalt mark #0432B8 on #E8E8E8 paper).
P = {
    "bg0": "#04060D",       # outer frame
    "bg1": "#080D1C",       # card panel (dark)
    "bg1b": "#0E1A44",      # card panel (cobalt tint)
    "bg2": "#0F1630",       # tiles, pills
    "line": "#1E2A52",      # borders
    "primary": "#0432B8",   # logo cobalt
    "bright": "#2F5BFF",    # glow blue
    "light": "#8FA8FF",     # highlight blue
    "text": "#E8E8E8",      # logo paper
    "muted": "#9AA3BC",
    "dim": "#5D6788",
}
W = 1200

SANS = "'Segoe UI', Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "'SFMono-Regular', Menlo, Consolas, 'Liberation Mono', monospace"
LOOP = 'repeatCount="indefinite"'


# ----------------------------------------------------------------- fetch ---
def _get(url, token=None, data=None, accept="application/vnd.github+json", tries=3):
    """GET/POST with retries, so one network blip does not fail the daily run."""
    for attempt in range(tries):
        try:
            return _get_once(url, token, data, accept)
        except Exception:  # noqa: BLE001
            if attempt == tries - 1:
                raise
            time.sleep(2 ** (attempt + 1))


def _get_once(url, token, data, accept):
    headers = {"User-Agent": "profile-cards", "Accept": accept}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if data is not None:
        data = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(), r.headers.get("Content-Type", "")


def _json(url, token=None, data=None):
    return json.loads(_get(url, token, data)[0])


def fetch_calendar(token):
    """Contribution calendar via GraphQL, falling back to the public HTML page."""
    if token:
        try:
            q = """query($l:String!){user(login:$l){contributionsCollection{
              contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}"""
            res = _json("https://api.github.com/graphql", token, {"query": q, "variables": {"l": LOGIN}})
            weeks = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
            return {d["date"]: d["contributionCount"] for w in weeks for d in w["contributionDays"]}
        except Exception as e:  # noqa: BLE001
            print("GraphQL calendar failed, scraping instead:", e, file=sys.stderr)
    page = _get(f"https://github.com/users/{LOGIN}/contributions", accept="text/html")[0].decode()
    ids = dict(re.findall(r'data-date="(\d{4}-\d\d-\d\d)"[^>]*?id="([^"]+)"', page))
    ids.update({d: i for i, d in re.findall(r'id="([^"]+)"[^>]*?data-date="(\d{4}-\d\d-\d\d)"', page)})
    tips = {}
    for tid, txt in re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]*)<', page):
        m = re.match(r"\s*(\d+|No) contribution", txt)
        tips[tid] = 0 if not m or m.group(1) == "No" else int(m.group(1))
    if not ids:
        raise RuntimeError("could not read contribution calendar")
    return {d: tips.get(i, 0) for d, i in ids.items()}


def fetch(token):
    user = _json(f"https://api.github.com/users/{LOGIN}", token)
    raw = _json(f"https://api.github.com/users/{LOGIN}/repos?per_page=100&sort=pushed", token)
    repos = []
    for r in raw:
        if r.get("fork"):
            continue
        repos.append({
            "name": r["name"], "description": r.get("description") or "",
            "stars": r["stargazers_count"], "fork": False, "pushed_at": r["pushed_at"],
            "topics": r.get("topics") or [], "languages": _json(r["languages_url"], token),
        })
    days = fetch_calendar(token)
    dates = sorted(days)
    avatar = None
    try:
        body, ctype = _get(user["avatar_url"] + "&s=160", accept="image/*")
        avatar = f"data:{ctype or 'image/png'};base64," + base64.b64encode(body).decode()
    except Exception as e:  # noqa: BLE001
        print("avatar fetch failed:", e, file=sys.stderr)
    return {
        "user": {k: user.get(k) for k in ("login", "name", "bio", "location", "followers", "public_repos")},
        "avatar": avatar,
        "repos": repos,
        "calendar": {"start": dates[0], "end": dates[-1], "days": {d: c for d, c in days.items() if c}},
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


# --------------------------------------------------------------- helpers ---
def esc(s):
    return html.escape(str(s), quote=True)


def compact(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1000:
        return f"{n / 1000:.1f}K".replace(".0K", "K")
    return str(n)


def milestone(v):
    for s in (5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000):
        if s > v:
            return s
    return v * 2 or 1


def ago(iso, now):
    t = dt.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    days = (now - t).days
    if days < 1:
        return "today"
    if days < 30:
        return f"{days}d ago"
    if days < 365:
        return f"{days // 30}mo ago"
    return f"{days // 365}y ago"


def text_w(s, size, mono=False):
    return len(s) * size * (0.61 if mono else 0.55)


def wrap(s, chars, lines):
    words, out, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + (1 if cur else 0) <= chars:
            cur = f"{cur} {w}".strip()
        else:
            out.append(cur)
            cur = w
            if len(out) == lines:
                break
    if len(out) < lines and cur:
        out.append(cur)
    if sum(len(x.split()) for x in out) < len(words):
        out[-1] = out[-1].rstrip(".,;:") + "…"
    return out[:lines]


def mix(a, b, t):
    a = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def svg(h, body, label=""):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
        f'role="img" aria-label="{esc(label)}" fill="none">\n<title>{esc(label)}</title>\n'
        f'<style>.s{{font-family:{SANS}}}.m{{font-family:{MONO}}}</style>\n{body}\n</svg>\n'
    )


def frame(h, stamp, glow_dur=4):
    """Outer frame, pulsing glow border, glass inner panel, shared filters."""
    p = P
    return f"""<defs>
<linearGradient id="panel" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p['bg1']}"/><stop offset=".55" stop-color="{p['bg1']}"/><stop offset="1" stop-color="{p['bg1b']}"/></linearGradient>
<radialGradient id="corner" cx="1" cy="0" r="1"><stop offset="0" stop-color="{p['bright']}" stop-opacity=".22"/><stop offset="1" stop-color="{p['bright']}" stop-opacity="0"/></radialGradient>
<linearGradient id="glass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".22"/><stop offset=".4" stop-color="#FFFFFF" stop-opacity=".05"/><stop offset="1" stop-color="#FFFFFF" stop-opacity=".12"/></linearGradient>
<linearGradient id="edge" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p['bright']}"/><stop offset=".5" stop-color="{p['light']}"/><stop offset="1" stop-color="{p['primary']}"/></linearGradient>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<filter id="soft" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="10"/></filter>
<clipPath id="inner"><rect x="18" y="18" width="{W - 36}" height="{h - 36}" rx="22"/></clipPath>
</defs>
<rect x="1" y="1" width="{W - 2}" height="{h - 2}" rx="28" fill="{p['bg0']}"/>
<rect x="4" y="4" width="{W - 8}" height="{h - 8}" rx="26" stroke="url(#edge)" stroke-width="4" filter="url(#soft)" opacity=".5">
  <animate attributeName="opacity" values=".15;.85;.15" dur="{glow_dur}s" {LOOP}/>
</rect>
<rect x="1.5" y="1.5" width="{W - 3}" height="{h - 3}" rx="28" stroke="url(#edge)" stroke-width="2" opacity=".6">
  <animate attributeName="stroke-opacity" values=".35;1;.35" dur="{glow_dur}s" {LOOP}/>
</rect>
<rect x="18" y="18" width="{W - 36}" height="{h - 36}" rx="22" fill="url(#panel)"/>
<rect x="18" y="18" width="{W - 36}" height="{h - 36}" rx="22" fill="url(#corner)"/>
<rect x="18.75" y="18.75" width="{W - 37.5}" height="{h - 37.5}" rx="21.5" stroke="url(#glass)" stroke-width="1.5"/>
<text x="{W - 44}" y="{h - 36}" text-anchor="end" class="m" font-size="13" fill="{p['dim']}">{esc(stamp)}</text>"""


def stats(cal):
    start = dt.date.fromisoformat(cal["start"])
    end = dt.date.fromisoformat(cal["end"])
    days, d = [], start
    while d <= end:
        days.append((d, int(cal["days"].get(d.isoformat(), 0))))
        d += dt.timedelta(days=1)
    total = sum(c for _, c in days)
    active = sum(1 for _, c in days if c)
    longest = run = 0
    for _, c in days:
        run = run + 1 if c else 0
        longest = max(longest, run)
    return days, total, active, longest


def avatar_img(d, cx, cy, r, cid):
    p = P
    if d.get("avatar"):
        return (f'<clipPath id="{cid}"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath>'
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{p["text"]}"/>'
                f'<image href="{d["avatar"]}" x="{cx - r}" y="{cy - r}" width="{2 * r}" height="{2 * r}" '
                f'clip-path="url(#{cid})" preserveAspectRatio="xMidYMid slice"/>')
    name = d["user"].get("name") or d["user"]["login"]
    initials = "".join(w[0] for w in name.split()[:2]).upper()
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{p["bg2"]}"/>'
            f'<text x="{cx}" y="{cy + r * 0.32:.0f}" text-anchor="middle" class="s" font-size="{r * 0.85:.0f}" '
            f'font-weight="800" fill="{p["text"]}">{esc(initials)}</text>')


# ---------------------------------------------------------------- header ---
def header(d, st, stamp):
    H = 340
    p, u = P, d["user"]
    total = st[1]
    name = u.get("name") or u["login"]
    cx, cy, r = 168, 170, 80
    pills, x = [], 302
    for i, s in enumerate(STACK):
        w = text_w(s, 18, True) + 40
        pills.append(
            f'<rect x="{x:.0f}" y="262" width="{w:.0f}" height="40" rx="20" fill="{p["bg2"]}" stroke="{p["line"]}" stroke-width="1.5">'
            f'<animate attributeName="stroke" values="{p["line"]};{p["bright"]};{p["line"]}" dur="4s" begin="{i * 0.6:.1f}s" {LOOP}/></rect>'
            f'<text x="{x + w / 2:.0f}" y="288" text-anchor="middle" class="m" font-size="18" fill="{p["text"]}">{esc(s)}</text>')
        x += w + 12
    loc = f' · {u["location"]}' if u.get("location") else ""
    body = f"""{frame(H, "")}
<defs>
<linearGradient id="ring" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p['bright']}"/><stop offset="1" stop-color="{p['light']}"/></linearGradient>
<linearGradient id="num" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p['light']}"/><stop offset="1" stop-color="{p['bright']}"/></linearGradient>
<radialGradient id="halo"><stop offset="0" stop-color="{p['bright']}" stop-opacity=".55"/><stop offset="1" stop-color="{p['bright']}" stop-opacity="0"/></radialGradient>
<linearGradient id="sweep" x1="0" y1="0" x2="1" y2="0">
  <stop offset="0" stop-color="{p['light']}" stop-opacity="0"/><stop offset=".5" stop-color="{p['light']}" stop-opacity=".16"/><stop offset="1" stop-color="{p['light']}" stop-opacity="0"/>
</linearGradient>
</defs>
<g clip-path="url(#inner)">
  <rect x="-400" y="0" width="400" height="{H}" fill="url(#sweep)" transform="skewX(-20)">
    <animateTransform attributeName="transform" type="translate" values="-200 0;1700 0" dur="5s" {LOOP} additive="sum"/>
  </rect>
</g>
<g>
  <animateTransform attributeName="transform" type="translate" values="0 0;0 -12;0 0" dur="4s" {LOOP}/>
  <circle cx="{cx}" cy="{cy}" r="{r + 40}" fill="url(#halo)">
    <animate attributeName="r" values="{r + 28};{r + 48};{r + 28}" dur="4s" {LOOP}/>
  </circle>
  {avatar_img(d, cx, cy, r, "av")}
  <circle cx="{cx}" cy="{cy}" r="{r + 8}" stroke="url(#ring)" stroke-width="5" filter="url(#glow)"/>
  <circle cx="{cx}" cy="{cy}" r="{r + 22}" stroke="{p['light']}" stroke-opacity=".6" stroke-width="2" stroke-dasharray="6 12">
    <animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="18s" {LOOP}/>
  </circle>
  <circle cx="{cx + r + 22}" cy="{cy}" r="6" fill="{p['light']}" filter="url(#glow)">
    <animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="-360 {cx} {cy}" dur="9s" {LOOP}/>
  </circle>
</g>
<text x="304" y="104" class="m" font-size="20" fill="{p['light']}">@{esc(u['login'])}{esc(loc)}</text>
<text x="300" y="188" class="s" font-size="76" font-weight="800" letter-spacing="-2" fill="{p['text']}">{esc(name)}<tspan fill="{p['bright']}">.</tspan></text>
<text x="304" y="234" class="s" font-size="24" fill="{p['muted']}">{esc(TAGLINE)}</text>
{''.join(pills)}
<text x="{W - 70}" y="160" text-anchor="end" class="s" font-size="84" font-weight="800" fill="url(#num)" filter="url(#glow)">{compact(total)}
  <animate attributeName="opacity" values="1;.75;1" dur="3s" {LOOP}/></text>
<text x="{W - 70}" y="196" text-anchor="end" class="m" font-size="15" letter-spacing="2" fill="{p['muted']}">CONTRIBUTIONS · 12 MO</text>"""
    return svg(H, body, f"{name}. {TAGLINE}")


# ------------------------------------------------------------------ city ---
def city(d, st, stamp):
    H = 580
    p = P
    days, total, active, longest = st
    peak = max([c for _, c in days] + [1])
    ux, uy = 15.0, -4.6     # one week
    vx, vy = 10.0, 6.4      # one weekday
    ox, oy = 300, 438
    first_wd = (days[0][0].weekday() + 1) % 7  # Sunday = 0
    cells = []
    for i, (_, c) in enumerate(days):
        col, row = divmod(i + first_wd, 7)
        cells.append((col, row, c))
    ncols = cells[-1][0] + 1
    cells.sort(key=lambda t: t[1] * vy + t[0] * uy)  # far to near
    g = 0.08

    def pts(*q, up=0.0):
        return " ".join(f"{x:.1f},{y - up:.1f}" for x, y in q)

    parts, tops = [], []
    for col, row, c in cells:
        bx, by = ox + col * ux + row * vx, oy + col * uy + row * vy
        a = (bx + g * (ux + vx), by + g * (uy + vy))
        b = (a[0] + (1 - 2 * g) * ux, a[1] + (1 - 2 * g) * uy)
        cc = (b[0] + (1 - 2 * g) * vx, b[1] + (1 - 2 * g) * vy)
        e = (a[0] + (1 - 2 * g) * vx, a[1] + (1 - 2 * g) * vy)
        if c:
            t = math.sqrt(c / peak)
            h = 18 + 112 * t
            top = mix("#3A66FF", "#C9D5FF", t)
            front, left = mix("#0432B8", "#3D63E6", t), mix("#021A66", "#1D3FB0", t)
        else:
            h, top, front, left = 2.2, "#141C38", "#0C1228", "#080D1E"
        face = (f'<polygon points="{pts(a, e)} {pts(e, a, up=h)}" fill="{left}"/>'
                f'<polygon points="{pts(e, cc)} {pts(cc, e, up=h)}" fill="{front}"/>'
                f'<polygon points="{pts(a, b, cc, e, up=h)}" fill="{top}"/>')
        if c:
            face += (f'<polygon points="{pts(a, b, cc, e, up=h)}" fill="#FFFFFF" opacity="0">'
                     f'<animate attributeName="opacity" values="0;.45;0" dur="3.5s" begin="{(col % 7) * 0.5:.1f}s" {LOOP}/></polygon>')
            mx = (a[0] + cc[0]) / 2
            my = (a[1] + cc[1]) / 2 - h
            tops.append((c, mx, my))
        parts.append(face)

    # light beam sweeping along the weeks
    q0 = (ox, oy - 3)
    beam = pts(q0, (q0[0] + ux * 1.6, q0[1] + uy * 1.6),
               (q0[0] + ux * 1.6 + vx * 7, q0[1] + uy * 1.6 + vy * 7), (q0[0] + vx * 7, q0[1] + vy * 7))
    tx, ty = ux * (ncols - 1.6), uy * (ncols - 1.6)
    beam_svg = f"""<polygon points="{beam}" fill="url(#beamfill)" filter="url(#glow)">
  <animateTransform attributeName="transform" type="translate" values="0 0;{tx:.1f} {ty:.1f}" dur="6s" {LOOP}/>
  <animate attributeName="opacity" values="0;.9;.9;0" keyTimes="0;.1;.85;1" dur="6s" {LOOP}/>
</polygon>"""

    beacons = []
    for i, (c, mx, my) in enumerate(sorted(tops, reverse=True)[:3]):
        beacons.append(f"""<line x1="{mx:.1f}" y1="{my:.1f}" x2="{mx:.1f}" y2="{my - 70:.1f}" stroke="{p['light']}" stroke-width="2" stroke-linecap="round" opacity=".5">
  <animate attributeName="opacity" values=".1;.7;.1" dur="2.4s" begin="{i * 0.5:.1f}s" {LOOP}/></line>
<circle cx="{mx:.1f}" cy="{my:.1f}" r="5" fill="{p['light']}" filter="url(#glow)">
  <animate attributeName="opacity" values="1;.4;1" dur="1.2s" begin="{i * 0.3:.1f}s" {LOOP}/></circle>
<circle cx="{mx:.1f}" cy="{my:.1f}" r="5" stroke="{p['light']}" stroke-width="2.5">
  <animate attributeName="r" values="5;30" dur="2s" begin="{i * 0.5:.1f}s" {LOOP}/>
  <animate attributeName="opacity" values="1;0" dur="2s" begin="{i * 0.5:.1f}s" {LOOP}/></circle>""")

    rnd = random.Random(7)
    sparks = []
    for i in range(30):
        x = rnd.uniform(380, 1150)
        y = rnd.uniform(140, 430)
        dur = rnd.uniform(4, 8)
        sparks.append(
            f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{rnd.uniform(1.6, 3.4):.1f}" fill="{p["light"]}" filter="url(#glow)" opacity="0">'
            f'<animate attributeName="opacity" values="0;1;0" dur="{dur:.1f}s" begin="{i * 0.27:.2f}s" {LOOP}/>'
            f'<animateTransform attributeName="transform" type="translate" values="0 20;0 -70" dur="{dur:.1f}s" begin="{i * 0.27:.2f}s" {LOOP}/></circle>')

    s0, s1 = days[0][0].strftime("%b %Y"), days[-1][0].strftime("%b %Y")
    body = f"""{frame(H, stamp)}
<defs>
<radialGradient id="ground"><stop offset="0" stop-color="{p['bright']}" stop-opacity=".5"/><stop offset="1" stop-color="{p['bright']}" stop-opacity="0"/></radialGradient>
<linearGradient id="beamfill" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{p['light']}" stop-opacity="0"/><stop offset=".5" stop-color="{p['light']}" stop-opacity=".8"/><stop offset="1" stop-color="{p['light']}" stop-opacity="0"/></linearGradient>
</defs>
<ellipse cx="760" cy="350" rx="480" ry="160" fill="url(#ground)">
  <animate attributeName="opacity" values=".35;1;.35" dur="4s" {LOOP}/>
</ellipse>
{''.join(parts)}
{beam_svg}
{''.join(beacons)}
{''.join(sparks)}
<text x="62" y="94" class="m" font-size="17" letter-spacing="3" fill="{p['light']}">CONTRIBUTION CITY</text>
<text x="58" y="176" class="s" font-size="80" font-weight="800" fill="{p['text']}">{compact(total)}</text>
<text x="62" y="212" class="s" font-size="21" fill="{p['muted']}">contributions in the last year</text>
<text x="62" y="264" class="m" font-size="19" fill="{p['text']}">{active} active day{'s' if active != 1 else ''}</text>
<text x="62" y="296" class="m" font-size="19" fill="{p['text']}">Longest streak {longest} day{'s' if longest != 1 else ''}</text>
<text x="62" y="{H - 64}" class="m" font-size="15" fill="{p['dim']}">@{esc(d['user']['login'])}</text>
<text x="62" y="{H - 40}" class="m" font-size="15" fill="{p['dim']}">{s0} → {s1}</text>"""
    return svg(H, body, f"Contribution city: {total} contributions in the last year")


# ---------------------------------------------------------------- signal ---
def signal(d, st, stamp):
    H = 360
    p = P
    _, total, active, longest = st
    repos = len([r for r in d["repos"] if not r.get("fork")])
    tiles = [
        ("CONTRIBUTIONS", total, milestone(total), p["light"], ""),
        ("ORIGINAL REPOS", repos, milestone(repos), p["text"], ""),
        ("ACTIVE DAYS", active, 365, p["bright"], ""),
        ("LONGEST STREAK", longest, milestone(longest), p["text"], "d"),
    ]
    tw, gap, x0, y0, th = 258, 22, 54, 148, 140
    out = []
    for i, (lab, val, goal, col, suf) in enumerate(tiles):
        x = x0 + i * (tw + gap)
        bw = tw - 44
        fw = bw * max(0.04, min(1, val / goal))
        out.append(f"""<rect x="{x}" y="{y0}" width="{tw}" height="{th}" rx="18" fill="{p['bg2']}" stroke="{p['line']}" stroke-width="1.5"/>
<rect x="{x + .75}" y="{y0 + .75}" width="{tw - 1.5}" height="{th - 1.5}" rx="17.5" stroke="url(#glass)"/>
<text x="{x + 22}" y="{y0 + 38}" class="m" font-size="15" letter-spacing="1.5" fill="{p['muted']}">{lab}</text>
<text x="{x + tw - 22}" y="{y0 + 38}" text-anchor="end" class="m" font-size="14" fill="{p['dim']}">/ {compact(goal)}{suf}</text>
<text x="{x + 22}" y="{y0 + 94}" class="s" font-size="50" font-weight="800" fill="{col}">{compact(val)}{suf}</text>
<rect x="{x + 22}" y="{y0 + 112}" width="{bw}" height="10" rx="5" fill="{p['line']}"/>
<rect x="{x + 22}" y="{y0 + 112}" width="{fw:.1f}" height="10" rx="5" fill="{col}" filter="url(#glow)">
  <animate attributeName="width" values="0;{fw:.1f};{fw:.1f};{fw:.1f}" keyTimes="0;.3;.9;1" dur="6s" begin="{i * 0.3:.1f}s" {LOOP}/>
  <animate attributeName="opacity" values="1;.55;1" dur="1.8s" {LOOP}/>
</rect>""")
    rx, ry = W - 80, 84
    body = f"""{frame(H, stamp)}
<text x="54" y="92" class="s" font-size="36" font-weight="800" fill="{p['text']}">Profile Signal</text>
<text x="56" y="124" class="m" font-size="18" fill="{p['light']}">Live GitHub stats · refreshed daily</text>
<text x="{rx - 30}" y="{ry + 6}" text-anchor="end" class="m" font-size="15" letter-spacing="2" fill="{p['light']}">LIVE
  <animate attributeName="opacity" values="1;.25;1" dur="1.4s" {LOOP}/></text>
<circle cx="{rx}" cy="{ry}" r="8" stroke="{p['bright']}" stroke-width="3">
  <animate attributeName="r" values="8;34" dur="2s" {LOOP}/><animate attributeName="opacity" values="1;0" dur="2s" {LOOP}/></circle>
<circle cx="{rx}" cy="{ry}" r="8" stroke="{p['light']}" stroke-width="2">
  <animate attributeName="r" values="8;34" dur="2s" begin="1s" {LOOP}/><animate attributeName="opacity" values="1;0" dur="2s" begin="1s" {LOOP}/></circle>
<circle cx="{rx}" cy="{ry}" r="9" fill="{p['bright']}" filter="url(#glow)">
  <animate attributeName="r" values="8;11;8" dur="1.4s" {LOOP}/><animate attributeName="opacity" values="1;.5;1" dur="1.4s" {LOOP}/></circle>
{''.join(out)}"""
    return svg(H, body, f"Profile stats: {total} contributions, {repos} original repositories, {active} active days, longest streak {longest} days")


# -------------------------------------------------------------- projects ---
def card_svg(w, h, body, label):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{esc(label)}" fill="none">\n<title>{esc(label)}</title>\n'
        f'<style>.s{{font-family:{SANS}}}.m{{font-family:{MONO}}}</style>\n{body}\n</svg>\n'
    )


def motif_humanize(x, y, w, h):
    """Lines of text; a scan beam passes and the AI tells fade out."""
    p = P
    out, rows = [], [(0, .92, [(.18, .22)]), (1, .78, [(.45, .2)]), (2, .88, []), (3, .7, [(.08, .26)]), (4, .55, [])]
    for r, length, tells in rows:
        ly = y + 30 + r * 22
        out.append(f'<rect x="{x + 34}" y="{ly}" width="{(w - 68) * length:.0f}" height="8" rx="4" fill="{p["line"]}"/>')
        for start, size in tells:
            tx, tw = x + 34 + (w - 68) * start, (w - 68) * size
            f = start + size / 2
            k = f"0;{max(.01, f - .02):.2f};{f + .04:.2f};.94;1"
            out.append(f'<g><rect x="{tx:.0f}" y="{ly - 2}" width="{tw:.0f}" height="12" rx="4" fill="{p["light"]}" opacity=".35"/>'
                       f'<line x1="{tx:.0f}" y1="{ly + 4}" x2="{tx + tw:.0f}" y2="{ly + 4}" stroke="{p["light"]}" stroke-width="2"/>'
                       f'<animate attributeName="opacity" values="1;1;0;0;1" keyTimes="{k}" dur="4s" {LOOP}/></g>')
    out.append(f'<rect x="{x}" y="{y}" width="26" height="{h}" fill="url(#beam)">'
               f'<animateTransform attributeName="transform" type="translate" values="10 0;{w - 36} 0" dur="4s" {LOOP}/></rect>')
    return "".join(out)


def motif_water(x, y, w, h):
    """A water drop with ripples beside two clusters of samples."""
    p = P
    cx, cy = x + 92, y + 70
    out = [f'<path d="M{cx} {cy - 44} C {cx + 20} {cy - 16}, {cx + 32} {cy - 2}, {cx + 32} {cy + 16} A 32 32 0 0 1 {cx - 32} {cy + 16} '
           f'C {cx - 32} {cy - 2}, {cx - 20} {cy - 16}, {cx} {cy - 44} Z" fill="url(#accent)" filter="url(#glow)"/>']
    for i in range(2):
        out.append(f'<ellipse cx="{cx}" cy="{cy + 56}" rx="20" ry="5" stroke="{p["light"]}" stroke-width="1.5">'
                   f'<animate attributeName="rx" values="16;60" dur="3s" begin="{i * 1.5}s" {LOOP}/>'
                   f'<animate attributeName="ry" values="4;13" dur="3s" begin="{i * 1.5}s" {LOOP}/>'
                   f'<animate attributeName="opacity" values=".9;0" dur="3s" begin="{i * 1.5}s" {LOOP}/></ellipse>')
    rnd = random.Random(3)
    for i in range(18):
        safe = i % 2 == 0
        bx, by = (x + 210, y + 42) if safe else (x + 290, y + 104)
        dx, dy = rnd.uniform(-36, 36), rnd.uniform(-22, 22)
        out.append(f'<circle cx="{bx + dx:.0f}" cy="{by + dy:.0f}" r="{4 if safe else 3.5}" fill="{p["light"] if safe else p["bright"]}">'
                   f'<animate attributeName="opacity" values="1;.35;1" dur="{rnd.uniform(2, 4):.1f}s" {LOOP}/></circle>')
    out.append(f'<line x1="{x + 196}" y1="{y + h - 10}" x2="{x + w - 16}" y2="{y + 18}" stroke="{p["muted"]}" stroke-width="1.5" stroke-dasharray="5 6">'
               f'<animate attributeName="stroke-dashoffset" values="0;-22" dur="1.5s" {LOOP}/></line>')
    return "".join(out)


def motif_sql(x, y, w, h):
    """Three linked tables; one record row flags as at risk."""
    p = P

    def table(tx, ty, tw, name, flag=False):
        s = (f'<rect x="{tx}" y="{ty}" width="{tw}" height="62" rx="8" fill="{p["bg1"]}" stroke="{p["line"]}" stroke-width="1.5"/>'
             f'<rect x="{tx}" y="{ty}" width="{tw}" height="18" rx="8" fill="{p["primary"]}"/>'
             f'<text x="{tx + 8}" y="{ty + 13}" class="m" font-size="11" fill="{p["text"]}">{name}</text>')
        for r in range(3):
            s += f'<rect x="{tx + 8}" y="{ty + 26 + r * 11}" width="{tw - 16 - (r % 2) * 18}" height="5" rx="2.5" fill="{p["line"]}"/>'
        if flag:
            s += (f'<rect x="{tx + 4}" y="{ty + 44}" width="{tw - 8}" height="11" rx="3" fill="{p["light"]}">'
                  f'<animate attributeName="opacity" values=".1;.6;.1" dur="1.6s" {LOOP}/></rect>')
        return s
    a = table(x + 22, y + 14, 104, "students")
    b = table(x + w - 126, y + 14, 104, "courses")
    c = table(x + w / 2 - 66, y + h - 72, 132, "records", flag=True)
    links = ""
    for d_ in (f"M{x + 126} {y + 46} C {x + 160} {y + 46}, {x + w / 2 - 40} {y + 60}, {x + w / 2 - 40} {y + h - 72}",
               f"M{x + w - 126} {y + 46} C {x + w - 160} {y + 46}, {x + w / 2 + 40} {y + 60}, {x + w / 2 + 40} {y + h - 72}"):
        links += (f'<path d="{d_}" stroke="{p["bright"]}" stroke-width="2" stroke-dasharray="4 7">'
                  f'<animate attributeName="stroke-dashoffset" values="0;-22" dur="1.2s" {LOOP}/></path>')
    return links + a + b + c


def motif_nudar(x, y, w, h):
    """The Nudar mark beside the three things it covers."""
    p = P
    cx, cy = x + 92, y + h / 2
    spokes = "".join(f'<line x1="{cx}" y1="{cy - 34}" x2="{cx}" y2="{cy + 34}" stroke="{p['bright']}" stroke-width="11" stroke-linecap="round" transform="rotate({a} {cx} {cy})"/>'
                     for a in (0, 60, 120))
    out = [f'<g filter="url(#glow)">{spokes}<animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="16s" {LOOP}/></g>']
    for i, word in enumerate(("AI", "MARKETING", "DESIGN")):
        wy = y + 46 + i * 30
        out.append(f'<circle cx="{x + 186}" cy="{wy - 5}" r="4" fill="{p["light"]}">'
                   f'<animate attributeName="opacity" values="1;.2;1" dur="2.4s" begin="{i * .8:.1f}s" {LOOP}/></circle>'
                   f'<text x="{x + 200}" y="{wy}" class="m" font-size="15" letter-spacing="2.5" fill="{p["text"]}">{word}</text>')
    return "".join(out)


def motif_astro(x, y, w, h):
    """A ringed planet, an orbiting moon and twinkling stars."""
    p = P
    cx, cy = x + w / 2, y + h / 2
    rnd = random.Random(11)
    stars = "".join(f'<circle cx="{x + rnd.uniform(14, w - 14):.0f}" cy="{y + rnd.uniform(10, h - 10):.0f}" r="{rnd.uniform(.8, 2):.1f}" fill="#FFFFFF">'
                    f'<animate attributeName="opacity" values=".2;1;.2" dur="{rnd.uniform(1.5, 4):.1f}s" {LOOP}/></circle>' for _ in range(22))
    orbit = f"M{cx - 92} {cy} a 92 30 0 1 0 184 0 a 92 30 0 1 0 -184 0"
    return (stars +
            f'<path d="{orbit}" stroke="{p["light"]}" stroke-opacity=".25" stroke-width="1.5" transform="rotate(-14 {cx} {cy})"/>'
            f'<circle cx="{cx}" cy="{cy}" r="34" fill="url(#accent)" filter="url(#glow)"/>'
            f'<ellipse cx="{cx}" cy="{cy}" rx="54" ry="12" stroke="{p["light"]}" stroke-width="3" transform="rotate(-14 {cx} {cy})"/>'
            f'<circle r="6" fill="{p["text"]}"><animateMotion dur="7s" {LOOP} path="{orbit}"/></circle>'
            f'<line x1="{x + 40}" y1="{y + 20}" x2="{x + 70}" y2="{y + 32}" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" opacity="0">'
            f'<animate attributeName="opacity" values="0;0;.9;0" keyTimes="0;.8;.88;1" dur="6s" {LOOP}/>'
            f'<animateTransform attributeName="transform" type="translate" values="0 0;0 0;60 24;90 36" keyTimes="0;.8;.92;1" dur="6s" {LOOP}/></line>')


MOTIFS = {"humanize": motif_humanize, "water": motif_water, "sql": motif_sql, "nudar": motif_nudar, "astro": motif_astro}


def project_card(d, proj, i):
    """One clickable project card: animated thumbnail on top, short text below."""
    p = P
    w, h = 400, 390
    meta = proj["meta"]
    repo = next((r for r in d["repos"] if r["name"] == proj.get("repo")), None)
    if repo and repo["stars"]:
        meta += f" · ★ {compact(repo['stars'])}"
    title = wrap(proj["title"], 20, 2)
    tl = 244 + 34 * (len(title) - 1)
    desc = wrap(proj["desc"], 34, 2)
    per = 2 * (w - 4 + h - 4)
    body = f"""<defs>
<linearGradient id="panel" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p['bg1']}"/><stop offset="1" stop-color="{p['bg1b']}"/></linearGradient>
<linearGradient id="thumb" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p['bg1b']}"/><stop offset="1" stop-color="{p['bg0']}"/></linearGradient>
<linearGradient id="accent" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p['light']}"/><stop offset="1" stop-color="{p['bright']}"/></linearGradient>
<linearGradient id="beam" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{p['light']}" stop-opacity="0"/><stop offset=".5" stop-color="{p['light']}" stop-opacity=".5"/><stop offset="1" stop-color="{p['light']}" stop-opacity="0"/></linearGradient>
<linearGradient id="glass" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".22"/><stop offset=".4" stop-color="#FFFFFF" stop-opacity=".05"/><stop offset="1" stop-color="#FFFFFF" stop-opacity=".12"/></linearGradient>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
<clipPath id="tc"><rect x="16" y="16" width="{w - 32}" height="160" rx="14"/></clipPath>
</defs>
<rect x="2" y="2" width="{w - 4}" height="{h - 4}" rx="22" fill="url(#panel)" stroke="{p['line']}" stroke-width="1.5"/>
<rect x="2.75" y="2.75" width="{w - 5.5}" height="{h - 5.5}" rx="21.5" stroke="url(#glass)"/>
<rect x="2" y="2" width="{w - 4}" height="{h - 4}" rx="22" stroke="{p['light']}" stroke-width="2.5" stroke-linecap="round" stroke-dasharray="90 {per - 90}" filter="url(#glow)">
  <animate attributeName="stroke-dashoffset" values="{per};0" dur="7s" begin="{i * 1.4:.1f}s" {LOOP}/>
</rect>
<rect x="16" y="16" width="{w - 32}" height="160" rx="14" fill="url(#thumb)" stroke="{p['line']}"/>
<g clip-path="url(#tc)">{MOTIFS[proj['motif']](16, 16, w - 32, 160)}</g>
<text x="28" y="208" class="m" font-size="13" letter-spacing="2" fill="{p['light']}">◆ {esc(proj['kind'])}</text>
{''.join(f'<text x="26" y="{244 + j * 34}" class="s" font-size="29" font-weight="800" fill="{p["text"]}">{esc(t)}</text>' for j, t in enumerate(title))}
{''.join(f'<text x="28" y="{tl + 32 + j * 24}" class="s" font-size="18" fill="{p["muted"]}">{esc(t)}</text>' for j, t in enumerate(desc))}
<text x="28" y="{h - 26}" class="m" font-size="14" fill="{p['dim']}">{esc(meta)}</text>"""
    return card_svg(w, h, body, f"{proj['title']}: {proj['desc']}")


def projects(d):
    return {f"project-{pr['slug']}.svg": project_card(d, pr, i) for i, pr in enumerate(PROJECTS)}


# ----------------------------------------------------------------- visit ---
def visit(d, stamp):
    H = 220
    p = P
    pw, ph = 480, 88
    px, py = (W - pw) / 2, (H - ph) / 2
    cx, cy = px + 48, py + ph / 2
    body = f"""{frame(H, stamp, glow_dur=3)}
<defs>
<linearGradient id="shine" x1="0" y1="0" x2="1" y2="0">
  <stop offset="0" stop-color="#FFFFFF" stop-opacity="0"/><stop offset=".5" stop-color="#FFFFFF" stop-opacity=".45"/><stop offset="1" stop-color="#FFFFFF" stop-opacity="0"/>
</linearGradient>
<linearGradient id="pillfill" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p['bg2']}"/><stop offset="1" stop-color="{p['bg1b']}"/></linearGradient>
<clipPath id="pill"><rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="{ph / 2}"/></clipPath>
</defs>
<rect x="{px - 10}" y="{py - 10}" width="{pw + 20}" height="{ph + 20}" rx="{ph / 2 + 10}" stroke="{p['bright']}" stroke-width="3" filter="url(#glow)">
  <animate attributeName="opacity" values=".15;.9;.15" dur="3s" {LOOP}/>
</rect>
<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="{ph / 2}" fill="url(#pillfill)" stroke="{p['bright']}" stroke-width="2.5"/>
<g clip-path="url(#pill)">
  <rect x="{px - 160}" y="{py}" width="140" height="{ph}" fill="url(#shine)" transform="skewX(-20)">
    <animateTransform attributeName="transform" type="translate" values="0 0;{pw + 340} 0;{pw + 340} 0" keyTimes="0;.6;1" dur="3s" {LOOP} additive="sum"/>
  </rect>
</g>
{avatar_img(d, cx, cy, 28, "mini")}
<circle cx="{cx}" cy="{cy}" r="32" stroke="{p['light']}" stroke-width="2"/>
<text x="{px + 96}" y="{cy - 4}" class="s" font-size="26" font-weight="800" fill="{p['text']}">@nudarofficial</text>
<text x="{px + 96}" y="{cy + 22}" class="m" font-size="16" fill="{p['muted']}">follow on instagram</text>
<text x="{px + pw - 40}" y="{cy + 10}" text-anchor="end" class="s" font-size="32" fill="{p['light']}">→
  <animateTransform attributeName="transform" type="translate" values="0 0;8 0;0 0" dur="1.5s" {LOOP}/></text>"""
    return svg(H, body, "Follow @nudarofficial on Instagram")


# ------------------------------------------------------------------ main ---
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", help="read data from a JSON file instead of the API")
    ap.add_argument("--out", default="assets")
    a = ap.parse_args()
    if a.data:
        with open(a.data) as f:
            d = json.load(f)
    else:
        d = fetch(os.environ.get("GITHUB_TOKEN"))
    st = stats(d["calendar"])
    when = dt.datetime.strptime(d["generated_at"], "%Y-%m-%dT%H:%M:%SZ")
    stamp = "updated " + when.strftime("%d %b %Y").lstrip("0")
    os.makedirs(a.out, exist_ok=True)
    cards = {
        "header.svg": header(d, st, stamp),
        "city.svg": city(d, st, stamp),
        "signal.svg": signal(d, st, stamp),
        "visit.svg": visit(d, stamp),
        **projects(d),
    }
    for name, content in cards.items():
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as f:
            f.write(content)
    print(f"wrote {len(cards)} cards · {st[1]} contributions · {st[2]} active days")


if __name__ == "__main__":
    main()
