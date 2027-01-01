import logging
from pathlib import Path

import yaml

ALMOST_CIS_LANGUAGES = [
    "uk",
    "ru",
    "bg",
    "be",
    "sr",
    "hr",
    "bs",
    "mk",
    "sl",
    "kz",
    "ky",
    "tg",
    "tt",
    "uz",
    "mn",
    "az",
]


def load() -> dict[str, dict[str, str]]:
    localizations: dict[str, dict[str, str]] = {}
    for path in (Path(__file__).parent.parent / "static/localization").glob("*.yml"):
        localizations |= yaml.safe_load(path.read_text())
    logging.debug(f"Loaded {len(localizations)} localization strings.")
    return localizations


def t(key: str, lang: str | None) -> str:
    texts = localizations[key]
    if lang in texts:
        return texts[lang]
    return texts["ru" if lang in ALMOST_CIS_LANGUAGES and "ru" in texts else "en"]


localizations = load()
