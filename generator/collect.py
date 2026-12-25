"""Reads everything the profile shows straight from the GitHub API.

Nothing about the projects is typed by hand: repositories, commits, pull
requests, languages and libraries all come from here.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from detect import app_name, is_android, is_build_file, language_of, tech_stack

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
    # A commit never changes, so sizes fetched on an earlier run can be reused.
    known = {c["sha"]: c for p in (previous or {}).get("projects", []) for c in p["commits"]}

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
            project = _project(github, name, user, emails, known)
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
        "pulls": sorted(
            ({"repo": i["repository_url"].split("/repos/", 1)[1], "number": i["number"],
              "merged": bool(i.get("pull_request", {}).get("merged_at")), "open": i["state"] == "open"}
             for i in pulls),
            key=lambda p: (p["repo"].lower(), p["number"])),
    }


def _project(github: GitHub, name: str, user: str, emails: set, known: dict) -> dict | None:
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

    tree = github.get(f"/repos/{full}/git/trees/{urllib.parse.quote(branch)}", recursive=1)["tree"]
    sizes = {e["path"]: e.get("size", 0) for e in tree if e["type"] == "blob"}
    paths = list(sizes)
    build_files = sorted((p for p in paths if is_build_file(p)), key=lambda p: (p.count("/"), p))[:30]
    texts = {}
    for path in build_files:
        content = github.get(f"/repos/{full}/contents/{urllib.parse.quote(path)}", ref=branch)["content"]
        texts[path] = base64.b64decode(content).decode("utf-8", "replace")

    history = [known.get(c["sha"]) or _commit_size(github, full, c["sha"], c["commit"]["author"]["date"])
               for c in mine]
    return {
        "repo": full,
        "url": repo["html_url"],
        "name": app_name(texts) or readable(repo["name"]),
        "description": (repo.get("description") or "").strip(),
        "own": own,
        "android": is_android(paths),
        "tech": tech_stack(paths, texts),
        "languages": github.get(f"/repos/{full}/languages"),
        "files": sorted([hashlib.sha1(p.encode()).hexdigest()[:10], language_of(p), sizes[p]]
                        for p in paths if language_of(p)),
        "commits": sorted(history, key=lambda c: (c["date"], c["sha"])),
        "total_commits": len(commits),
    }


def _commit_size(github: GitHub, repo: str, sha: str, date: str) -> dict:
    """Lines added and changed in source files; lock files and assets don't count."""
    added = changed = 0
    for page in github.pages(f"/repos/{repo}/commits/{sha}"):
        for file in page.get("files", []):
            if language_of(file["filename"]):
                added += file["additions"]
                changed += file["additions"] + file["deletions"]
    return {"sha": sha, "date": date, "added": added, "changed": changed}


def readable(repo_name: str) -> str:
    words = [w for w in repo_name.replace("_", "-").split("-") if w]
    if len(words) > 1 and words[-1].lower() == "app":
        words.pop()
    small = {"a", "an", "and", "of", "the"}
    return " ".join(
        w.lower() if i and w.lower() in small else w.title() if w.islower() or w.isupper() else w
        for i, w in enumerate(words))
