"""Find a word: students search the unit words in Arabic or English while they speak,
and get the word's card with its pronunciation.

Arabic is matched without vowel marks, with alef/hamza, ة/ه and ى/ي unified, and with
a light prefix strip (ي ت ن ا ال), so يأكل, ياكل, أكل and الأكل all find "eat".
"""
from __future__ import annotations

import re
import time

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.book import Book, Unit, Word
from app.models.user import User
from app.routers.deps import allowed_book_numbers, current_user
from app.speech import word_audio_url

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

_AR_MARKS = re.compile("[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_AR_LETTERS = re.compile("[\u0600-\u06FF]")
_AR_UNIFY = str.maketrans("أإآٱىةؤئ", "اااايهوي")
_SPLIT = re.compile(r"\s*(?:/|،|,|;|؛|\bأو\b)\s*")


def norm_ar(s: str) -> str:
    s = _AR_MARKS.sub("", s or "").translate(_AR_UNIFY)
    return re.sub(r"\s+", " ", re.sub(r"[^\u0600-\u06FF\s]", " ", s)).strip()


def stem_ar(token: str) -> str:
    t = token
    if t.startswith("ال") and len(t) > 3:
        t = t[2:]
    elif t[:1] in ("و", "ب", "ل") and t[1:3] == "ال" and len(t) > 4:
        t = t[3:]
    if t[:1] in ("ي", "ت", "ن", "ا") and len(t) > 3:
        t = t[1:]
    return t


def norm_en(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z' -]", " ", (s or "").lower())).strip()


_cache: dict = {"t": 0.0, "rows": []}


def _rows(db: Session) -> list[dict]:
    """All unit words with search keys; refreshed every 10 minutes (words change on deploy)."""
    if _cache["rows"] and time.time() - _cache["t"] < 600:
        return _cache["rows"]
    q = (
        db.query(Word, Unit.unit_number, Unit.id, Book.book_number)
        .join(Unit, Unit.id == Word.unit_id)
        .join(Book, Book.id == Unit.book_id)
    )
    rows = []
    for w, unit_number, unit_id, book_number in q.all():
        glosses = [norm_ar(g) for g in _SPLIT.split(w.arabic_translation or "") if norm_ar(g)]
        rows.append({
            "word": w.word, "pos": w.part_of_speech, "ar": w.arabic_translation, "def": w.definition,
            "ex": w.example, "emoji": w.emoji, "image_url": w.image_url, "deriv": w.derivatives or [],
            "book": book_number, "unit": unit_number, "unit_id": unit_id,
            "_glosses": glosses,
            "_tokens": {t for g in glosses for t in g.split()},
            "_stems": {stem_ar(t) for g in glosses for t in g.split()},
            "_en": norm_en(w.word),
            "_deriv": {norm_en(d) for d in (w.derivatives or []) if isinstance(d, str)},
            "_def": " " + norm_en(w.definition) + " ",
        })
    _cache.update(t=time.time(), rows=rows)
    return rows


def _score_ar(r: dict, q: str) -> int:
    qs = q.split()
    if q in r["_glosses"]:
        return 100
    if len(qs) == 1:
        if q in r["_tokens"]:
            return 90
        if stem_ar(q) in r["_stems"] and len(stem_ar(q)) >= 2:
            return 80
    if len(q) >= 2 and any(g.startswith(q) for g in r["_glosses"]):
        return 60
    if len(q) >= 3 and any(q in g for g in r["_glosses"]):
        return 40
    if len(qs) > 1 and all(stem_ar(t) in r["_stems"] or t in r["_tokens"] for t in qs):
        return 70
    return 0


def _score_en(r: dict, q: str) -> int:
    if q == r["_en"]:
        return 100
    if q in r["_deriv"]:
        return 85
    if r["_en"].startswith(q):
        return 75 if len(q) >= 2 else 0
    if len(q) >= 4 and q in r["_en"]:
        return 50
    if len(q) >= 3 and any(d.startswith(q) for d in r["_deriv"]):
        return 45
    if len(q) >= 4 and f" {q} " in r["_def"]:
        return 20
    return 0


def search(db: Session, query: str, limit: int = 12, books: set[int] | None = None) -> list[dict]:
    arabic = bool(_AR_LETTERS.search(query or ""))
    q = norm_ar(query) if arabic else norm_en(query)
    if not q:
        return []
    score = _score_ar if arabic else _score_en
    hits = [(score(r, q), r) for r in _rows(db) if books is None or r["book"] in books]
    hits = sorted((h for h in hits if h[0] > 0), key=lambda h: (-h[0], h[1]["book"], h[1]["unit"]))
    out = []
    for s, r in hits[:limit]:
        item = {k: v for k, v in r.items() if not k.startswith("_")}
        item["audio"] = word_audio_url(r["word"])
        out.append(item)
    return out


@router.get("/api/words/search")
async def api_search(q: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    return {"q": q, "results": search(db, q[:60], books=allowed_book_numbers(user))}


@router.get("/words")
async def words_page(request: Request, q: str = "", user: User = Depends(current_user)):
    return templates.TemplateResponse("student/words.html", {"request": request, "user": user, "q": q[:60]})
