"""Rebuild the profile page from what is in the repositories.

    python generator/build.py                      # read GitHub (needs GITHUB_TOKEN)
    python generator/build.py --snapshot data/snapshot.json   # redraw offline
"""
from __future__ import annotations

import argparse
import json
import os
import re
import tomllib
from datetime import date, datetime
from html import escape
from zoneinfo import ZoneInfo
from pathlib import Path

from collect import GitHub, collect
from panels import (draw_activity, draw_experience, draw_languages, draw_project, headline_figures,
                    language_shares, percent, short_date)
from sky import arrange, charted, draw_sky, footer, weight
from theme import THEMES

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LAYOUT_NAMES = ("wide", "tall")
CARDS = 6


def slug(project: dict) -> str:
    name = project["repo"].split("/", 1)[1] if project["own"] else project["repo"]
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def featured(projects: list, config: dict) -> list:
    """The projects that get a card: those named in config.toml, then the largest."""
    by_name = {p["repo"].lower(): p for p in projects}
    chosen = [by_name[n.lower()] for n in config.get("featured", []) if n.lower() in by_name]
    rest = sorted((p for p in projects if p not in chosen), key=lambda p: (-weight(p), p["repo"]))
    return (chosen + rest)[:CARDS]


def ordered(projects: list, config: dict) -> list:
    """Featured projects first, so their names lead wherever projects are listed."""
    cards = featured(projects, config)
    return cards + [p for p in projects if p not in cards]


def artwork(snapshot: dict, config: dict, today: date) -> dict[str, str]:
    """Every SVG on the page, by file name."""
    projects, pulls = snapshot["projects"], snapshot["pulls"]
    cards = featured(projects, config)
    files = {}
    for layout in LAYOUT_NAMES:
        chart = charted(projects, cards, layout)
        arranged = arrange(chart, layout, footer(projects, len(chart), layout)[2])
        for mode, theme in THEMES.items():
            end = f"{layout}-{mode}.svg"
            files[f"sky-{end}"] = draw_sky(projects, config, theme, layout, arranged)
            files[f"activity-{end}"] = draw_activity(
                projects, pulls, theme, layout, today, config.get("timezone", "Africa/Cairo"),
                snapshot.get("contribution_days", []))
            files[f"languages-{end}"] = draw_languages(ordered(projects, config), theme, layout)
            files[f"experience-{end}"] = draw_experience(theme, layout)
            for project in cards:
                files[f"project-{slug(project)}-{end}"] = draw_project(project, pulls, theme, layout)
    return files


def picture(stem: str, alt: str) -> str:
    small, dark = "(max-width: 700px)", "(prefers-color-scheme: dark)"
    return (f"<picture>\n"
            f'  <source media="{small} and {dark}" srcset="assets/{stem}-tall-dark.svg">\n'
            f'  <source media="{small}" srcset="assets/{stem}-tall-light.svg">\n'
            f'  <source media="{dark}" srcset="assets/{stem}-wide-dark.svg">\n'
            f'  <img src="assets/{stem}-wide-light.svg" width="100%" alt="{escape(alt)}">\n'
            f"</picture>")


def page(snapshot: dict, config: dict, today: date) -> str:
    projects, pulls = snapshot["projects"], snapshot["pulls"]
    timezone_name = config.get("timezone", "Africa/Cairo")
    figures = ", ".join(
        f"{value} {label}" for value, label in headline_figures(projects, pulls, today, timezone_name, snapshot.get("contribution_days", [])))
    languages = ", ".join(f"{name} {percent(share)}"
                          for name, share, _ in language_shares(ordered(projects, config)))

    cards = "\n\n".join(
        f'<a href="{p["url"]}">\n{picture("project-" + slug(p), p["name"] + " on GitHub")}\n</a>'
        for p in featured(projects, config))

    rows = ["| Project | My commits | Languages | Built with | Last commit |", "|---|--:|---|---|---|"]
    for p in projects:
        mine = len(p["commits"])
        commits = f'{mine} of {p["total_commits"]}' if p["shared"] else str(mine)
        used = sorted(p["languages"], key=lambda k: (-p["languages"][k], k))
        rows.append(f'| [{p["name"]}]({p["url"]}) | {commits} | {", ".join(used)} | '
                    f'{", ".join(p["tech"])} | {short_date(p["commits"][-1]["date"])} |')

    parts = {
        "sky": picture("sky", f"{config['name']}, {config['tagline']} A star chart with one "
                              f"constellation for each project and one bright star for each commit."),
        "activity": picture("activity", figures),
        "languages": picture("languages", "Languages across my projects: " + languages),
        "experience": picture("experience", "Professional experience at DEPI: Android development using Kotlin, Jetpack Compose, MVVM, Firebase, Retrofit, Room and Coroutines."),
        "projects": cards,
        "count": str(len(projects)),
        "table": "\n".join(rows) + f"\n\n{figures}.\n\nLanguages: {languages}.",
        **config["links"],
    }
    template = (HERE / "template.md").read_text(encoding="utf-8")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: parts[m.group(1)], template)


def dump(snapshot: dict) -> str:
    """JSON with one project per line, to keep the file small and its diffs readable."""
    def compact(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    rows = ",\n".join(compact(p) for p in snapshot["projects"])
    return f'{{"projects":[\n{rows}\n],\n"contribution_days":{compact(snapshot.get("contribution_days", []))},"pulls":{compact(snapshot["pulls"])}}}\n'


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="redraw from a saved snapshot, without the network")
    args = parser.parse_args()

    config = tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
    config["user"] = os.environ.get("PROFILE_USER") or config["user"]
    saved = ROOT / "data" / "snapshot.json"
    if args.snapshot:
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
    else:
        previous = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else None
        snapshot = collect(GitHub(os.environ.get("GITHUB_TOKEN")), config, previous)
    if not snapshot["projects"]:
        raise SystemExit("No projects with your commits were found, so the page was left as it is.")

    today = datetime.now(ZoneInfo(config.get("timezone", "Africa/Cairo"))).date()
    files = artwork(snapshot, config, today)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    for stale in assets.glob("*.svg"):
        if stale.name not in files:
            stale.unlink()
    for name, svg in files.items():
        (assets / name).write_text(svg, encoding="utf-8")
    (ROOT / "README.md").write_text(page(snapshot, config, today), encoding="utf-8")
    if not args.snapshot:
        saved.parent.mkdir(exist_ok=True)
        saved.write_text(dump(snapshot), encoding="utf-8")

    commits = sum(len(p["commits"]) for p in snapshot["projects"])
    print(f"::notice title=Profile page::{len(snapshot['projects'])} projects, {commits} commits, "
          f"{len(snapshot['pulls'])} pull requests, {len(files)} images")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Puts the reason on the run's summary page, not only in the log.
        print(f"::error title=Profile page::{type(error).__name__}: {error} {getattr(error, 'url', '')}")
        raise
