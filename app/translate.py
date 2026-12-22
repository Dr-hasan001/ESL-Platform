"""Arabic translations of story sentences, story questions and exercise lines.

They are made once on the teacher's laptop (tools/build_translations.py) and shipped in
app/content/translations_ar.json, so pages never call a translation service.
A line with no saved translation simply shows no translate button.
"""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import os
import re
from functools import lru_cache

PATH = os.path.join(os.path.dirname(__file__), "content", "translations_ar.json")

_TAG = re.compile(r"<[^>]+>")
_BLANK = re.compile(r"_{2,}")
_AN = re.compile(r"\b([Aa])\(n\)")
_WS = re.compile(r"\s+")


def source_text(text: str) -> str:
    """The English that is translated: tags removed, blanks shown as '...', a(n) -> a."""
    t = htmllib.unescape(_TAG.sub("", text or ""))
    t = _BLANK.sub("...", t)
    t = _AN.sub(r"\1", t)
    return _WS.sub(" ", t).strip()


def key(text: str) -> str:
    return hashlib.sha1(source_text(text).encode("utf-8")).hexdigest()[:16]


@lru_cache(maxsize=1)
def _table() -> dict:
    try:
        with open(PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def ar(text: str) -> str:
    """Arabic for this English line, or '' when none was made."""
    if not text:
        return ""
    entry = _table().get(key(text))
    return entry["ar"] if entry else ""
