"""Reads everything the profile shows straight from the GitHub API.

Nothing about the projects is typed by hand: repositories, commits, pull
requests, languages and libraries all come from here.
"""
from __future__ import annotations

import base64
from datetime import date, datetime, time as dt_time, timedelta, timezone
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from detect import (app_name, is_android, is_build_file, language_of, notebook_code_size, readme_summary,
                    tech_stack)

API = "https://api.github.com"


class GitHub:
    def __init__(self, token: str | None):
        self.token = token

    def request(self, url: str):
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "profile-readme",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        for attempt in range(1, 5):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as reply:
                    return json.load(reply), reply.headers
            except urllib.error.HTTPError as error:
                wait = _seconds_to_wait(error, attempt)
                if wait is None or attempt == 4:
                    raise
                time.sleep(wait)

    def graphql(self, query: str, variables: dict):
        """Run a GitHub GraphQL query using the workflow token."""
        headers = {
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "profile-readme",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        payload = json.dumps({"query": query, "variables": variables}).encode()
        request = urllib.request.Request(API + "/graphql", data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=30) as reply:
            result = json.load(reply)
        if result.get("errors"):
            raise RuntimeError("GitHub contribution calendar query failed: " +
                               "; ".join(error.get("message", "Unknown GraphQL error")
                                         for error in result["errors"]))
        return result["data"]

    def get(self, path: str, **params):
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.request(API + path + query)[0]

    def pages(self, path: str, **params):
        """Every page of a list endpoint."""
        url = f"{API}{path}?{urllib.parse.urlencode({'per_page': 100, **params})}"
        while url:
            data, headers = self.request(url)
            yield data
            url = next((part.split(";")[0].strip(" <>") for part in headers.get("Link", "").split(",")
                        if 'rel="next"' in part), None)


def _seconds_to_wait(error: urllib.error.HTTPError, attempt: int) -> float | None:
    if error.code >= 500:
        return 2 ** attempt
    if error.code not in (403, 429):
        return None
    if error.headers.get("Retry-After"):
        return int(error.headers["Retry-After"])
    if error.headers.get("X-RateLimit-Remaining") == "0":
        wait = int(error.headers["X-RateLimit-Reset"]) - time.time() + 2
        return wait if wait <= 900 else None
    return None


def collect(github: GitHub, config: dict, previous: dict | None) -> dict:
    user = config["user"]
    emails = {e.lower() for e in config.get("emails", [])}
    # Commits and notebooks never change once written, so earlier results are reused.
    before = (previous or {}).get("projects", [])
    known = {c["sha"]: c for p in before for c in p["commits"] if "touched" in c}
    notebooks = {f[3]: f[2] for p in before for f in p["files"] if len(f) == 4}

    contribution_days = _contribution_days(github, user)
    pulls = [i for page in github.pages("/search/issues", q=f"author:{user} is:pr") for i in page["items"]]
    searched = [i for page in github.pages("/search/commits", q=f"author:{user}") for i in page["items"]]

    names = {r["full_name"] for page in github.pages(f"/users/{user}/repos", type="owner")
             for r in page if not r["fork"]}
    names.update(config.get("include", []))
    names.update(i["repository"]["full_name"] for i in searched)
    names.update(i["repository_url"].split("/repos/", 1)[1] for i in pulls)

    skip = {n.lower() for n in config.get("exclude", [])} | {f"{user}/{user}".lower()}
    projects, seen = [], set()
    for name in sorted(names, key=str.lower):
        if name.lower() in skip or name.lower() in seen:
            continue
        seen.add(name.lower())
        try:
            project = _project(github, name, user, emails, known, notebooks)
        except urllib.error.HTTPError as error:
            if error.code not in (404, 409, 451):  # gone, empty or blocked
                raise
            print(f"skipped {name}: HTTP {error.code}", file=sys.stderr)
            continue
        if project:
            projects.append(project)

    projects.sort(key=lambda p: (p["commits"][-1]["date"], p["repo"]), reverse=True)
    return {
        "projects": projects,
        "contribution_days": contribution_days,
        "pulls": sorted(
            ({"repo": i["repository_url"].split("/repos/", 1)[1], "number": i["number"],
              "merged": bool(i.get("pull_request", {}).get("merged_at")), "open": i["state"] == "open"}
             for i in pulls),
            key=lambda p: (p["repo"].lower(), p["number"])),
    }


def _contribution_days(github: GitHub, user: str) -> list[str]:
    """Get GitHub's own contribution calendar, including issues, PRs, reviews and commits."""
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    created = date.fromisoformat(github.get(f"/users/{user}")["created_at"][:10])
    today = date.today()
    active = set()
    for year in range(created.year, today.year + 1):
        # GitHub limits each contributionsCollection query to a one-year window.
        for window_start, window_end in (
            (date(year, 1, 1), date(year, 7, 1)),
            (date(year, 7, 1), date(year + 1, 1, 1)),
        ):
            start_day = max(created, window_start)
            end_day = min(today + timedelta(days=1), window_end)
            if start_day >= end_day:
                continue
            from_dt = datetime.combine(start_day, dt_time.min, tzinfo=timezone.utc)
            to_dt = datetime.combine(end_day, dt_time.min, tzinfo=timezone.utc)
            data = github.graphql(query, {
                "login": user,
                "from": from_dt.isoformat().replace("+00:00", "Z"),
                "to": to_dt.isoformat().replace("+00:00", "Z"),
            })
            account = data.get("user")
            if account is None:
                raise RuntimeError(f"GitHub user {user!r} was not found in the contribution calendar.")
            weeks = account["contributionsCollection"]["contributionCalendar"]["weeks"]
            for week in weeks:
                for day in week["contributionDays"]:
                    if day["contributionCount"] > 0 and start_day.isoformat() <= day["date"] < end_day.isoformat():
                        active.add(day["date"])
    return sorted(active)

def _short(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:10]


def _project(github: GitHub, name: str, user: str, emails: set, known: dict, notebooks: dict) -> dict | None:
    repo = github.get(f"/repos/{name}")
    full, branch = repo["full_name"], repo["default_branch"]
    own = repo["owner"]["login"].lower() == user.lower()

    commits = []
    for page in github.pages(f"/repos/{full}/commits"):
        commits += page
        if len(commits) > 1000 and not own:
            return None  # a big open-source project he contributed to, not one of his own
    commits = [c for c in commits if len(c["parents"]) < 2]  # merge commits don't count
    mine = [c for c in commits
            if (c.get("author") or {}).get("login", "").lower() == user.lower()
            or c["commit"]["author"]["email"].lower() in emails]
    if not mine:
        return None
    history = [known.get(c["sha"]) or _commit_facts(github, full, c["sha"], c["commit"]["author"]["date"])
               for c in mine]

    tree = github.get(f"/repos/{full}/git/trees/{urllib.parse.quote(branch)}", recursive=1)["tree"]
    blobs = {e["path"]: e for e in tree if e["type"] == "blob"}
    paths = list(blobs)
    shared = len(mine) < len(commits)
    if shared:  # other people's work is in here too: describe the part I worked on
        touched = {digest for commit in history for digest in commit["touched"]}
        paths = [p for p in paths if _short(p) in touched]

    build_files = sorted((p for p in paths if is_build_file(p)), key=lambda p: (p.count("/"), p))[:30]
    texts = {}
    for path in build_files:
        texts[path] = _decode(github.get(f"/repos/{full}/contents/{urllib.parse.quote(path)}", ref=branch))

    files, languages = [], {}
    for path in sorted(paths):
        language = language_of(path)
        if not language:
            continue
        blob, size = blobs[path]["sha"][:12], blobs[path].get("size", 0)
        if path.endswith(".ipynb"):
            size = notebooks.get(blob)
            if size is None:
                size = notebook_code_size(_decode(github.get(f"/repos/{full}/git/blobs/{blobs[path]['sha']}")))
        files.append([_short(path), language, size, blob])
        languages[language] = languages.get(language, 0) + size
    files.sort()  # by path hash, so any sample of them is spread across the project

    description = (repo.get("description") or "").strip()
    if not description:
        try:
            description = readme_summary(_decode(github.get(f"/repos/{full}/readme")))
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise

    title = readable(repo["name"])
    return {
        "repo": full,
        "url": repo["html_url"],
        "name": (app_name(texts) or title) if len(title) > 22 else title,
        "description": description,
        "own": own,
        "shared": shared,
        "android": is_android(paths),
        "tech": tech_stack(paths, texts),
        "languages": languages,
        "files": files,
        "commits": sorted(history, key=lambda c: (c["date"], c["sha"])),
        "total_commits": len(commits),
    }


def _decode(reply: dict) -> str:
    data = base64.b64decode(reply["content"])
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):  # some editors on Windows save UTF-16
        return data.decode("utf-16", "replace")
    return data.decode("utf-8-sig", "replace")


def _commit_facts(github: GitHub, repo: str, sha: str, date: str) -> dict:
    """How many lines of source a commit changed, and which files it touched."""
    changed, touched = 0, []
    for page in github.pages(f"/repos/{repo}/commits/{sha}"):
        for file in page.get("files", []):
            touched.append(_short(file["filename"]))
            if language_of(file["filename"]):
                changed += file["additions"] + file["deletions"]
    return {"sha": sha, "date": date, "changed": changed, "touched": touched}


ACRONYMS = {"ai": "AI", "api": "API", "dip": "DIP", "dsa": "DSA", "gpa": "GPA", "ui": "UI", "xml": "XML"}


def readable(repo_name: str) -> str:
    """"library_java_project" reads as "Library Java Project"."""
    words = [w for w in repo_name.replace("_", "-").split("-") if w]
    out = []
    for i, word in enumerate(words):
        lower = word.lower()
        if lower in ACRONYMS:
            out.append(ACRONYMS[lower])
        elif i and lower in {"a", "an", "and", "of", "the"}:
            out.append(lower)
        elif word.islower() or word.isupper():
            out.append(word.capitalize())
        else:
            out.append(word[0].upper() + word[1:])
    return " ".join(out)
