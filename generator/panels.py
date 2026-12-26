"""The panels under the sky: activity, languages and one card per project."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sky import background, constellation, main_language
from theme import color
from typeset import Canvas, measure, wrap

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def plural(count: int, noun: str) -> str:
    return noun if count == 1 else noun + "s"


def short_date(iso: str) -> str:
    day = date.fromisoformat(iso[:10])
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def percent(share: float) -> str:
    if share >= 0.0995:
        return f"{share * 100:.0f}%"
    return f"{share * 100:.1f}%" if share >= 0.001 else "<0.1%"


def language_shares(projects: list) -> list[tuple[str, float, list[str]]]:
    """(language, share of all code, projects using it), biggest first. A file
    that sits in two repositories is counted once."""
    sizes: dict[str, int] = {}
    used: dict[str, list[str]] = {}
    seen: set[str] = set()
    for project in projects:
        for language in project["languages"]:
            used.setdefault(language, []).append(project["name"])
        for _, language, size, blob in project["files"]:
            if blob not in seen:
                seen.add(blob)
                sizes[language] = sizes.get(language, 0) + size
    total = sum(sizes.values()) or 1
    return [(k, sizes[k] / total, used[k]) for k in sorted(sizes, key=lambda k: (-sizes[k], k))]


def commit_streaks(projects: list, today: date, timezone_name: str = "Africa/Cairo") -> tuple[int, int]:
    """Return current and longest consecutive commit-day streaks."""
    zone = ZoneInfo(timezone_name)
    active_days: set[date] = set()
    for project in projects:
        for commit in project["commits"]:
            try:
                stamp = datetime.fromisoformat(commit["date"].replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=ZoneInfo("UTC"))
                active_days.add(stamp.astimezone(zone).date())
            except (KeyError, TypeError, ValueError):
                continue
    longest = run = 0
    previous = None
    for active in sorted(active_days):
        run = run + 1 if previous and active == previous + timedelta(days=1) else 1
        longest = max(longest, run)
        previous = active
    anchor = today if today in active_days else today - timedelta(days=1)
    current = 0
    while anchor in active_days:
        current += 1
        anchor -= timedelta(days=1)
    return current, longest


def headline_figures(projects: list, pulls: list, today: date,
                     timezone_name: str = "Africa/Cairo") -> list[tuple[str, str]]:
    commits = sum(len(p["commits"]) for p in projects)
    merged = sum(1 for p in pulls if p["merged"])
    languages = len({language for p in projects for language in p["languages"]})
    current_streak, max_streak = commit_streaks(projects, today, timezone_name)
    figures = [(f"{commits:,}", plural(commits, "commit"))]
    if merged:
        figures.append((f"{merged:,}", "PR merged" if merged == 1 else "PRs merged"))
    elif pulls:
        opened = len(pulls)
        figures.append((f"{opened:,}", "PR opened" if opened == 1 else "PRs opened"))
    else:
        figures.append(("0", "PRs merged"))
    figures.extend([
        (f"{len(projects):,}", plural(len(projects), "project")),
        (f"{languages:,}", plural(languages, "language")),
        (f"{current_streak}d", "Current streak"),
        (f"{max_streak}d", "Max streak"),
    ])
    return figures


def monthly_commits(projects: list, today: date, months: int = 12) -> list[tuple[int, int, int]]:
    """(year, month, commits) for the last months, oldest first."""
    counts: dict[str, int] = {}
    for project in projects:
        for commit in project["commits"]:
            counts[commit["date"][:7]] = counts.get(commit["date"][:7], 0) + 1
    result = []
    for back in range(months - 1, -1, -1):
        year, month = divmod(today.year * 12 + today.month - 1 - back, 12)
        result.append((year, month + 1, counts.get(f"{year}-{month + 1:02d}", 0)))
    return result


# ---------------------------------------------------------------- activity

def draw_activity(projects: list, pulls: list, theme: dict, layout: str, today: date,
                  timezone_name: str = "Africa/Cairo") -> str:
    wide = layout == "wide"
    figures = headline_figures(projects, pulls, today, timezone_name)
    width, height = (1000, 390) if wide else (640, 800)
    canvas = Canvas(width, height, ", ".join(f"{value} {label}" for value, label in figures))
    background(canvas, theme, glow_at=(0.5, 0.0))
    left = 46 if wide else 38
    inner = width - 2 * left

    if wide:
        cell = inner / len(figures)
        for i, (value, label) in enumerate(figures):
            x = left + i * cell
            canvas.text(x, 80, value, "display", 43, theme["ink"])
            label_size = min(16.0, 145 * 16 / max(1.0, measure(label, "body", 16)))
            canvas.text(x, 110, label, "body", label_size, theme["muted"])
        top, base, label_size, axis_size = 162, 322, 17, 14
    else:
        cell = inner / 3
        for i, (value, label) in enumerate(figures):
            x, y = left + (i % 3) * cell, 92 + (i // 3) * 128
            canvas.text(x, y, value, "display", 52, theme["ink"])
            label_size = min(20.0, (cell - 12) * 20 / max(1.0, measure(label, "body", 20)))
            canvas.text(x, y + 38, label, "body", label_size, theme["muted"])
        top, base, label_size, axis_size = 500, 700, 23, 18

    canvas.add(f'<path d="M{left} {top - 30}H{width - left}" stroke="{theme["edge"]}"/>')
    canvas.text(left, top + 8, "Commits per month over the last year", "medium", label_size, theme["muted"])

    months = monthly_commits(projects, today)
    peak = max((n for *_, n in months), default=0) or 1
    slot = inner / len(months)
    bar = slot * 0.52
    room = base - top - 48
    for i, (year, month, count) in enumerate(months):
        x = left + i * slot + (slot - bar) / 2
        if count:
            tall = max(6.0, room * count / peak)
            r = min(4.0, tall / 2)
            canvas.add(f'<path d="M{x:.1f} {base}v{-(tall - r):.1f}q0 {-r} {r} {-r}h{bar - 2 * r:.1f}'
                       f'q{r} 0 {r} {r}v{tall - r:.1f}z" fill="{theme["gold"]}"/>')
            canvas.text(x + bar / 2, base - tall - 8, str(count), "bold", axis_size, theme["ink"], "middle")
        canvas.text(x + bar / 2, base + axis_size + 10, MONTHS[month - 1], "body", axis_size,
                    theme["muted"], "middle")
        if i == 0 or month == 1:
            canvas.text(x + bar / 2, base + 2 * axis_size + 18, str(year), "body", axis_size,
                        theme["muted"], "middle")
    canvas.add(f'<path d="M{left} {base + 0.5}H{width - left}" stroke="{theme["muted"]}" opacity="0.5"/>')
    return canvas.svg()


# ---------------------------------------------------------------- experience

def draw_experience(theme: dict, layout: str) -> str:
    """Render the DEPI experience card in the portfolio's navy-and-gold design."""
    wide = layout == "wide"
    width, height = (1000, 500) if wide else (640, 760)
    left = 46 if wide else 38
    canvas = Canvas(width, height, "Professional experience: Android Developer Intern at DEPI")
    background(canvas, theme, glow_at=(0.08, 0.0))
    canvas.add(f'<path d="M{left} 38h38" stroke="{theme["gold"]}" stroke-width="1.5"/>')
    canvas.text(left + 50, 43, "EXPERIENCE", "medium", 13 if wide else 16, theme["gold"])
    title_size = 43 if wide else 47
    canvas.text(left, 112 if wide else 122, "Professional", "display", title_size, theme["ink"])
    canvas.text(left, 164 if wide else 179, "Experience", "italic", title_size, theme["gold"])

    card_x, card_y = left, 190 if wide else 220
    card_w, card_h = width - 2 * left, 250 if wide else 450
    canvas.add(f'<rect x="{card_x}" y="{card_y}" width="{card_w}" height="{card_h}" rx="13" '
               f'fill="{theme["sky"]}" fill-opacity="0.76" stroke="{theme["edge"]}" stroke-width="1.4"/>')
    text_x = card_x + 28
    role_y = card_y + (47 if wide else 52)
    icon_y = card_y + 23
    canvas.add(f'<rect x="{text_x}" y="{icon_y}" width="30" height="30" rx="5" '
               f'fill="none" stroke="{theme["gold"]}" stroke-width="1.2"/>'
               f'<path d="M{text_x + 7} {icon_y + 11}h16v11h-16z M{text_x + 11} {icon_y + 11}v-4h8v4" '
               f'fill="none" stroke="{theme["gold"]}" stroke-width="1.2"/>')
    canvas.text(text_x + 44, role_y, "Android Developer Intern", "display", 22 if wide else 24, theme["ink"])
    canvas.text(text_x + 44, card_y + (78 if wide else 88),
                "Digital Egypt Pioneers Initiative (DEPI)", "body", 15 if wide else 19, theme["muted"])
    canvas.text(card_x + card_w - 26, role_y, "NOV 2025 — JUL 2026",
                "medium", 13 if wide else 15, theme["gold"], "end")

    divider_y = card_y + (103 if wide else 120)
    canvas.add(f'<path d="M{text_x} {divider_y}H{card_x + card_w - 28}" stroke="{theme["edge"]}"/>')
    details = [
        "Kotlin and Jetpack Compose app development",
        "MVVM architecture and maintainable UI",
        "Firebase Authentication and Firestore",
        "REST API integration using Retrofit",
        "Room for local persistence and caching",
        "Coroutines for asynchronous operations",
        "Git and GitHub team collaboration",
        "Debugging and app reliability improvements",
    ]
    if wide:
        columns = [text_x + 2, card_x + card_w / 2 + 5]
        first_y, row_gap = divider_y + 34, 34
        for index, detail in enumerate(details):
            col, row = (0, index) if index < 4 else (1, index - 4)
            x, y = columns[col], first_y + row * row_gap
            canvas.add(f'<circle cx="{x + 3}" cy="{y - 5}" r="3" fill="{theme["gold"]}"/>')
            canvas.text(x + 16, y, detail, "body", 15, theme["muted"])
    else:
        first_y, row_gap = divider_y + 37, 37
        for index, detail in enumerate(details):
            y = first_y + index * row_gap
            canvas.add(f'<circle cx="{text_x + 3}" cy="{y - 6}" r="3.5" fill="{theme["gold"]}"/>')
            canvas.text(text_x + 18, y, detail, "body", 17, theme["muted"])

    education_y = 474 if wide else 720
    canvas.text(left, education_y, "EDUCATION", "medium", 12 if wide else 15, theme["gold"])
    canvas.text(left + (105 if wide else 132), education_y,
                "Computer Science · Damanhour University", "body", 14 if wide else 18, theme["muted"])
    return canvas.svg()


# ---------------------------------------------------------------- languages

def _used_in(names: list[str], size: float, width: float) -> str:
    """As many project names as fit, then how many more there are."""
    for shown in range(len(names), 0, -1):
        rest = len(names) - shown
        text = ", ".join(names[:shown]) + (f" and {rest} more" if rest else "")
        if measure(text, "body", size) <= width:
            return text
    return wrap(names[0], "body", size, width, 1)[0]


def draw_languages(projects: list, theme: dict, layout: str) -> str:
    wide = layout == "wide"
    shares = language_shares(projects)
    width = 1000 if wide else 640
    left = 46 if wide else 38
    header, row = (122, 46) if wide else (160, 108)
    canvas = Canvas(width, header + row * (len(shares) - 1) + (34 if wide else 90),
                    "Languages: " + ", ".join(f"{name} {percent(share)}" for name, share, _ in shares))
    background(canvas, theme, glow_at=(0.0, 0.0))
    canvas.text(left, 58 if wide else 68, "Languages", "display", 30 if wide else 38, theme["ink"])
    subtitle = "Share of the code across all my projects"
    canvas.text(left, 86 if wide else 108, subtitle, "body", 16 if wide else 22, theme["muted"])

    for i, (name, share, names) in enumerate(shares):
        y = header + i * row
        tint = color(name, theme)
        if wide:
            canvas.add(f'<circle cx="{left + 6}" cy="{y - 6}" r="6" fill="{tint}"/>')
            canvas.text(left + 24, y, name, "bold", 17, theme["ink"])
            track_x, track_w, track_y = 214, 340, y - 10
            canvas.text(636, y, percent(share), "bold", 17, theme["ink"], "end")
            canvas.text(664, y, _used_in(names, 15, width - left - 664), "body", 15, theme["muted"])
        else:
            canvas.add(f'<circle cx="{left + 8}" cy="{y - 8}" r="8" fill="{tint}"/>')
            canvas.text(left + 30, y, name, "bold", 25, theme["ink"])
            canvas.text(width - left, y, percent(share), "bold", 25, theme["ink"], "end")
            track_x, track_w, track_y = left, width - 2 * left, y + 14
            canvas.text(left, y + 56, _used_in(names, 20, width - 2 * left), "body", 20, theme["muted"])
        filled = max(8.0, track_w * share)  # the full track is 100%
        canvas.add(f'<rect x="{track_x}" y="{track_y}" width="{track_w}" height="8" rx="4" '
                   f'fill="{theme["track"]}"/>'
                   f'<rect x="{track_x}" y="{track_y}" width="{filled:.1f}" height="8" rx="4" fill="{tint}"/>')
    return canvas.svg()


# ---------------------------------------------------------------- projects

def describe(project: dict) -> str:
    """The repository's own description, or one read off its build files."""
    text = project["description"]
    if not text:
        tech = project["tech"]
        if project["android"]:
            ui = next((t for t in ("Jetpack Compose", "XML layouts") if t in tech), None)
            text = f"Android app built with {ui}." if ui else f"Android app in {main_language(project)}."
        elif "React" in tech:
            text = "Web app built with React."
        else:
            text = f"Written in {main_language(project)}."
    if project["shared"]:
        text = text.rstrip(".") + ". Team project."
    return text


def _pill_rows(labels: list, x0: float, limit: float, size: float):
    """Lay the library names out left to right, wrapping into rows."""
    x, row = x0, 0
    for label in labels:
        width = measure(label, "medium", size) + size * 1.5
        if x + width > limit and x > x0:
            row, x = row + 1, x0
        yield label, x, row, width
        x += width + 8


def _pills(canvas: Canvas, placed: list, theme: dict, y: float, size: float) -> None:
    height = size * 1.9
    for label, x, row, width in placed:
        top = y + row * (height + 8)
        canvas.add(f'<rect x="{x:.1f}" y="{top}" width="{width:.1f}" height="{height:.1f}" '
                   f'rx="{height / 2:.1f}" fill="none" stroke="{theme["edge"]}" stroke-width="1.5"/>')
        canvas.text(x + width / 2, top + height / 2 + size * 0.36, label, "medium", size,
                    theme["ink"], "middle")


def _language_bar(canvas: Canvas, project: dict, theme: dict, x: float, y: float, width: float) -> None:
    total = sum(project["languages"].values()) or 1
    parts = sorted(project["languages"].items(), key=lambda item: (-item[1], item[0]))
    canvas.define("barclip", f'<clipPath id="barclip"><rect x="{x}" y="{y}" width="{width}" '
                             f'height="7" rx="3.5"/></clipPath>')
    at, segments = x, []
    for name, size in parts:
        step = width * size / total
        gap = 0 if name == parts[-1][0] else 2
        segments.append(f'<rect x="{at:.1f}" y="{y}" width="{max(0.0, step - gap):.1f}" height="7" '
                        f'fill="{color(name, theme)}"/>')
        at += step
    canvas.add(f'<g clip-path="url(#barclip)">{"".join(segments)}</g>')


def _commit_figure(canvas: Canvas, project: dict, theme: dict, x: float, y: float,
                   big: float, small: float, anchor: str) -> None:
    mine = len(project["commits"])
    value = str(mine)
    label = f"of {project['total_commits']} commits" if project["shared"] else plural(mine, "commit")
    value_w, label_w = measure(value, "display", big), measure(label, "body", small)
    if anchor == "end":
        x -= value_w + 9 + label_w
    canvas.text(x, y, value, "display", big, theme["ink"])
    canvas.text(x + value_w + 9, y, label, "body", small, theme["muted"])


def draw_project(project: dict, pulls: list, theme: dict, layout: str) -> str:
    wide = layout == "wide"
    width = 1000 if wide else 640
    name_size, text_size, pill_size = (27, 16, 13.5) if wide else (34, 22, 19)
    text_x, text_width = (182, 500) if wide else (36, 420)
    description = wrap(describe(project), "body", text_size, text_width, 2 if wide else 3)
    pill_top = (64 if wide else 78) + len(description) * (23 if wide else 31) + (14 if wide else 26)
    pills = list(_pill_rows(project["tech"], text_x, 712 if wide else 604, pill_size))
    rows = pills[-1][2] + 1 if pills else 0
    pills_end = pill_top + rows * (pill_size * 1.9 + 8)
    height = round(max(178, pills_end + 14) if wide else pills_end + 150)
    mine = [p for p in pulls if p["repo"].lower() == project["repo"].lower()]
    merged = sum(1 for p in mine if p["merged"])
    pull_note = (f"{merged} {plural(merged, 'pull request')} merged" if merged
                 else f"{len(mine)} {plural(len(mine), 'pull request')} opened" if mine else "")
    language = main_language(project)
    share = project["languages"].get(language, 0) / (sum(project["languages"].values()) or 1)
    last = f"Last commit {short_date(project['commits'][-1]['date'])}"

    canvas = Canvas(width, height, f"{project['name']}: {describe(project)}")
    background(canvas, theme, glow_at=(0.08, 0.5) if wide else (0.9, 0.2))

    # A small copy of the project's constellation.
    gx, gy, radius = (94, 89, 58) if wide else (546, 92, 62)
    small = dict(project, files=project["files"][:70])
    stars, edges, files = constellation(small, gx, gy, radius, 0.95 if wide else 1.15)
    canvas.add("".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{color(n, theme)}" '
                       f'opacity="0.6"/>' for x, y, r, n in files))
    for a, b in edges:
        (x1, y1, *_), (x2, y2, *_) = stars[a], stars[b]
        canvas.add(f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{color(language, theme)}" '
                   f'stroke-width="1.2" opacity="0.7"/>')
    canvas.add("".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{theme["star"]}"/>'
                       for x, y, r, _ in stars))

    canvas.text(text_x, 52 if wide else 68, wrap(project["name"], "display", name_size, text_width, 1)[0],
                "display", name_size, theme["ink"])
    for i, line in enumerate(description):
        y = 82 + i * 23 if wide else 110 + i * 31
        canvas.text(text_x, y, line, "body", text_size, theme["muted"])
    _pills(canvas, pills, theme, pill_top, pill_size)

    if wide:
        right, bar_x = 954, 754
        _commit_figure(canvas, project, theme, right, 52, 30, 15, "end")
        if pull_note:
            canvas.text(right, 78, pull_note, "body", 14.5, theme["muted"], "end")
        _language_bar(canvas, project, theme, bar_x, 100, right - bar_x)
        canvas.text(bar_x, 130, f"{language} {percent(share)}", "medium", 14.5, theme["ink"])
        canvas.text(right, 154, last, "body", 13.5, theme["muted"], "end")
    else:
        y = height - 76
        _commit_figure(canvas, project, theme, 36, y, 36, 21, "start")
        _language_bar(canvas, project, theme, 344, y - 22, 260)
        canvas.text(344, y + 12, f"{language} {percent(share)}", "medium", 20, theme["ink"])
        canvas.text(36, height - 28, last + (f". {pull_note}" if pull_note else ""), "body", 19, theme["muted"])
    return canvas.svg()
