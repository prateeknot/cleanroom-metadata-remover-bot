"""Tiny JSON-backed translator with English fallback."""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

SUPPORTED_LANGUAGES = ("en", "hi")
DEFAULT_LANGUAGE = "en"
_DIRECTORY = Path(__file__).resolve().parent


class Translator:
    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or _DIRECTORY
        self._catalogs: dict[str, dict[str, str]] = {}
        for language in SUPPORTED_LANGUAGES:
            self._catalogs[language] = self._load(language)

    def _load(self, language: str) -> dict[str, str]:
        path = self.directory / f"{language}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            logger.error("translation catalog missing: %s", path)
            return {}
        except json.JSONDecodeError as exc:
            logger.error("translation catalog %s is invalid JSON: %s", path, exc)
            return {}
        return {str(key): str(value) for key, value in data.items()}

    def has(self, language: str, key: str) -> bool:
        return key in self._catalogs.get(language, {})

    def keys(self, language: str = DEFAULT_LANGUAGE) -> set[str]:
        return set(self._catalogs.get(language, {}))

    def languages(self) -> tuple[str, ...]:
        return SUPPORTED_LANGUAGES

    def normalize(self, language: str | None) -> str:
        code = (language or DEFAULT_LANGUAGE).lower().split("-")[0]
        return code if code in self._catalogs else DEFAULT_LANGUAGE

    def t(self, language: str, key: str, /, **kwargs) -> str:
        code = self.normalize(language)
        template = self._catalogs.get(code, {}).get(key)
        if template is None:
            template = self._catalogs.get(DEFAULT_LANGUAGE, {}).get(key)
        if template is None:
            logger.warning("missing translation key: %s (%s)", key, code)
            return key
        if not kwargs:
            return template
        return template.format(**kwargs)


@lru_cache(maxsize=1)
def get_translator() -> Translator:
    return Translator()
