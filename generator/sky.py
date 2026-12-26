"""The hero: a star chart of the work. Every project is a constellation, every
bright star one commit, every faint star one source file."""
from __future__ import annotations

import math
import random

from theme import color
from typeset import Canvas, measure, wrap

LAYOUTS = {
    "wide": {
        "width": 1000, "height": 720, "title": (0, 0, 486, 278), "margin": 46, "anchor": (715, 290), "constellations": 12, "size": 1.0,
        "name": 56, "arabic": 29, "tagline": 19, "label": 21, "label_width": 230, "sub": 14, "note": 15, "star": 1.0,
    },
    "tall": {
        "width": 640, "height": 1180, "title": (0, 0, 640, 290), "margin": 38, "anchor": (380, 500), "constellations": 8, "size": 0.72,
        "name": 62, "arabic": 33, "tagline": 25, "label": 29, "label_width": 300, "sub": 21, "note": 21, "star": 1.3,
    },
}
MAX_COMMIT_STARS = 120
MAX_FILE_STARS = 220


def main_language(project: dict) -> str:
    languages = project["languages"]
    return max(languages, key=languages.get) if languages else "Other"


def commit_count(project: dict) -> str:
    mine = len(project["commits"])
    if project["shared"]:
        return f"{mine} of {project['total_commits']} commits"
    return f"{mine} commit" + ("" if mine == 1 else "s")


# ---------------------------------------------------------------- geometry

def star_points(repo: str, count: int) -> list[tuple[float, float]]:
    """Spread commit stars over a unit disc. Seeded by the repository, so the
    shape stays put and new commits are added to it."""
    if count == 1:
        return [(0.0, 0.0)]
    rng, points = random.Random(repo), []
    for _ in range(count):
        tries = []
        for _ in range(40):
            r, a = 0.84 * math.sqrt(rng.random()), rng.random() * math.tau
            tries.append((r * math.cos(a), r * math.sin(a)))
        points.append(max(tries, key=lambda p: min((math.dist(p, q) for q in points), default=0.0)
                          - 0.35 * math.hypot(*p)))
    return points


def spanning_tree(points: list) -> list[tuple[int, int]]:
    """Join the stars with the shortest set of lines; such lines never cross."""
    near = {i: (math.dist(points[0], points[i]), 0) for i in range(1, len(points))}
    edges = []
    while near:
        nxt = min(near, key=lambda i: near[i][0])
        edges.append((near.pop(nxt)[1], nxt))
        for i in near:
            d = math.dist(points[nxt], points[i])
            if d < near[i][0]:
                near[i] = (d, nxt)
    return edges


def _gap(cx, cy, r, box) -> float:
    dx = max(box[0] - cx, 0, cx - box[2])
    dy = max(box[1] - cy, 0, cy - box[3])
    return math.hypot(dx, dy) - r


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def weight(project: dict) -> int:
    return len(project["files"]) + 6 * len(project["commits"])


def charted(projects: list, featured: list, layout_name: str) -> list:
    """Which projects fit in the sky: the featured ones, the three newest, then
    the largest. A phone screen holds fewer."""
    largest = sorted(projects, key=lambda p: (-weight(p), p["repo"]))
    picked = {p["repo"]: p for p in featured + projects[:3] + largest}
    names = list(picked)[:LAYOUTS[layout_name]["constellations"]]
    return [p for p in projects if p["repo"] in names]


def sky_name(project: dict, layout: dict) -> str:
    return wrap(project["name"], "italic", layout["label"], layout["label_width"], 1)[0]


def footer(projects: list, shown: int, layout_name: str) -> tuple[list, list, int]:
    """The key under the chart: what the stars mean, which colour is which
    language, and how tall that block has to be."""
    layout = LAYOUTS[layout_name]
    size, room = layout["note"], layout["width"] - 2 * layout["margin"]
    note = ("Each bright star is one of my commits, bigger when it changed more lines. "
            "Faint stars are source files, colored by language. The pulsing ring marks the newest commit.")
    if shown < len(projects):
        note += f" {shown} of {len(projects)} projects are charted; all are listed below."
    lines = wrap(note, "body", size, room, 8)

    sizes: dict[str, int] = {}
    for p in projects:
        for language, count in p["languages"].items():
            sizes[language] = sizes.get(language, 0) + count
    rows, x = [[]], 0.0
    for language in sorted(sizes, key=lambda k: (-sizes[k], k)):
        width = 16 + measure(language, "medium", size)
        if rows[-1] and x + width > room:
            rows.append([])
            x = 0.0
        rows[-1].append((language, x))
        x += width + 24
    height = size * (1.45 * (len(lines) - 1) + 1.5 * (len(rows) - 1) + 3) + 25
    return lines, rows, round(height)


def arrange(projects: list, layout_name: str, footer_height: int) -> tuple[dict, int]:
    """Find a place for each constellation and its name, and the height the
    chart needs. Bigger projects get more sky; the chart grows when it must."""
    layout = LAYOUTS[layout_name]
    weights = {p["repo"]: weight(p) for p in projects}
    order = sorted(projects, key=lambda p: (-weights[p["repo"]], p["repo"]))
    for extra in range(0, 1800, 100):
        for scale in (1.0, 0.92, 0.84, 0.76):
            placed = _try_arrange(order, weights, layout_name, layout, scale, layout["height"] + extra, footer_height)
            if placed:
                return placed, layout["height"] + extra
    raise RuntimeError("the constellations do not fit; exclude some projects in config.toml")


def _try_arrange(order, weights, layout_name, layout, scale, height, footer_height):
    width, margin = layout["width"], 26
    bottom = height - footer_height
    reserved = [layout["title"]]
    label_height = layout["label"] + layout["sub"] + 16
    rng = random.Random(f"sky-{layout_name}")
    placed, circles, labels = {}, [], []
    for index, project in enumerate(order):
        radius = max(44.0, min(180.0, 30 + 9.6 * math.sqrt(weights[project["repo"]])) * layout["size"]) * scale
        half = max(measure(sky_name(project, layout), "italic", layout["label"]),
                   measure(commit_count(project), "body", layout["sub"])) / 2 + 14
        side = max(radius, half)
        if 2 * (side + margin) > width or 2 * radius + label_height + margin > bottom:
            return None
        best = None
        for _ in range(2500):
            cx = rng.uniform(margin + side, width - margin - side)
            cy = rng.uniform(margin + radius, bottom - radius - label_height)
            label = (cx - half, cy + radius, cx + half, cy + radius + label_height)
            if any(_overlap(label, box) for box in reserved + labels):
                continue
            gaps = [_gap(cx, cy, radius, box) for box in reserved + labels]
            gaps += [math.dist((cx, cy), (x, y)) - radius - r for x, y, r in circles]
            gaps += [_gap(x, y, r, label) for x, y, r in circles]
            clearance = min(gaps)
            if clearance < 10:
                continue
            edge = min(cx - radius, width - cx - radius, cy - radius, bottom - cy - radius - label_height)
            score = -math.dist((cx, cy), layout["anchor"]) if index == 0 else min(clearance, 1.7 * edge)
            if best is None or score > best[0]:
                best = (score, cx, cy, label)
        if best is None:
            return None
        _, cx, cy, label = best
        placed[project["repo"]] = (cx, cy, radius)
        circles.append((cx, cy, radius))
        labels.append(label)
    return placed


def constellation(project: dict, cx: float, cy: float, radius: float, star_scale: float):
    """Screen positions of one project's commit stars, lines and file stars."""
    commits = project["commits"][-MAX_COMMIT_STARS:]
    points = [(cx + x * radius, cy + y * radius) for x, y in star_points(project["repo"], len(commits))]
    stars = [(x, y, min(9.5, 2.8 + 1.3 * math.log10(1 + c["changed"])) * star_scale, c)
             for (x, y), c in zip(points, commits)]

    files, taken = [], []
    for digest, language, size, _ in project["files"][:MAX_FILE_STARS]:
        rng = random.Random(digest)
        for _ in range(10):
            d, a = radius * rng.random() ** 0.6, rng.random() * math.tau
            x, y = cx + d * math.cos(a), cy + d * math.sin(a)
            if (all(math.dist((x, y), (sx, sy)) > r + 5 for sx, sy, r, _ in stars)
                    and all(math.dist((x, y), p) > 3.6 for p in taken)):
                taken.append((x, y))
                files.append((x, y, (0.9 + min(1.4, math.sqrt(size) / 90)) * star_scale, language))
                break
    return stars, spanning_tree(points), files


# ---------------------------------------------------------------- drawing

def background(canvas: Canvas, theme: dict, glow_at=(0.72, 0.4)) -> None:
    w, h = canvas.width, canvas.height
    canvas.define("glow", f'<radialGradient id="glow" cx="{glow_at[0]}" cy="{glow_at[1]}" r="0.75">'
                          f'<stop offset="0" stop-color="{theme["glow"]}"/>'
                          f'<stop offset="1" stop-color="{theme["sky"]}"/></radialGradient>')
    canvas.add(f'<rect width="{w}" height="{h}" rx="18" fill="url(#glow)"/>'
               f'<rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="17.25" fill="none" '
               f'stroke="{theme["edge"]}" stroke-width="1.5"/>')


def _chart_grid(canvas: Canvas, theme: dict) -> None:
    """Faint declination circles and hour lines, as on a printed star chart."""
    w, h = canvas.width, canvas.height
    px, py = w * 0.74, h * 0.4
    reach = math.hypot(w, h)
    parts = [f'<circle cx="{px:.0f}" cy="{py:.0f}" r="{r}"/>' for r in range(110, int(reach), 130)]
    for k in range(12):
        a = math.tau * k / 12 + 0.13
        parts.append(f'<path d="M{px + 40 * math.cos(a):.1f} {py + 40 * math.sin(a):.1f}'
                     f'L{px + reach * math.cos(a):.1f} {py + reach * math.sin(a):.1f}"/>')
    canvas.define("frame", f'<clipPath id="frame"><rect width="{w}" height="{h}" rx="18"/></clipPath>')
    canvas.add(f'<g clip-path="url(#frame)" fill="none" stroke="{theme["grid"]}" stroke-width="1" '
               f'opacity="0.09">{"".join(parts)}</g>')


def _halo(canvas: Canvas, language: str, theme: dict) -> str:
    key = "halo" + "".join(c for c in language if c.isalnum())
    if language == "C++":
        key = "haloCpp"
    canvas.define(key, f'<radialGradient id="{key}">'
                       f'<stop offset="0" stop-color="{color(language, theme)}" stop-opacity="0.75"/>'
                       f'<stop offset="1" stop-color="{color(language, theme)}" stop-opacity="0"/></radialGradient>')
    return key


def draw_sky(projects: list, config: dict, theme: dict, layout_name: str, arranged: tuple) -> str:
    layout = LAYOUTS[layout_name]
    placed, height = arranged
    every, projects = projects, [p for p in projects if p["repo"] in placed]
    total = sum(len(p["commits"]) for p in projects)
    canvas = Canvas(layout["width"], height,
                    f"{config['name']}: {total} commits across {len(projects)} projects, drawn as constellations")
    canvas.css.append(
        ".st{animation:rise .7s cubic-bezier(.2,.7,.3,1) both;transform-box:fill-box;transform-origin:center}"
        ".ln{stroke-dasharray:1 1;animation:draw .9s ease-out both}"
        ".ping{opacity:0;animation:ping 3s ease-out 3.6s infinite;transform-box:fill-box;transform-origin:center}"
        "@keyframes rise{from{opacity:0;transform:scale(.2)}}"
        "@keyframes draw{from{stroke-dashoffset:1}}"
        "@keyframes ping{0%{opacity:.9;transform:scale(.55)}70%,100%{opacity:0;transform:scale(1.7)}}"
        "@media (prefers-reduced-motion:reduce){.st,.ln{animation:none}.ping{animation:none;opacity:.8}}")
    background(canvas, theme)
    _chart_grid(canvas, theme)

    # Name, set where the chart's title plate would be.
    left = layout["margin"]
    y = 62 + layout["name"] * 0.78
    canvas.text(left, y, config["name"], "display", layout["name"], theme["ink"])
    y += layout["arabic"] * 1.65
    canvas.text(left, y, config["name_ar"], "arabic", layout["arabic"], theme["gold"])
    y += layout["tagline"] * 2.3
    wrap_width = 400 if layout_name == "wide" else layout["width"] - 2 * left
    for line in wrap(config["tagline"], "body", layout["tagline"], wrap_width, 4):
        canvas.text(left, y, line, "body", layout["tagline"], theme["muted"])
        y += layout["tagline"] * 1.5

    # Stars appear in the order the commits were made.
    dates = sorted((c["date"], c["sha"]) for p in projects for c in p["commits"][-MAX_COMMIT_STARS:])
    delay = {sha: 0.2 + 2.4 * i / max(1, len(dates) - 1) for i, (_, sha) in enumerate(dates)}
    newest = dates[-1][1]

    for project in projects:
        cx, cy, radius = placed[project["repo"]]
        stars, edges, files = constellation(project, cx, cy, radius, layout["star"])
        language = main_language(project)
        tint = color(language, theme)

        canvas.add("".join(f'<circle cx="{x:.1f}" cy="{fy:.1f}" r="{r:.1f}" fill="{color(lang, theme)}" '
                           f'opacity="0.62"/>' for x, fy, r, lang in files))
        for a, b in edges:
            (x1, y1, r1, c1), (x2, y2, r2, c2) = stars[a], stars[b]
            length = math.dist((x1, y1), (x2, y2))
            ux, uy = (x2 - x1) / length, (y2 - y1) / length
            if length <= r1 + r2 + 9:
                continue
            canvas.add(f'<path class="ln" pathLength="1" style="animation-delay:'
                       f'{max(delay[c1["sha"]], delay[c2["sha"]]):.2f}s" '
                       f'd="M{x1 + ux * (r1 + 4):.1f} {y1 + uy * (r1 + 4):.1f}'
                       f'L{x2 - ux * (r2 + 4):.1f} {y2 - uy * (r2 + 4):.1f}" '
                       f'stroke="{tint}" stroke-width="{1.4 * layout["star"]:.1f}" opacity="0.8"/>')
        halo = _halo(canvas, language, theme)
        for x, sy, r, commit in stars:
            spikes = ""
            if commit["changed"] >= 1500:
                reach = r * 3.4
                spikes = (f'<path d="M{x - reach:.1f} {sy:.1f}H{x + reach:.1f}M{x:.1f} {sy - reach:.1f}'
                          f'V{sy + reach:.1f}" stroke="{theme["star"]}" stroke-width="0.8" opacity="0.55"/>')
            canvas.add(f'<g class="st" style="animation-delay:{delay[commit["sha"]]:.2f}s">'
                       f'<circle cx="{x:.1f}" cy="{sy:.1f}" r="{r * 3.2:.1f}" fill="url(#{halo})"/>{spikes}'
                       f'<circle cx="{x:.1f}" cy="{sy:.1f}" r="{r:.1f}" fill="{theme["star"]}"/></g>')
            if commit["sha"] == newest:
                canvas.add(f'<circle class="ping" cx="{x:.1f}" cy="{sy:.1f}" r="{r + 8:.1f}" fill="none" '
                           f'stroke="{theme["gold"]}" stroke-width="1.6"/>')

        label_y = cy + radius + layout["label"]
        canvas.text(cx, label_y, sky_name(project, layout), "italic", layout["label"], theme["ink"], "middle")
        canvas.text(cx, label_y + layout["sub"] + 6, commit_count(project), "body", layout["sub"],
                    theme["muted"], "middle")

    _footer(canvas, footer(every, len(projects), layout_name), theme, layout)
    return canvas.svg()


def _footer(canvas: Canvas, content: tuple, theme: dict, layout: dict) -> None:
    lines, rows, height = content
    left, size = layout["margin"], layout["note"]
    top = canvas.height - height
    canvas.add(f'<path d="M{left} {top - 2}H{canvas.width - left}" stroke="{theme["edge"]}"/>')
    y = top + size + 12
    for line in lines:
        canvas.text(left, y, line, "body", size, theme["muted"])
        y += size * 1.45
    y += size * 0.55
    for row in rows:
        for language, x in row:
            canvas.add(f'<circle cx="{left + x + 5:.1f}" cy="{y - size * 0.34:.1f}" r="5" '
                       f'fill="{color(language, theme)}"/>')
            canvas.text(left + x + 16, y, language, "medium", size, theme["ink"])
        y += size * 1.5
