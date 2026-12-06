import re
from typing import Optional

import requests

from api.http_client import DEFAULT_HEADERS
from logger import logger

GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
TRANSLATE_TIMEOUT = 10
MAX_TRANSLATE_INPUT_CHARS = 2000

PRESERVED_LANGUAGES = {"ru", "en"}
NON_LINGUISTIC_TWITTER_LANGS = {"zxx", "qme", "qam", "qht"}

NON_TRANSLATABLE_TOKEN_RE = re.compile(
    r"https?://\S+|@[A-Za-z0-9_]+|#[A-Za-z0-9_\u0400-\u04FF]+|\$[A-Za-z][A-Za-z0-9_]*"
)


def _normalize_lang(lang: Optional[str]) -> str:
    if not isinstance(lang, str):
        return ""
    return lang.strip().lower().split("-")[0]


def _has_translatable_letters(text: str) -> bool:
    stripped = NON_TRANSLATABLE_TOKEN_RE.sub(" ", text)
    return any(ch.isalpha() for ch in stripped)


def translate_to_russian(text: str) -> tuple[Optional[str], str]:
    """Translate text to Russian using Google Translate, returning (detected_lang, translated_text)."""
    query = text[:MAX_TRANSLATE_INPUT_CHARS] if len(text) > MAX_TRANSLATE_INPUT_CHARS else text
    response = requests.get(
        GOOGLE_TRANSLATE_URL,
        params={
            "client": "gtx",
            "sl": "auto",
            "tl": "ru",
            "dt": "t",
            "q": query,
        },
        headers=DEFAULT_HEADERS,
        timeout=TRANSLATE_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()

    if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
        raise ValueError("Unexpected translation response structure")

    translated_parts = [
        part[0]
        for part in payload[0]
        if isinstance(part, list) and part and isinstance(part[0], str)
    ]
    translated = "".join(translated_parts).strip()
    detected_lang = _normalize_lang(payload[2]) if len(payload) > 2 and isinstance(payload[2], str) else None
    return detected_lang, (translated or text)


def ensure_ru_or_en_caption(text: Optional[str], source_lang: Optional[str] = None) -> Optional[str]:
    """Keep Russian/English text as-is and translate other languages to Russian."""
    if not text:
        return None

    cleaned = text.strip()
    if not cleaned:
        return None

    base_lang = _normalize_lang(source_lang)
    if base_lang in PRESERVED_LANGUAGES or base_lang in NON_LINGUISTIC_TWITTER_LANGS:
        return cleaned

    if not _has_translatable_letters(cleaned):
        return cleaned

    try:
        detected_lang, translated = translate_to_russian(cleaned)
    except Exception as exc:
        logger.warning(f"Failed to translate caption: {exc}")
        return cleaned

    if detected_lang in PRESERVED_LANGUAGES:
        return cleaned

    return translated or cleaned
