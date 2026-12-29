#!/usr/bin/env python3
"""Draws the animated profile SVGs from live GitHub contributions.

assets/desktop.svg  - Linux desktop: boot log, neofetch, conky widget
assets/xyrus-top.svg - htop-style dashboard: heatmap, rank, goals, penguin, achievements
assets/tmux.svg     - tmux: activity log, languages (df -h), this month's cal

Stdlib only.  python scripts/render.py [--user NAME] [--out assets] [--selftest]
Uses the GraphQL API when GITHUB_TOKEN is set (GitHub Actions), else the public calendar page.
"""
import argparse, hashlib, json, math, os, re, urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from html import escape as esc

PH = timezone(timedelta(hours=8))  # Cagayan de Oro
FONT = "'JetBrains Mono','Ubuntu Mono','DejaVu Sans Mono','Cascadia Code',Consolas,Menlo,monospace"
C = dict(bg="#1e1e2e", mantle="#181825", crust="#11111b", s0="#313244", s1="#45475a", ov="#6c7086",
         sub="#a6adc8", text="#cdd6f4", blue="#89b4fa", green="#a6e3a1", yellow="#f9e2af",
         peach="#fab387", red="#f38ba8", mauve="#cba6f7", teal="#94e2d5", sky="#89dceb")
HEAT = [C["s0"], "#2f5a3f", "#3f8a52", "#68c07a", "#a6e3a1"]
RANKS = [(0, "guest"), (10, "script kiddie"), (50, "apprentice"), (100, "hacker"), (250, "sysadmin"),
         (500, "devops wizard"), (1000, "kernel maintainer"), (2000, "root")]
LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}


# ---------------------------------------------------------------- data
def fetch_graphql(user, token):
    q = ("query($l:String!){user(login:$l){contributionsCollection{contributionCalendar"
         "{weeks{contributionDays{date contributionCount contributionLevel}}}}}}")
    req = urllib.request.Request("https://api.github.com/graphql",
                                 data=json.dumps({"query": q, "variables": {"l": user}}).encode(),
                                 headers={"Authorization": f"bearer {token}", "User-Agent": "profile-render"})
    data = json.load(urllib.request.urlopen(req, timeout=30))
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return [(date.fromisoformat(d["date"]), d["contributionCount"], LEVELS[d["contributionLevel"]])
            for w in weeks for d in w["contributionDays"]]


def fetch_html(user):
    # shortcut: scrapes the public calendar page, only for local runs; Actions use GraphQL
    req = urllib.request.Request(f"https://github.com/users/{user}/contributions",
                                 headers={"User-Agent": "profile-render"})
    page = urllib.request.urlopen(req, timeout=30).read().decode()
    tips = dict(re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]*)</tool-tip>', page))
    days = []
    for td in re.findall(r"<td[^>]*data-date[^>]*>", page):
        a = lambda k: re.search(k + r'="([^"]+)"', td).group(1)
        tip = tips.get(a("id"), "No")
        days.append((date.fromisoformat(a("data-date")), 0 if tip.startswith("No") else int(tip.split()[0]),
                     int(a("data-level"))))
    if not days:
        raise RuntimeError("calendar page had no days; GitHub changed its HTML")
    return sorted(days)


def stats(days, today):
    days = sorted(d for d in days if d[0] <= today)
    by = {d: c for d, c, _ in days}
    t = by.get(today, 0)
    cur, d = 0, today if t else today - timedelta(1)  # no commit yet today doesn't break the streak
    while by.get(d, 0) > 0:
        cur, d = cur + 1, d - timedelta(1)
    best = run = 0
    for _, c, _ in days:
        run = run + 1 if c else 0
        best = max(best, run)
    win = lambda n: sum(by.get(today - timedelta(i), 0) for i in range(n))
    sunday = today - timedelta((today.weekday() + 1) % 7)
    total = sum(by.values())
    i = max(i for i, (th, _) in enumerate(RANKS) if total >= th)
    return dict(days=days, today=t, total=total, cur=cur, best=best,
                week=sum(c for d, c in by.items() if d >= sunday),
                month=sum(c for d, c in by.items() if (d.year, d.month) == (today.year, today.month)),
                active=sum(1 for c in by.values() if c), l7=win(7) / 7, l30=win(30) / 30, l365=win(365) / 365,
                last30=[by.get(today - timedelta(29 - i), 0) for i in range(30)],
                lvl=i, rank=RANKS[i][1], lo=RANKS[i][0],
                nxt=RANKS[i + 1] if i + 1 < len(RANKS) else None,
                goal_w=max(5, math.ceil(win(30) / 30 * 7 * 1.2)), goal_m=max(20, math.ceil(win(30) * 1.2)))


# ---------------------------------------------------------------- svg helpers
def dl(s):
    return f'style="animation-delay:{s:.2f}s"'


BASE_CSS = f"""
text{{font-family:{FONT};fill:{C['text']};white-space:pre;font-size:15px}}
.b{{font-weight:700}} .dim{{fill:{C['ov']}}} .sub{{fill:{C['sub']}}}
.g{{fill:{C['green']}}} .bl{{fill:{C['blue']}}} .y{{fill:{C['yellow']}}} .pe{{fill:{C['peach']}}}
.r{{fill:{C['red']}}} .m{{fill:{C['mauve']}}} .t{{fill:{C['teal']}}} .sk{{fill:{C['sky']}}}
.ttl{{font-size:13px;fill:{C['sub']};font-weight:700}}
.a{{opacity:0;animation:in .35s ease-out forwards}}
@keyframes in{{from{{opacity:0;transform:translateY(5px)}}to{{opacity:1;transform:none}}}}
.ty{{fill-opacity:0;animation:ty .01s forwards}}
@keyframes ty{{to{{fill-opacity:1}}}}
.blink{{animation:blink 1.06s steps(1) infinite}}
@keyframes blink{{50%{{opacity:0}}}}
"""
REDUCED = "@media (prefers-reduced-motion:reduce){*{animation:none!important}.a,.seg{opacity:1}.ty{fill-opacity:1}.bar{transform:none}.boot{display:none}}"


def shadow_filter():
    return ('<filter id="sh" x="-8%" y="-8%" width="116%" height="124%">'
            '<feDropShadow dx="0" dy="14" stdDeviation="16" flood-color="#000" flood-opacity=".55"/></filter>')


def window(x, y, w, h, title):
    bx = x + w - 22
    btn = lambda cx, icon: (f'<circle cx="{cx}" cy="{y + 20}" r="10" fill="{C["s0"]}"/>' + icon)
    return f"""
<g filter="url(#sh)"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{C['bg']}" fill-opacity=".97"/></g>
<path d="M{x} {y + 12}a12 12 0 0 1 12-12h{w - 24}a12 12 0 0 1 12 12v28h{-w}z" fill="{C['mantle']}"/>
<line x1="{x}" y1="{y + 40}" x2="{x + w}" y2="{y + 40}" stroke="{C['crust']}"/>
<rect x="{x + 12}" y="{y + 9}" width="30" height="22" rx="6" fill="{C['s0']}"/>
<text x="{x + 27}" y="{y + 25}" text-anchor="middle" style="font-size:11px" class="b sub">&gt;_</text>
<text x="{x + w / 2}" y="{y + 25}" text-anchor="middle" class="ttl">{esc(title)}</text>
{btn(bx - 64, f'<line x1="{bx - 68}" y1="{y + 21}" x2="{bx - 60}" y2="{y + 21}" stroke="{C["text"]}" stroke-width="1.6"/>')}
{btn(bx - 32, f'<rect x="{bx - 36}" y="{y + 16}" width="8" height="8" fill="none" stroke="{C["text"]}" stroke-width="1.4"/>')}
{btn(bx, f'<path d="M{bx - 4} {y + 16}l8 8m0-8l-8 8" stroke="{C["text"]}" stroke-width="1.6"/>')}
<rect x="{x + .5}" y="{y + .5}" width="{w - 1}" height="{h - 1}" rx="12" fill="none" stroke="#ffffff" stroke-opacity=".07"/>"""


def prompt(x, y, delay, cmd, cmd_delay, step=0.055):
    """user@host:~$ then cmd typed one char at a time. Returns (svg, time typing ends)."""
    chars = "".join(f'<tspan class="ty" {dl(cmd_delay + i * step)}>{esc(ch)}</tspan>' for i, ch in enumerate(cmd))
    return (f'<text x="{x}" y="{y}" class="a" {dl(delay)}><tspan class="g b">xyrus@ustp</tspan>'
            f'<tspan class="sub">:</tspan><tspan class="bl b">~</tspan><tspan class="sub">$ </tspan>{chars}</text>',
            cmd_delay + len(cmd) * step)


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


# ---------------------------------------------------------------- desktop.svg
MUG = [r"     ( (  ( (",
       r"      ) )  ) )",
       r"     ( (  ( (",
       r"   .___________.",
       r"   |           |__",
       r"   |  { M L }  |  \ ",
       r"   |           |  |",
       r"   |  ~ ~ ~ ~  |__/",
       r"   |           |",
       r"   \___________/",
       r"  `-------------'"]
MUG_COL = ["sub", "sub", "sub", "pe", "pe", "pe", "r", "r", "m", "m", "bl"]


def desktop(s, now):
    W, H = 1200, 600
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
           f'aria-label="Linux desktop: a terminal boots XyrusOS and runs neofetch for Xyrus Vincent Dominguez, '
           f'ML engineer, full-stack developer, educator and researcher. {s["total"]} contributions this year, '
           f'{s["cur"]}-day streak.">']
    css = BASE_CSS + f"""
.boot{{animation:out .35s 3.5s forwards}}
@keyframes out{{to{{opacity:0}}}}
.bar{{transform-box:fill-box;transform-origin:50% 100%;transform:scaleY(0);animation:grow .5s cubic-bezier(.2,.9,.3,1.2) forwards}}
@keyframes grow{{to{{transform:scaleY(1)}}}}
.flame{{transform-box:fill-box;transform-origin:50% 100%;animation:flick .9s ease-in-out infinite alternate}}
@keyframes flick{{from{{transform:scale(1,1)}}to{{transform:scale(.92,1.1)}}}}
.steam{{animation:steam 3s ease-in-out infinite}}
@keyframes steam{{0%,100%{{opacity:.35}}50%{{opacity:1}}}}
.lbl{{font-size:12.5px;letter-spacing:2px;fill:{C['ov']};font-weight:700}}
""" + REDUCED
    out.append(f"<defs>{shadow_filter()}"
               f'<linearGradient id="wp" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0f0f1a"/>'
               f'<stop offset=".55" stop-color="#1c1a36"/><stop offset="1" stop-color="#352454"/></linearGradient>'
               f'<radialGradient id="glow1"><stop offset="0" stop-color="{C["mauve"]}" stop-opacity=".35"/>'
               f'<stop offset="1" stop-color="{C["mauve"]}" stop-opacity="0"/></radialGradient>'
               f'<radialGradient id="glow2"><stop offset="0" stop-color="{C["blue"]}" stop-opacity=".25"/>'
               f'<stop offset="1" stop-color="{C["blue"]}" stop-opacity="0"/></radialGradient>'
               f"</defs><style>{css}</style>")
    # wallpaper + soft hills
    out.append(f'<rect width="{W}" height="{H}" rx="14" fill="url(#wp)"/>'
               f'<circle cx="1040" cy="130" r="330" fill="url(#glow1)"/><circle cx="120" cy="560" r="300" fill="url(#glow2)"/>'
               f'<path d="M0 520 Q200 450 420 505 T860 480 T1200 470 V600 H0z" fill="#ffffff" fill-opacity=".03"/>'
               f'<path d="M0 560 Q260 500 520 548 T1200 520 V600 H0z" fill="#ffffff" fill-opacity=".035"/>')
    # top panel
    out.append(f'<rect width="{W}" height="28" fill="#0a0a12" fill-opacity=".92"/>'
               f'<text x="16" y="19" style="font-size:13px" class="b">Activities</text>'
               f'<text x="{W / 2}" y="19" text-anchor="middle" style="font-size:13px" class="b">{now:%a %b %d}</text>'
               f'<g transform="translate(1060 9)" fill="none" stroke="{C["text"]}" stroke-width="1.5">'
               f'<path d="M0 6a9 9 0 0 1 12 0M2.5 8.5a5 5 0 0 1 7 0"/><circle cx="6" cy="11" r="1" fill="{C["text"]}"/>'
               f'<path d="M24 5h3l4-3v12l-4-3h-3z" fill="{C["text"]}" stroke="none"/><path d="M34 4q2 4 0 8"/>'
               f'<rect x="48" y="2" width="22" height="11" rx="2.5"/><rect x="50.5" y="4.5" width="15" height="6" rx="1" '
               f'fill="{C["green"]}" stroke="none"/><path d="M71 6v3"/></g>'
               f'<text x="1184" y="19" text-anchor="end" style="font-size:13px" class="b">{now:%H:%M}</text>')

    # terminal window
    X, Y, WW, WH = 28, 48, 852, 528
    out.append(window(X, Y, WW, WH, "xyrus@ustp: ~"))
    tx, y0, lh = X + 24, Y + 66, 22

    boot = [("OK", "Started ", "coffee.service", " - Caffeine Daemon."),
            ("OK", "Mounted ", "/home/xyrus/ideas", "."),
            ("OK", "Started ", "cuda.service", " - Warming up the GPUs."),
            ("OK", "Reached target ", "machine-learning.target", "."),
            ("OK", "Started ", "full-stack.socket", " - Web, API & Database Stack."),
            ("OK", "Started ", "iot-sensors.service", " - Listening to the physical world."),
            ("OK", "Started ", "teach.service", " - Knowledge Sharing Daemon."),
            ("WARN", "", "sleep.service", ": unit not found, skipping."),
            ("OK", "Reached target ", "graphical.target", " - Graphical Interface.")]
    g = ['<g class="boot">']
    for i, (st, a, unit, b) in enumerate(boot):
        tag = (f'[<tspan class="g">  OK  </tspan>]' if st == "OK" else f'[<tspan class="y"> WARN </tspan>]')
        g.append(f'<text x="{tx}" y="{y0 + i * lh}" class="a" {dl(.15 + i * .2)}>{tag} {esc(a)}'
                 f'<tspan class="b">{esc(unit)}</tspan>{esc(b)}</text>')
    yb = y0 + len(boot) * lh + lh
    g.append(f'<text x="{tx}" y="{yb}" class="a sub" {dl(2.1)}>XyrusOS 26.12 ustp tty1</text>')
    login = "".join(f'<tspan class="ty" {dl(2.5 + i * .06)}>{c}</tspan>' for i, c in enumerate("xyrus"))
    g.append(f'<text x="{tx}" y="{yb + 2 * lh}" class="a" {dl(2.35)}>ustp login: {login}</text>')
    pw = "".join(f'<tspan class="ty" {dl(2.95 + i * .05)}>*</tspan>' for i in range(8))
    g.append(f'<text x="{tx}" y="{yb + 3 * lh}" class="a" {dl(2.85)}>Password: {pw}</text></g>')
    out += g

    p, t_end = prompt(tx, y0, 3.9, "neofetch", 4.1)
    out.append(p)
    ny, nx, t0 = y0 + 32, tx + 214, t_end + .25
    for i, (line, col) in enumerate(zip(MUG, MUG_COL)):
        cls = f"{col} b steam" if i < 3 else f"{col} b"
        out.append(f'<g class="a" {dl(t0 + i * .05)}><text x="{tx}" y="{ny + i * lh}" class="{cls}">{esc(line)}</text></g>')
    k = lambda key: f'<tspan class="bl b">{key}</tspan><tspan class="sub">: </tspan>'
    info = [f'<tspan class="g b">xyrus</tspan><tspan class="sub">@</tspan><tspan class="g b">ustp</tspan>',
            '<tspan class="dim">----------</tspan>',
            k("OS") + 'XyrusOS 26.12 "Caffeinated" x86_64',
            k("Host") + "USTP · Master in Information Technology",
            k("Kernel") + "6.12.0-machine-learning",
            k("Uptime") + f"{plural(s['active'], 'active day')} in the last year",
            k("Load") + f"{s['l7']:.2f} {s['l30']:.2f} {s['l365']:.2f} <tspan class='dim'>(commits/day 7d 30d 1y)</tspan>",
            k("Packages") + "pytorch, tensorflow, opencv, flutter, next.js",
            k("Shell") + "zsh 5.9 + coffee",
            k("Roles") + "ML Engineer, Full-Stack Dev, Educator, Researcher",
            k("Focus") + "computer vision, edge AI, web systems, IoT",
            k("Commits") + f"<tspan class='g b'>{s['total']}</tspan> this year · streak "
                           f"<tspan class='pe b'>{s['cur']}d</tspan> <tspan class='dim'>(best {s['best']}d)</tspan>",
            k("Locale") + "en_PH.UTF-8 (Cagayan de Oro)"]
    for i, line in enumerate(info):
        out.append(f'<text x="{nx}" y="{ny + i * lh}" class="a" {dl(t0 + .1 + i * .06)}>{line}</text>')
    by = ny + len(info) * lh - 8
    pal = [C[c] for c in ("crust", "red", "green", "yellow", "blue", "mauve", "teal", "text")]
    pal2 = [C[c] for c in ("s1", "peach", "green", "yellow", "sky", "mauve", "teal", "sub")]
    for i, (c1, c2) in enumerate(zip(pal, pal2)):
        d = dl(t0 + .9 + i * .04)
        out.append(f'<rect x="{nx + i * 28}" y="{by}" width="28" height="14" fill="{c1}" class="a" {d}/>'
                   f'<rect x="{nx + i * 28}" y="{by + 14}" width="28" height="14" fill="{c2}" class="a" {d}/>')
    # final prompt: a commit, to nudge the next one
    fy = by + 62
    msg = 'git commit -m "one more push"'
    p, t2 = prompt(tx, fy, t0 + 1.4, msg, t0 + 1.8, .045)
    out.append(p)
    sha = hashlib.sha1(str(now.date()).encode()).hexdigest()[:7]
    out.append(f'<text x="{tx}" y="{fy + lh}" class="a sub" {dl(t2 + .3)}>[main <tspan class="y">{sha}</tspan>] '
               f'one more push · 1 file changed, ∞ insertions(+)</text>')
    p, _ = prompt(tx, fy + 2 * lh, t2 + .6, "", 0)
    out.append(p.replace("</text>", f'<tspan class="g blink">█</tspan></text>'))

    # conky widget on the wallpaper
    cx = 912
    lab = lambda y, t: f'<text x="{cx}" y="{y}" class="lbl">{t}</text>'
    out.append(f'<g class="a" {dl(.4)}>' + lab(82, "CONKY · LIVE") +
               f'<line x1="{cx}" y1="92" x2="1172" y2="92" stroke="{C["text"]}" stroke-opacity=".15"/>' +
               lab(124, "COMMITS TODAY") +
               f'<text x="{cx}" y="178" style="font-size:52px" class="{"g" if s["today"] else "r"}">{s["today"]}</text>' +
               lab(214, "CURRENT STREAK") +
               f'<text x="{cx}" y="268" style="font-size:52px" class="pe">{s["cur"]}<tspan style="font-size:16px" '
               f'class="sub"> {"day" if s["cur"] == 1 else "days"}</tspan></text>' +
               f'<path class="flame" d="M1140 268c-16 0-24-12-20-26 3-10 10-14 10-24 8 6 12 13 11 21 3-2 5-5 5-9 7 7 '
               f'12 15 12 22 0 9-7 16-18 16z" fill="{C["peach"] if s["cur"] else C["s1"]}"/>'
               f'<path class="flame" d="M1141 266c-6 0-10-5-8-11 1-4 5-6 5-10 4 3 7 7 6 11 2-1 3-3 3-5 3 3 5 7 5 9 0 4-4 6-11 6z" '
               f'fill="{C["yellow"] if s["cur"] else C["ov"]}"/>' +
               lab(306, "LAST 30 DAYS") + "</g>")
    mx = max(s["last30"]) or 1
    for i, v in enumerate(s["last30"]):
        h = max(3, 64 * v / mx)
        col = C["green"] if v else C["s1"]
        if i == 29:
            col = C["peach"] if v else C["red"]
        out.append(f'<rect x="{cx + i * 8.6}" y="{384 - h}" width="6.2" height="{h:.1f}" rx="1.5" fill="{col}" '
                   f'class="bar" {dl(.8 + i * .045)}/>')
    if s["today"]:
        m1, m2 = f"{plural(s['today'], 'contribution')} today.", "nice. ship another one?"
    elif s["cur"]:
        m1, m2 = "nothing pushed yet today.", f"your {s['cur']}-day streak is on the line."
    else:
        m1, m2 = "fresh start today.", "one small commit starts a streak."
    out.append(f'<g class="a" {dl(2.4)}>'
               f'<text x="{cx}" y="416" class="sub" style="font-size:14.5px">week <tspan class="bl b">{s["week"]}</tspan>'
               f'   month <tspan class="m b">{s["month"]}</tspan>   best <tspan class="pe b">{s["best"]}d</tspan></text>'
               f'<text x="{cx}" y="452" style="font-size:14.5px">{esc(m1)}</text>'
               f'<text x="{cx}" y="472" style="font-size:14.5px" class="sub">{esc(m2)}</text></g>')
    out.append("</svg>")
    return "\n".join(out)


# ---------------------------------------------------------------- xyrus-top.svg
PENGUIN = ["....kkkkkk....",
           "...kkkkkkkk...",
           "..kkkkkkkkkk..",
           "..kkwwkkwwkk..",
           "..kkwwkkwwkk..",
           "..kkkkookkkk..",
           ".kkkkooookkkk.",
           ".kkkwwwwwwkkk.",
           "kkkwwwwwwwwkkk",
           "kkwwwwwwwwwwkk",
           "kkwwwwwwwwwwkk",
           ".kwwwwwwwwwwk.",
           ".kkwwwwwwwwkk.",
           "..kkwwwwwwkk..",
           "...kkkkkkkk...",
           "..ooo....ooo.."]


def penguin(x, y, px, mood, hat):
    col = dict(k=C["crust"], w="#f5f5f7", o=C["peach"])
    r = [f'<rect x="{x + c * px}" y="{y + rw * px}" width="{px}" height="{px}" fill="{col[ch]}"/>'
         for rw, line in enumerate(PENGUIN) for c, ch in enumerate(line) if ch != "."]
    dot = lambda c, rw, f: f'<rect x="{x + c * px}" y="{y + rw * px}" width="{px}" height="{px}" fill="{f}"/>'
    if mood == "sleepy":
        r += [f'<rect x="{x + c * px}" y="{y + 4 * px + px * .55}" width="{2 * px}" height="{px * .3}" fill="{C["crust"]}"/>'
              for c in (4, 8)]
    else:
        r += [dot(5, 4, C["crust"]), dot(8, 4, C["crust"]), dot(3, 6, C["red"]), dot(10, 6, C["red"])]
    if hat:  # streak of 7+ earns a party hat
        r.append(f'<path d="M{x + 7 * px} {y - 5 * px}L{x + 4 * px} {y + px * .5}H{x + 10 * px}z" fill="{C["mauve"]}"/>'
                 f'<circle cx="{x + 7 * px}" cy="{y - 5 * px}" r="{px * .8}" fill="{C["yellow"]}"/>')
    return "".join(r)


def xyrus_top(s, now):
    W, H = 1200, 690
    X, Y, WW, WH = 20, 12, 1160, 662
    L = X + 28
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
           f'aria-label="xyrus-top: {s["total"]} contributions in the last year, rank {s["rank"]}, '
           f'current streak {s["cur"]} days, best {s["best"]} days, {s["today"]} today.">']
    css = BASE_CSS + f"""
.seg{{opacity:0;animation:in .05s forwards}}
.cell{{transform-box:fill-box;transform-origin:center;animation:pop .35s cubic-bezier(.3,1.6,.5,1) backwards}}
@keyframes pop{{from{{opacity:0;transform:scale(.2)}}}}
.scan{{animation:scan 9s .5s linear infinite;opacity:0}}
@keyframes scan{{0%{{opacity:1;transform:translateX(0)}}18%{{opacity:1;transform:translateX(905px)}}18.5%,100%{{opacity:0;transform:translateX(905px)}}}}
.cell.on{{animation:pop .35s cubic-bezier(.3,1.6,.5,1) backwards,flash 9s ease-out infinite}}
@keyframes flash{{0%,7%,100%{{transform:scale(1)}}2%{{transform:scale(1.5)}}}}
.pulse{{transform-box:fill-box;transform-origin:center;animation:pulse 1.4s 2.3s ease-in-out infinite}}
@keyframes pulse{{0%,100%{{transform:scale(1);opacity:1}}50%{{transform:scale(1.6);opacity:.25}}}}
.sel{{animation:sel 10s steps(1) infinite}}
@keyframes sel{{0%{{transform:translateY(0)}}20%{{transform:translateY(19px)}}40%{{transform:translateY(38px)}}60%{{transform:translateY(57px)}}80%{{transform:translateY(76px)}}}}
.bounce{{animation:bounce .9s ease-in-out infinite}}
@keyframes bounce{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY(-8px)}}}}
.zz{{animation:zz 2.6s ease-in infinite;opacity:0}}
@keyframes zz{{0%{{opacity:0;transform:translate(0,0)}}30%{{opacity:1}}100%{{opacity:0;transform:translate(16px,-26px)}}}}
.shine{{animation:shine 3.5s 2.5s ease-in-out infinite;transform:translateX(-240px)}}
@keyframes shine{{0%{{transform:translateX(-240px)}}40%,100%{{transform:translateX(240px)}}}}
.hd{{font-size:12.5px;font-weight:700;fill:{C['crust']}}}
.pt{{font-size:12.5px}} .sp{{font-size:14px}}
""" + REDUCED
    out.append(f'<defs>{shadow_filter()}<linearGradient id="sg" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
               f'<stop offset=".5" stop-color="#fff" stop-opacity=".18"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>'
               f'</linearGradient><linearGradient id="scg" x1="0" x2="1"><stop offset="0" stop-color="{C["green"]}" stop-opacity="0"/>'
               f'<stop offset="1" stop-color="{C["green"]}" stop-opacity=".9"/></linearGradient></defs><style>{css}</style>')
    out.append(window(X, Y, WW, WH, "xyrus@ustp: ~ — xyrus-top"))

    # meters, htop style
    def meter(y, label, cls, frac, val, color, delay):
        n, sx = 46, L + 46
        on = round(min(frac, 1) * n)
        segs = "".join(f'<rect x="{sx + i * 8}" y="{y - 11}" width="6" height="13" rx="1" fill="{color}" class="seg" '
                       f'{dl(delay + i * .018)}/>' for i in range(on))
        empty = "".join(f'<rect x="{sx + i * 8}" y="{y - 11}" width="6" height="13" rx="1" fill="{C["s0"]}"/>' for i in range(n))
        star = ' <tspan class="y">★ goal!</tspan>' if frac >= 1 else ""
        return (f'<text x="{L}" y="{y}" class="{cls} b">{label}</text><text x="{sx - 12}" y="{y}" class="b">[</text>'
                f'{empty}{segs}<text x="{sx + n * 8 + 2}" y="{y}" class="b">]</text>'
                f'<text x="{sx + n * 8 + 18}" y="{y}" class="sub">{val}{star}</text>')
    nx = s["nxt"]
    xp = (s["total"] - s["lo"]) / (nx[0] - s["lo"]) if nx else 1
    my = Y + 72
    out.append(meter(my, "XP", "t", xp, f"{s['total']}/{nx[0]}" if nx else f"{s['total']} max", C["teal"], .3))
    out.append(meter(my + 24, "Wk", "bl", s["week"] / s["goal_w"], f"{s['week']}/{s['goal_w']}", C["blue"], .5))
    out.append(meter(my + 48, "Mo", "m", s["month"] / s["goal_m"], f"{s['month']}/{s['goal_m']}", C["mauve"], .7))
    rx = L + 640
    nxt_line = (f'<tspan class="sub">Next: </tspan><tspan class="b">{nx[1]}</tspan><tspan class="sub"> in </tspan>'
                f'<tspan class="pe b">{plural(nx[0] - s["total"], "commit")}</tspan>') if nx else '<tspan class="y b">max rank. respect.</tspan>'
    for i, line in enumerate([
            f'<tspan class="sub">Rank: </tspan><tspan class="g b">{s["rank"]}</tspan><tspan class="dim"> (lvl {s["lvl"]}/{len(RANKS) - 1})</tspan>',
            nxt_line,
            f'<tspan class="sub">Tasks: </tspan><tspan class="b">{s["total"]}</tspan><tspan class="sub"> commits, </tspan>'
            f'<tspan class="b">{s["active"]}</tspan><tspan class="sub"> active days</tspan>',
            f'<tspan class="sub">Streak: </tspan><tspan class="pe b">{s["cur"]}d</tspan><tspan class="sub"> current, </tspan>'
            f'<tspan class="b">{s["best"]}d</tspan><tspan class="sub"> best</tspan>']):
        out.append(f'<text x="{rx}" y="{my - 4 + i * 20}" class="a" {dl(.3 + i * .12)}>{line}</text>')

    # contribution heatmap
    days = s["days"]
    start = days[0][0] - timedelta((days[0][0].weekday() + 1) % 7)
    hx, hy, st = L + 44, Y + 196, 17
    out.append(f'<text x="{L}" y="{Y + 168}" class="dim b" style="font-size:13.5px">$ git log --since="1 year ago" | heatmap</text>')
    for r, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        out.append(f'<text x="{L}" y="{hy + r * st + 11}" class="dim" style="font-size:13px">{name}</text>')
    seen = set()
    for d, c, lv in days:
        col, row = (d - start).days // 7, (d.weekday() + 1) % 7
        if d.day <= 7 and row == 0 and (d.year, d.month) not in seen and col < 52:
            seen.add((d.year, d.month))
            out.append(f'<text x="{hx + col * st}" y="{hy - 8}" class="dim" style="font-size:13px">{d:%b}</text>')
        pop = .55 + col * .03
        anim = (f'class="cell on" style="animation-delay:{pop:.2f}s,{.5 + 1.62 * (col * st + 40) / 945:.2f}s"' if c
                else f'class="cell" {dl(pop)}')  # flash lands when the scan line passes this column
        out.append(f'<rect x="{hx + col * st}" y="{hy + row * st}" width="14" height="14" rx="3" fill="{HEAT[lv]}" '
                   f'{anim}><title>{plural(c, "contribution")} on {d:%b %d}</title></rect>')
        if d == days[-1][0]:
            tx, ty = hx + col * st, hy + row * st
    pc = C["peach"] if s["today"] else C["red"]
    out.append(f'<rect x="{tx - 2}" y="{ty - 2}" width="18" height="18" rx="4" fill="none" stroke="{pc}" stroke-width="2" class="pulse"/>')
    out.append(f'<rect x="{hx - 40}" y="{hy - 4}" width="40" height="{7 * st + 6}" fill="url(#scg)" class="scan"/>')
    ly = hy + 7 * st + 22
    out.append(f'<text x="{L}" y="{ly}" class="dim" style="font-size:13px">less</text>' +
               "".join(f'<rect x="{L + 38 + i * 17}" y="{ly - 11}" width="14" height="14" rx="3" fill="{c}"/>' for i, c in enumerate(HEAT)) +
               f'<text x="{L + 130}" y="{ly}" class="dim" style="font-size:13px">more</text>')
    today_msg = (f'<tspan class="g b">● {plural(s["today"], "contribution")} today</tspan>' if s["today"]
                 else f'<tspan class="r b">● 0 today</tspan><tspan class="sub"> — the square is waiting for you</tspan>')
    out.append(f'<text x="{hx + 52 * st + 14}" y="{ly}" text-anchor="end" class="a" {dl(2.3)}>{today_msg}</text>')

    # process table: what this machine runs, in general terms
    py = ly + 40
    out.append(f'<rect x="{L}" y="{py - 14}" width="660" height="19" fill="{C["green"]}"/>'
               f'<text x="{L + 4}" y="{py}" class="hd">  PID USER   PRI  NI  %CPU %MEM   TIME+  Command</text>')
    procs = [("1337", "20", "  0", "98.7", "12.4", " 4:20.69", "python train.py --task vision --edge"),
             ("2048", "20", "  0", "76.3", " 8.1", " 2:31.07", "next build && flask run --api"),
             ("4040", "20", "  0", "61.9", " 6.6", " 1:58.12", "mqtt-sub sensors/# --dashboard"),
             ("8080", "20", "  0", "55.5", " 4.2", " 1:12.30", "teach --class programming --patience=inf"),
             ("9999", "20", "-20", "99.9", " 0.1", "    inf ", "coffee --refill --forever")]
    out.append(f'<rect x="{L}" y="{py + 6}" width="660" height="19" fill="{C["s1"]}" class="sel"/>')
    for i, (pid, pri, ni, cpu, mem, tm, cmd) in enumerate(procs):
        yy = py + 20 + i * 19
        out.append(f'<text x="{L + 4}" y="{yy}" class="pt a" {dl(1.2 + i * .1)}>  {pid} <tspan class="bl">xyrus</tspan>   {pri} {ni}  '
                   f'<tspan class="{"r" if float(cpu) > 90 else "g"}">{cpu}</tspan> {mem} {tm}  <tspan class="b">{esc(cmd)}</tspan></text>')

    # pet penguin
    px0, py0 = L + 690, py - 18
    mood = "happy" if s["today"] else "sleepy"
    out.append(f'<rect x="{px0}" y="{py0}" width="{X + WW - 28 - px0}" height="132" rx="12" fill="{C["s0"]}" fill-opacity=".55"/>')
    gx, gy = px0 + 22, py0 + 22
    out.append(f'<g class="{"bounce" if mood == "happy" else ""}">{penguin(gx, gy, 5.5, mood, s["cur"] >= 7)}</g>')
    if mood == "sleepy":
        out += [f'<text x="{gx + 72}" y="{gy + 10}" class="zz sub b" style="font-size:{14 + 3 * i}px;animation-delay:{i * .8}s">z</text>'
                for i in range(3)]
    if s["today"]:
        lines = [f"{plural(s['today'], 'contribution')} today!", f"streak: {plural(s['cur'], 'day')}.", "*happy penguin noises*"]
    elif s["cur"]:
        lines = ["no commits yet today...", f"your {s['cur']}-day streak ends", "at midnight. push something?"]
    else:
        lines = ["zZz... no commits today.", "one push wakes me up.", "even a typo fix counts."]
    bx = gx + 132
    out.append(f'<text x="{bx}" y="{gy + 4}" class="dim b" style="font-size:13px">tux-ish@pet:~$ cat mood</text>')
    for i, t in enumerate(lines):
        out.append(f'<text x="{bx}" y="{gy + 30 + i * 20}" class="a sp {"g" if i == 0 and s["today"] else ""}" '
                   f'{dl(2.6 + i * .25)}>{esc(t)}</text>')

    # achievements
    ay = py + 140
    out.append(f'<text x="{L}" y="{ay}" class="dim b" style="font-size:13.5px">$ ls ~/.achievements</text>')
    ach = [("&gt;_", "hello world", "1st commit / yr", s["total"], 1),
           ("7d", "week warrior", "7-day streak", s["best"], 7),
           ("100", "centurion", "100 commits / yr", s["total"], 100),
           ("30d", "marathon", "30-day streak", s["best"], 30),
           ("500", "500 club", "500 commits / yr", s["total"], 500),
           ("1K", "kernel hacker", "1000 commits / yr", s["total"], 1000)]
    cw, gap = 172, 12
    for i, (ico, name, desc, v, goal) in enumerate(ach):
        x, y, ok = L + i * (cw + gap), ay + 14, v >= goal
        acc = C["green"] if ok else C["s1"]
        fr = min(v / goal, 1)
        out.append(f'<g class="a" {dl(3 + i * .12)}><clipPath id="c{i}"><rect x="{x}" y="{y}" width="{cw}" height="74" rx="10"/></clipPath>'
                   f'<rect x="{x}" y="{y}" width="{cw}" height="74" rx="10" fill="{C["green"] if ok else C["s0"]}" '
                   f'fill-opacity="{.12 if ok else .45}" stroke="{acc}" stroke-width="1.5"/>'
                   f'<text x="{x + 14}" y="{y + 30}" class="b {"g" if ok else "dim"}" style="font-size:20px">{ico}</text>'
                   f'<text x="{x + cw - 12}" y="{y + 22}" text-anchor="end" class="{"g" if ok else "dim"}" style="font-size:13px">'
                   f'{"unlocked" if ok else "locked"}</text>'
                   f'<text x="{x + 14}" y="{y + 50}" class="b" style="font-size:14px">{name}</text>'
                   f'<rect x="{x + 14}" y="{y + 58}" width="{cw - 92}" height="6" rx="3" fill="{C["s1"]}"/>'
                   f'<rect x="{x + 14}" y="{y + 58}" width="{(cw - 92) * fr:.1f}" height="6" rx="3" fill="{C["green"] if ok else C["peach"]}"/>'
                   f'<text x="{x + cw - 12}" y="{y + 65}" text-anchor="end" class="sub" style="font-size:12px">{min(v, goal)}/{goal}</text>'
                   + (f'<g clip-path="url(#c{i})"><rect x="{x}" y="{y}" width="{cw}" height="74" fill="url(#sg)" class="shine"/></g>' if ok else "")
                   + f'<title>{name}: {desc}</title></g>')

    # htop footer
    fy = Y + WH - 22
    keys = [("F1", "Help"), ("F2", "Commit"), ("F3", "Push"), ("F4", "Learn"), ("F5", "Teach"),
            ("F6", "Coffee"), ("F7", "Sleep"), ("F10", "Quit")]
    fx = L
    for k, v in keys:
        out.append(f'<text x="{fx}" y="{fy}" class="b" style="font-size:12.5px">{k}</text>')
        fx += len(k) * 7.6 + 2
        strike = 'style="text-decoration:line-through"' if v == "Sleep" else ""
        out.append(f'<rect x="{fx}" y="{fy - 12}" width="58" height="16" fill="{C["s1"] if v == "Sleep" else C["teal"]}"/>'
                   f'<text x="{fx + 3}" y="{fy}" class="hd" {strike}>{v}</text>')
        fx += 66
    out.append(f'<text x="{X + WW - 28}" y="{fy}" text-anchor="end" class="dim" style="font-size:13px">synced {now:%b %d %H:%M} PHT</text>')
    out.append("</svg>")
    return "\n".join(out)


# ---------------------------------------------------------------- tmux.svg
def fetch_languages(user, token):
    h = {"User-Agent": "profile-render", "Accept": "application/vnd.github+json"}
    if token:
        h["Authorization"] = f"bearer {token}"
    get = lambda u: json.load(urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=30))
    tot = {}
    for r in get(f"https://api.github.com/users/{user}/repos?per_page=100&type=owner&sort=pushed")[:40]:
        if not r["fork"]:
            for k, v in get(r["languages_url"]).items():
                tot[k] = tot.get(k, 0) + v
    return sorted(tot.items(), key=lambda kv: -kv[1])


def activity_log(s, n=14):
    """A fake syslog built from the contribution calendar: one line per event, newest last."""
    days = s["days"][-90:]
    best = max((c for _, c, _ in s["days"][:-90]), default=0)  # records count against the whole year
    ev, run, prev = [], 0, None
    for d, c, _ in days:
        if not c:
            run = 0
            continue
        if prev and (d - prev).days > 3:
            ev.append((d, "cron[1]", "y", f"woke up after {(d - prev).days - 1} idle days. coffee reheated"))
        run = run + 1 if prev and (d - prev).days == 1 else 1
        msg = ("small but mighty" if c == 1 else "steady build" if c < 5 else "on a roll" if c < 10
               else "CPU overheating")
        ev.append((d, f"commitd[{1000 + d.timetuple().tm_yday}]", "g", f"{plural(c, 'contribution')} - {msg}"))
        if c > best and best:
            ev.append((d, "kernel", "pe", f"new personal best: {c} in one day"))
        best = max(best, c)
        if run in (3, 7, 14, 30, 60, 100):
            ev.append((d, "streakd", "m", f"{run}-day streak reached"))
        prev = d
    today = days[-1][0]
    if not s["today"]:
        ev.append((today, "commitd", "r", "waiting for today's first commit..."))
    return ev[-n:]


def cal_svg(s, x0, y0, delay):
    today = s["days"][-1][0]
    first = today.replace(day=1)
    lv = {d: (c, l) for d, c, l in s["days"]}
    out = [f'<text x="{x0 + 105}" y="{y0}" text-anchor="middle" class="b">{today:%B %Y}</text>',
           f'<text x="{x0}" y="{y0 + 22}" class="dim">Su Mo Tu We Th Fr Sa</text>']
    off = (first.weekday() + 1) % 7
    d, i = first, 0
    while d.month == first.month and d <= today + timedelta(40):
        col, row = (off + i) % 7, (off + i) // 7
        cx, cy = x0 + col * 30.2, y0 + 44 + row * 20
        c, l = lv.get(d, (0, 0))
        cls = "dim"
        if d <= today and c:
            out.append(f'<rect x="{cx - 3}" y="{cy - 14}" width="24" height="18" rx="4" fill="{HEAT[max(l, 1)]}" '
                       f'class="cell" {dl(delay + i * .03)}><title>{plural(c, "contribution")}</title></rect>')
            cls = "b" if l < 3 else "b crust"
        elif d <= today:
            cls = ""
        if d == today:
            out.append(f'<rect x="{cx - 4}" y="{cy - 15}" width="26" height="20" rx="5" fill="none" '
                       f'stroke="{C["peach"] if c else C["red"]}" stroke-width="2" class="pulse"/>')
        out.append(f'<text x="{cx + 9}" y="{cy}" text-anchor="middle" class="{cls}">{d.day}</text>')
        d, i = d + timedelta(1), i + 1
    return "".join(out)


def tmux(s, now):
    W, H = 1200, 470
    X, Y, WW, WH = 20, 10, 1160, 450
    MX, TOP, BOT = 640, Y + 40, Y + WH - 26
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
           f'aria-label="tmux with three panes: a live log of recent contributions, language usage as df -h, '
           f'and this month\'s calendar with active days highlighted.">']
    css = BASE_CSS + f"""
.crust{{fill:{C['crust']}}} .sm{{font-size:13.5px}}
.cell{{transform-box:fill-box;transform-origin:center;animation:pop .35s cubic-bezier(.3,1.6,.5,1) backwards}}
@keyframes pop{{from{{opacity:0;transform:scale(.2)}}}}
.pulse{{transform-box:fill-box;transform-origin:center;animation:pulse 1.4s 1.5s ease-in-out infinite}}
@keyframes pulse{{0%,100%{{transform:scale(1);opacity:1}}50%{{transform:scale(1.25);opacity:.3}}}}
.fill{{transform-box:fill-box;transform-origin:0 50%;transform:scaleX(0);animation:fill .9s cubic-bezier(.2,.8,.3,1) forwards}}
@keyframes fill{{to{{transform:scaleX(1)}}}}
.new{{animation:new 2.4s ease-in-out infinite}}
@keyframes new{{0%,100%{{fill-opacity:1}}50%{{fill-opacity:.45}}}}
""" + REDUCED.replace(".bar{transform:none}", ".bar,.fill{transform:none}")
    out.append(f"<defs>{shadow_filter()}</defs><style>{css}</style>")
    out.append(window(X, Y, WW, WH, "tmux — xyrus@ustp"))
    # pane borders, the active one in green like tmux
    out.append(f'<line x1="{MX}" y1="{TOP}" x2="{MX}" y2="{BOT}" stroke="{C["green"]}" stroke-width="1.5"/>'
               f'<line x1="{MX}" y1="{(TOP + BOT) / 2 - 6}" x2="{X + WW}" y2="{(TOP + BOT) / 2 - 6}" stroke="{C["s1"]}" stroke-width="1.5"/>')

    # pane 0: tail -f
    L = X + 24
    p, t = prompt(L, TOP + 28, .2, "tail -f /var/log/commits.log", .4, .03)
    out.append(p)
    ev = activity_log(s)
    for i, (d, proc, cls, msg) in enumerate(ev):
        last = i == len(ev) - 1
        out.append(f'<text x="{L}" y="{TOP + 58 + i * 22}" class="a sm" {dl(t + .2 + i * .12)}>'
                   f'<tspan class="dim">{d:%b %d} </tspan><tspan class="{cls} b">{proc}</tspan><tspan class="sub">: </tspan>'
                   f'<tspan class="{"new" if last else ""}">{esc(msg)}</tspan></text>')
    if not ev:
        out.append(f'<text x="{L}" y="{TOP + 58}" class="a dim" {dl(t + .2)}>(quiet... for now)</text>')
    out.append(f'<text x="{L}" y="{TOP + 58 + len(ev) * 22}" class="a" {dl(t + .3 + len(ev) * .12)}>'
               f'<tspan class="g blink">█</tspan></text>')

    # pane 1: df -h, languages across public repos
    R = MX + 24
    p, t1 = prompt(R, TOP + 28, .6, "df -h /lang", .8, .04)
    out.append(p)
    langs = s.get("langs", [])
    total = sum(v for _, v in langs) or 1
    rows = langs[:5]
    if len(langs) > 5:
        rows.append(("other", sum(v for _, v in langs[5:])))
    hum = lambda b: f"{b / 1e6:.1f}M" if b >= 1e6 else f"{b / 1e3:.0f}K" if b >= 1e3 else f"{b}B"
    out.append(f'<text x="{R}" y="{TOP + 54}" class="dim a sm" {dl(t1 + .1)}>'
               f'Filesystem          Size  Use%</text>')
    cols = [C[c] for c in ("blue", "green", "peach", "mauve", "teal", "ov")]
    bx, bw = R + 300, X + WW - 24 - (R + 300)
    for i, (name, v) in enumerate(rows):
        y, pct, d = TOP + 76 + i * 20, v / total, t1 + .2 + i * .1
        fs = f"/dev/{name.lower().replace(' ', '-').replace('+', 'p').replace('#', 'sharp')}"[:18]
        out.append(f'<text x="{R}" y="{y}" class="a sm" {dl(d)}>{esc(fs):<18}  '
                   f'<tspan class="sub">{hum(v):>5}</tspan>  <tspan class="b">{pct:>4.0%}</tspan></text>'
                   f'<rect x="{bx}" y="{y - 11}" width="{bw}" height="12" rx="3" fill="{C["s0"]}"/>'
                   f'<rect x="{bx}" y="{y - 11}" width="{bw * max(pct, .01):.1f}" height="12" rx="3" fill="{cols[i]}" '
                   f'class="fill" {dl(d + .1)}/>')
    if not rows:
        out.append(f'<text x="{R}" y="{TOP + 76}" class="dim">df: /lang: no public repos mounted</text>')

    # pane 2: cal + month summary
    my = (TOP + BOT) / 2 - 6
    p, t2 = prompt(R, my + 26, 1.0, "cal", 1.2, .05)
    out.append(p)
    out.append(cal_svg(s, R, my + 50, t2 + .2))
    today = s["days"][-1][0]
    month = [(d, c) for d, c, _ in s["days"] if (d.year, d.month) == (today.year, today.month)]
    act = sum(1 for _, c in month if c)
    bd, bc = max(month, key=lambda dc: dc[1])
    sx = R + 250
    rows = [("active", f'<tspan class="g b">{act}</tspan>/{today.day} days'),
            ("total", f'<tspan class="b">{s["month"]}</tspan> contributions'),
            ("best", f'<tspan class="pe b">{bc}</tspan> on {bd:%b %d}' if bc else "not yet"),
            ("streak", f'<tspan class="pe b">{plural(s["cur"], "day")}</tspan>'),
            ("today", f'<tspan class="g b">✓ {s["today"]}</tspan> pushed' if s["today"]
             else '<tspan class="r b">✗ 0</tspan> <tspan class="sub">- go push one</tspan>')]
    for i, (k, v) in enumerate(rows):
        out.append(f'<text x="{sx}" y="{my + 70 + i * 24}" class="a" {dl(t2 + .5 + i * .12)}>'
                   f'<tspan class="bl b">{k:<7}</tspan>{v}</text>')

    # tmux status bar
    out.append(f'<path d="M{X} {BOT}h{WW}v14a12 12 0 0 1-12 12H{X + 12}a12 12 0 0 1-12-12z" fill="{C["green"]}"/>'
               f'<text x="{X + 12}" y="{BOT + 18}" class="crust b" style="font-size:13px">[xyrus] 0:log* 1:lang- 2:cal</text>'
               f'<text x="{X + WW - 12}" y="{BOT + 18}" text-anchor="end" class="crust b" style="font-size:13px">'
               f'"XyeusXMachina" {now:%H:%M %d-%b-%y}</text>')
    out.append("</svg>")
    return "\n".join(out)

# ---------------------------------------------------------------- main
def selftest():
    t = date(2026, 12, 29)
    mk = lambda counts: [(t - timedelta(len(counts) - 1 - i), c, min(c, 4)) for i, c in enumerate(counts)]
    s = stats(mk([1, 1, 0, 2, 3, 1, 0]), t)              # today 0, yesterday 1
    assert (s["today"], s["cur"], s["best"], s["total"]) == (0, 3, 3, 8), s
    s = stats(mk([0, 5, 5, 5, 5, 5, 5, 5, 2]), t)         # 8-day run through today
    assert (s["cur"], s["best"], s["rank"]) == (8, 8, "script kiddie"), s
    s = stats(mk([0] * 10), t)
    assert (s["cur"], s["best"], s["rank"], s["nxt"][1]) == (0, 0, "guest", "script kiddie"), s
    s = stats(mk([0] * 80 + [1, 1, 1, 0, 0, 0, 0, 0, 12]), t)
    lines = [m for *_, m in activity_log(s)]
    assert any("3-day streak" in m for m in lines) and any("idle" in m for m in lines), lines
    for f in (desktop, xyrus_top, tmux):                  # each renders for a quiet and a busy year
        for counts in ([0] * 371, [3] * 371):
            st = stats(mk(counts), t)
            st["langs"] = [("Python", 2_000_000), ("Dart", 900_000), ("C++", 5_000)] * 3
            svg = f(st, datetime(2026, 12, 29, 9, tzinfo=PH))
            ET.fromstring(svg)  # GitHub shows a broken image for invalid XML
    print("selftest ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default=os.environ.get("GH_USER", "XyeusXMachina"))
    ap.add_argument("--out", default="assets")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    tok = os.environ.get("GITHUB_TOKEN")
    days = fetch_graphql(a.user, tok) if tok else fetch_html(a.user)
    now = datetime.now(PH)
    today = now.date() if any(d == now.date() for d, _, _ in days) else max(d for d, _, _ in days)
    s = stats(days, today)
    try:
        s["langs"] = fetch_languages(a.user, tok)
    except Exception as e:  # the other panes still render
        print("languages unavailable:", e)
    os.makedirs(a.out, exist_ok=True)
    for name, f in (("desktop.svg", desktop), ("xyrus-top.svg", xyrus_top), ("tmux.svg", tmux)):
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as fh:
            fh.write(f(s, now))
    print(f"{a.user}: {s['total']} contributions, today {s['today']}, streak {s['cur']} (best {s['best']}), rank {s['rank']}")


if __name__ == "__main__":
    main()
