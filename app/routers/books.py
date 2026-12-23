import json
import os
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.book import Book, Unit, Word, UnitProgress, UnitStory
from app.models.user import User
from app.routers.deps import allowed_book_numbers, current_user, require_book
from app.speech import split_story, word_audio_url
from app.translate import ar


def _assert_level(book: Book, user: User):
    """A student opens only the books they bought (users.allowed_books); empty = all."""
    require_book(user, book.book_number)

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


# ── HTML pages ───────────────────────────────────────────────────────────────

@router.get("/books")
async def bookshelf_page(request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    # Show the full 6-book library to every student (no CEFR filter)
    books = db.query(Book).order_by(Book.book_number).all()
    return templates.TemplateResponse("student/bookshelf.html", {
        "request": request, "books": books, "user": user, "allowed": allowed_book_numbers(user)})


@router.get("/books/{book_id}")
async def units_page(book_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    _assert_level(book, user)
    units = db.query(Unit).filter(Unit.book_id == book_id).order_by(Unit.unit_number).all()

    # Attach progress per unit
    progress_map = {}
    if units:
        unit_ids = [u.id for u in units]
        rows = db.query(UnitProgress).filter(
            UnitProgress.user_id == user.id,
            UnitProgress.unit_id.in_(unit_ids),
        ).all()
        progress_map = {r.unit_id: r for r in rows}

    return templates.TemplateResponse("student/units.html", {
        "request": request, "book": book, "units": units, "progress_map": progress_map, "user": user,
    })


def _serialize_words(words):
    return [
        {
            "id": w.id,
            "position": w.position,
            "word": w.word,
            "emoji": w.emoji,
            "image_url": w.image_url,
            "pos": w.part_of_speech,
            "def": w.definition,
            "ex": w.example,
            "ar": w.arabic_translation,
            "deriv": w.derivatives or [],
            "audio": word_audio_url(w.word),
        }
        for w in words
    ]


@router.get("/units/{unit_id}/study")
async def study_page(unit_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found.")
    _assert_level(db.query(Book).filter(Book.id == unit.book_id).first(), user)
    words = db.query(Word).filter(Word.unit_id == unit_id).order_by(Word.position).all()
    progress = db.query(UnitProgress).filter(UnitProgress.user_id == user.id, UnitProgress.unit_id == unit_id).first()
    cards_seen = progress.cards_seen if progress else []
    return templates.TemplateResponse("student/study.html", {
        "request": request, "unit": unit, "words": words,
        "words_json": _serialize_words(words), "cards_seen": cards_seen, "user": user,
    })


@router.get("/quiz/create")
async def quiz_create_page(request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    # Show the full 6-book library to every student (no CEFR filter)
    books = db.query(Book).order_by(Book.book_number).all()
    books_with_units = []
    allowed = allowed_book_numbers(user)
    for b in books:
        if allowed is not None and b.book_number not in allowed:
            continue
        units = (
            db.query(Unit)
            .filter(Unit.book_id == b.id)
            .order_by(Unit.unit_number)
            .all()
        )
        units_with_counts = []
        for u in units:
            wc = db.query(Word).filter(Word.unit_id == u.id).count()
            if wc > 0:
                units_with_counts.append({"id": u.id, "number": u.unit_number, "title": u.title, "word_count": wc})
        if units_with_counts:
            books_with_units.append({"book": b, "units": units_with_counts})
    return templates.TemplateResponse("student/quiz_create.html", {
        "request": request, "books_with_units": books_with_units, "user": user,
    })


@router.get("/quiz/custom")
async def quiz_custom_page(
    request: Request,
    units: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    try:
        unit_ids = [int(x) for x in units.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid units parameter.")
    if not unit_ids:
        raise HTTPException(status_code=400, detail="No units selected.")

    selected_units = (
        db.query(Unit)
        .filter(Unit.id.in_(unit_ids))
        .order_by(Unit.unit_number)
        .all()
    )
    # Enforce CEFR level
    for u in selected_units:
        book = db.query(Book).filter(Book.id == u.book_id).first()
        _assert_level(book, user)

    words = (
        db.query(Word)
        .filter(Word.unit_id.in_(unit_ids))
        .all()
    )
    return templates.TemplateResponse("student/quiz_custom.html", {
        "request": request,
        "selected_units": selected_units,
        "words": words,
        "words_json": _serialize_words(words),
        "user": user,
    })


@router.get("/units/{unit_id}/quiz")
async def quiz_page(unit_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found.")
    _assert_level(db.query(Book).filter(Book.id == unit.book_id).first(), user)
    words = db.query(Word).filter(Word.unit_id == unit_id).order_by(Word.position).all()
    progress = db.query(UnitProgress).filter(UnitProgress.user_id == user.id, UnitProgress.unit_id == unit_id).first()
    quiz_revealed = progress.quiz_revealed if progress else []
    return templates.TemplateResponse("student/quiz.html", {
        "request": request, "unit": unit, "words": words,
        "words_json": _serialize_words(words), "quiz_revealed": quiz_revealed, "user": user,
    })


@router.get("/units/{unit_id}/story")
async def story_page(unit_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found.")
    _assert_level(db.query(Book).filter(Book.id == unit.book_id).first(), user)
    words = db.query(Word).filter(Word.unit_id == unit_id).order_by(Word.position).all()
    progress = db.query(UnitProgress).filter(UnitProgress.user_id == user.id, UnitProgress.unit_id == unit_id).first()
    story_score = progress.story_score if progress else None
    unit_story = db.query(UnitStory).filter(UnitStory.unit_id == unit_id).first()
    return templates.TemplateResponse("student/story.html", {
        "request": request, "unit": unit, "words": words,
        "words_json": _serialize_words(words), "story_score": story_score, "user": user,
        "story_html": split_story(unit_story.story_html)[0] if unit_story and unit_story.story_html else None,
        "story_title": unit_story.story_title if unit_story else None,
        "story_questions": [
            {**q, "ar": ar(q.get("q") or q.get("question_text") or "")}
            for q in (unit_story.story_questions or [])
        ] if unit_story else [],
    })


@lru_cache(maxsize=8)
def _book_exercises(book_number: int) -> dict:
    """Unit exercises ship as static JSON in app/content (built by
    tools/build_book{N}_exercises.py). Missing file = no exercises yet."""
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "content", f"book{book_number}_exercises.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@router.get("/units/{unit_id}/exercises")
async def exercises_page(unit_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found.")
    book = db.query(Book).filter(Book.id == unit.book_id).first()
    _assert_level(book, user)
    data = _book_exercises(book.book_number).get(str(unit.unit_number), {})
    return templates.TemplateResponse("student/exercises.html", {
        "request": request, "unit": unit, "user": user,
        "sections": [
            {**sec, "title_ar": ar(sec.get("title", "")),
             "items": [{**it, "ar": ar(it.get("text", ""))} for it in sec.get("items", [])]}
            for sec in data.get("sections", [])
        ],
    })


# ── API ──────────────────────────────────────────────────────────────────────

@router.get("/api/books")
async def api_books(db: Session = Depends(get_db), user: User = Depends(current_user)):
    # Show the full 6-book library to every student (no CEFR filter)
    books = db.query(Book).order_by(Book.book_number).all()
    allowed = allowed_book_numbers(user)
    return [{"id": b.id, "title": b.title, "cefr_level": b.cefr_level, "cover_color": b.cover_color, "unit_count": b.unit_count,
             "locked": allowed is not None and b.book_number not in allowed} for b in books]


@router.get("/api/books/{book_id}/units")
async def api_units(book_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    book = db.query(Book).filter(Book.id == book_id).first()
    if not book:
        raise HTTPException(status_code=404, detail="Book not found.")
    _assert_level(book, user)
    units = db.query(Unit).filter(Unit.book_id == book_id).order_by(Unit.unit_number).all()
    return [{"id": u.id, "unit_number": u.unit_number, "title": u.title} for u in units]


@router.get("/api/units/{unit_id}/words")
async def api_words(unit_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found.")
    _assert_level(db.query(Book).filter(Book.id == unit.book_id).first(), user)
    words = db.query(Word).filter(Word.unit_id == unit_id).order_by(Word.position).all()
    return [
        {"id": w.id, "position": w.position, "word": w.word, "emoji": w.emoji,
         "pos": w.part_of_speech, "def": w.definition, "ex": w.example,
         "ar": w.arabic_translation, "deriv": w.derivatives}
        for w in words
    ]


@router.post("/api/units/{unit_id}/progress")
async def save_progress(unit_id: int, data: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    progress = db.query(UnitProgress).filter(UnitProgress.user_id == user.id, UnitProgress.unit_id == unit_id).first()
    if not progress:
        progress = UnitProgress(user_id=user.id, unit_id=unit_id)
        db.add(progress)
    if "cards_seen" in data:
        progress.cards_seen = data["cards_seen"]
    if "quiz_revealed" in data:
        progress.quiz_revealed = data["quiz_revealed"]
    if "story_score" in data:
        progress.story_score = data["story_score"]
    db.commit()
    return {"ok": True}
