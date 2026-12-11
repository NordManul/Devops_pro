"""Локальные темы доменов из справочника UT1."""

import gzip
import json
from functools import lru_cache
from pathlib import Path

CATALOG = Path(__file__).with_name("data") / "domain-categories.json.gz"


@lru_cache(maxsize=1)
def _load_categories() -> dict[str, list[str]]:
    with gzip.open(CATALOG, "rt", encoding="utf-8") as source:
        return json.load(source)["hosts"]


def classify_host(host: str) -> str:
    """Выбирает наиболее конкретную запись для хоста или его родителя."""
    try:
        labels = host.rstrip(".").lower().encode("idna").decode("ascii").split(".")
    except UnicodeError:
        return "other"
    categories = _load_categories()
    for start in range(len(labels) - 1):
        themes = categories.get(".".join(labels[start:]))
        if themes:
            return themes[0] if len(themes) == 1 else "other"
    return "other"
