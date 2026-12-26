"""Works out languages, libraries and a description from a repository's files."""
from __future__ import annotations

import html
import json
import re
import tomllib

LANGUAGES = {
    ".kt": "Kotlin", ".kts": "Kotlin", ".java": "Java", ".js": "JavaScript", ".jsx": "JavaScript",
    ".mjs": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript", ".css": "CSS", ".scss": "SCSS",
    ".html": "HTML", ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++", ".h": "C++", ".c": "C",
    ".py": "Python", ".ipynb": "Python", ".dart": "Dart", ".swift": "Swift", ".go": "Go", ".rs": "Rust", ".php": "PHP",
}
SKIPPED_DIRS = {"node_modules", "build", "dist", "out", "vendor", "generated", ".gradle", ".idea", ".next"}

# Shown in this order. A library is listed only when a build file really depends on it.
GRADLE = [
    ("Jetpack Compose", "androidx.compose"),
    ("Navigation", "androidx.navigation:"),
    ("Hilt", "com.google.dagger:hilt"),
    ("Koin", "io.insert-koin:"),
    ("Retrofit", "com.squareup.retrofit2:"),
    ("Ktor", "io.ktor:"),
    ("OkHttp", "com.squareup.okhttp3:"),
    ("Room", "androidx.room:"),
    ("DataStore", "androidx.datastore:"),
    ("Firebase Auth", "com.google.firebase:firebase-auth"),
    ("Firestore", "com.google.firebase:firebase-firestore"),
    ("Coil", "io.coil-kt"),
    ("Glide", "com.github.bumptech.glide:"),
    ("Coroutines", "org.jetbrains.kotlinx:kotlinx-coroutines"),
    ("Gson", "com.google.code.gson:"),
]
NPM = [
    ("React", "react"), ("Next.js", "next"), ("Vue", "vue"), ("Vite", "vite"),
    ("Tailwind CSS", "tailwindcss"), ("Framer Motion", "framer-motion"), ("GSAP", "gsap"),
    ("Three.js", "three"), ("Express", "express"),
]


def _skipped(path: str) -> bool:
    return any(part in SKIPPED_DIRS for part in path.split("/")[:-1])


def language_of(path: str) -> str | None:
    if _skipped(path) or path.endswith((".min.js", ".min.css")):
        return None
    name = path.rsplit("/", 1)[-1]
    return LANGUAGES.get(name[name.rfind("."):].lower()) if "." in name else None


def is_build_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    if _skipped(path):
        return False
    return (name in {"build.gradle", "build.gradle.kts", "libs.versions.toml", "package.json"}
            or path.endswith("src/main/res/values/strings.xml"))


def _key(alias: str) -> str:
    return re.sub(r"[-_.]+", ".", alias)


def _gradle_dependencies(texts: dict[str, str]) -> set[str]:
    """The group:name of every dependency the modules actually declare."""
    libraries, bundles = {}, {}
    for path, text in texts.items():
        if not path.endswith("libs.versions.toml"):
            continue
        try:
            catalog = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            continue
        for alias, entry in catalog.get("libraries", {}).items():
            if isinstance(entry, str):
                libraries[_key(alias)] = ":".join(entry.split(":")[:2])
            elif "module" in entry:
                libraries[_key(alias)] = entry["module"]
            elif "group" in entry:
                libraries[_key(alias)] = f'{entry["group"]}:{entry.get("name", "")}'
        for alias, members in catalog.get("bundles", {}).items():
            bundles[_key(alias)] = [_key(m) for m in members]

    found = set()
    for path, text in texts.items():
        if not path.endswith(("build.gradle", "build.gradle.kts")):
            continue
        code = re.sub(r"(?m)^\s*//.*$", "", re.sub(r"/\*.*?\*/", "", text, flags=re.S))
        for alias in re.findall(r"\blibs\.([A-Za-z0-9_.]+)", code):
            alias = _key(alias).strip(".")
            if alias.startswith("bundles."):
                found.update(libraries.get(m, "") for m in bundles.get(alias[8:], []))
            elif alias in libraries:
                found.add(libraries[alias])
        found.update(re.findall(r"""["']([A-Za-z][\w.-]+:[\w.-]+)(?::[^"']*)?["']""", code))
    return found


def tech_stack(paths: list[str], texts: dict[str, str]) -> list[str]:
    paths = [p for p in paths if not _skipped(p)]
    gradle = _gradle_dependencies(texts)
    found = [label for label, prefix in GRADLE if any(d.startswith(prefix) for d in gradle)]

    npm: set[str] = set()
    for path, text in texts.items():
        if path.endswith("package.json"):
            try:
                package = json.loads(text)
            except json.JSONDecodeError:
                continue
            npm.update(package.get("dependencies", {}), package.get("devDependencies", {}))
    found += [label for label, name in NPM if name in npm]

    if any(re.search(r"(^|/)res/layout[^/]*/[^/]+\.xml$", p) for p in paths):
        found.insert(0, "XML layouts")
    if any(p.endswith(("ViewModel.kt", "ViewModel.java")) for p in paths):
        found.insert(min(len(found), 1), "MVVM")
    return found


def is_android(paths: list[str]) -> bool:
    return any(p.endswith("AndroidManifest.xml") and not _skipped(p) for p in paths)


def app_name(texts: dict[str, str]) -> str | None:
    """The name the Android app shows on the home screen, if it has a real one."""
    for path, text in sorted(texts.items()):
        if path.endswith("res/values/strings.xml"):
            match = re.search(r'<string\s+name="app_name"[^>]*>([^<]+)</string>', text)
            if match:
                name = html.unescape(match.group(1)).strip().strip('"').replace("\\'", "'")
                if name and name.lower() not in {"my application", "app"} and not name.startswith("@"):
                    return name.title() if name.isupper() else name
    return None


def notebook_code_size(text: str) -> int:
    """Bytes of code in a notebook. Saved output (plots, tables) is not code."""
    try:
        cells = json.loads(text)["cells"]
        return sum(len("".join(c.get("source", "")).encode()) for c in cells if c.get("cell_type") == "code")
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return 0


# Sentences that project templates put in a README; they say nothing about the project.
_TEMPLATE = re.compile(r"template provides|bootstrapped with|new React Native|Kotlin Multiplatform|"
                       r"getting started|npm (run|install|start)|welcome to|TODO", re.I)


def readme_summary(text: str, limit: int = 150) -> str:
    """The first sentence of real prose in a README, if there is one."""
    text = re.sub(r"(?s)<!--.*?-->|```.*?```", "", text)
    for block in re.split(r"\n\s*\n", text):
        line = " ".join(block.split())
        if not line or line.startswith(("#", "!", "<", "|", "- ", "* ", "+ ", ">", "[!", "`", "=", "---")):
            continue
        line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)
        line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"<[^>]+>|[*_`]", "", line).strip()
        if len(line) < 25 or re.match(r"\d+[.)] ", line) or _TEMPLATE.search(line):
            continue
        sentence = re.split(r"(?<=[.!?])\s", line)[0]
        if len(sentence) > limit:
            sentence = sentence[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        return sentence
    return ""
