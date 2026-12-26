"""Colours, taken from the portfolio: a navy night sky, and a printed star atlas."""

# One fixed colour per language. The order here passed the colour-blindness and
# contrast checks on both backgrounds; every bar also carries its name in text.
LANGUAGE_COLORS = {
    #              night      atlas
    "Kotlin":     ("#9887ef", "#6a4ce2"),
    "JavaScript": ("#d28e05", "#f2a600"),
    "C++":        ("#e24d8b", "#ee7fac"),
    "Python":     ("#0aac23", "#008a17"),
    "TypeScript": ("#338ced", "#257de0"),
    "HTML":       ("#eb6263", "#ec4647"),
    "CSS":        ("#00a888", "#00b894"),
    "Java":       ("#e76624", "#f47230"),
}
OTHER = ("#8793ad", "#7b86a0")

THEMES = {
    "dark": {
        "index": 0, "sky": "#0a1628", "glow": "#152b52", "edge": "#243756", "ink": "#eef3ff",
        "muted": "#9fb0d0", "gold": "#c8a96e", "grid": "#7aaee8", "star": "#ffffff", "track": "#1a2b4a",
    },
    "light": {
        "index": 1, "sky": "#f4f7fd", "glow": "#ffffff", "edge": "#d3ddf0", "ink": "#0d1f4a",
        "muted": "#4f5f88", "gold": "#86652a", "grid": "#0d1f4a", "star": "#0d1f4a", "track": "#e3e9f6",
    },
}


def color(language: str, theme: dict) -> str:
    return LANGUAGE_COLORS.get(language, OTHER)[theme["index"]]
