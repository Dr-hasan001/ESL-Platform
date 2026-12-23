import gc
import os
import tempfile
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.book import Book, Unit, Word
from app.models.user import User
from app.pdf_generator import PDF_GENERATORS, generate_exam_pdf
from app.routers.deps import current_user, current_teacher, require_book

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


# ── Unit PDF cache ─────────────────────────────────────────────────────────────
# Unit PDFs are rebuilt from the database, so they are never stored in Neon
# (free plan: 1 GB for everything, and deleted rows keep counting for hours).
# One copy per unit per type lives on the server's own temporary disk. Each
# copy expires after 24 hours; Render's free disk is also wiped whenever the
# service sleeps, restarts or redeploys. 30 students downloading one unit
# share a single copy and use no database space.

CACHE_DIR = Path(tempfile.gettempdir()) / "esl_pdf_cache"
CACHE_TTL = 24 * 60 * 60          # seconds
CACHE_MAX_BYTES = 400 * 1024 * 1024
# One build peaks at ~130 MB of memory; the free server has 512 MB in total.
# Only one PDF is built at a time, so different units can never stack up.
_build_slot = threading.BoundedSemaphore(1)
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _prune_cache() -> None:
    """Delete expired copies, then the oldest ones if the folder grows too big."""
    now = time.time()
    try:
        for f in CACHE_DIR.glob("*.tmp"):          # half-written leftovers
            if now - f.stat().st_mtime > 600:
                f.unlink(missing_ok=True)
        files = [(f, f.stat()) for f in CACHE_DIR.glob("*.pdf")]
    except OSError:
        return
    alive = []
    for f, st in files:
        if now - st.st_mtime > CACHE_TTL:
            f.unlink(missing_ok=True)
        else:
            alive.append((f, st))
    total = sum(st.st_size for _, st in alive)
    for f, st in sorted(alive, key=lambda x: x[1].st_mtime):
        if total <= CACHE_MAX_BYTES:
            break
        f.unlink(missing_ok=True)
        total -= st.st_size


def _read_fresh(path: Path) -> bytes | None:
    try:
        if time.time() - path.stat().st_mtime < CACHE_TTL:
            return path.read_bytes()
    except OSError:
        pass
    return None


def _get_or_build_pdf(db: Session, unit: Unit, pdf_type: str) -> bytes:
    if pdf_type not in PDF_GENERATORS:
        raise HTTPException(status_code=400, detail=f"Unknown pdf_type: {pdf_type}")

    path = CACHE_DIR / f"unit{unit.id}_{pdf_type}.pdf"
    cached = _read_fresh(path)
    if cached is not None:
        return cached

    with _lock_for(path.name):          # many students tap at once → build once
        cached = _read_fresh(path)
        if cached is not None:
            return cached

        words = (
            db.query(Word)
            .filter(Word.unit_id == unit.id)
            .order_by(Word.position)
            .all()
        )
        if not words:
            raise HTTPException(status_code=404, detail="Unit has no words to render.")

        with _build_slot:
            pdf_bytes = PDF_GENERATORS[pdf_type](unit, words)
            # ReportLab leaves each finished PDF (~60 MB of working memory) in
            # reference cycles; collect them now instead of letting several
            # builds pile up before Python's garbage collector runs.
            gc.collect()
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            _prune_cache()
            tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_bytes(pdf_bytes)
            os.replace(tmp, path)
        except OSError:
            pass                         # serving still works without the cache
        return pdf_bytes


def _filename(unit: Unit, label: str) -> str:
    return f"unit{unit.unit_number}_{label}.pdf"


def _pdf_response(pdf_bytes: bytes, filename: str) -> Response:
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            # the student's own phone keeps the file for the day
            "Cache-Control": "private, max-age=86400",
        },
    )


# Students download the whole unit (revision sheet). The other unit PDFs are
# class materials, for the teacher only.

@router.get("/units/{unit_id}/download/flashcards.pdf")
def download_flashcards(unit_id: int, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found")
    pdf = _get_or_build_pdf(db, unit, "flashcards")
    return _pdf_response(pdf, _filename(unit, "flashcards"))


@router.get("/units/{unit_id}/download/images.pdf")
def download_images_only(unit_id: int, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found")
    pdf = _get_or_build_pdf(db, unit, "images_only")
    return _pdf_response(pdf, _filename(unit, "image_cards"))


@router.get("/units/{unit_id}/download/revision.pdf")
def download_revision(unit_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found")
    book = db.query(Book).filter(Book.id == unit.book_id).first()
    if book:
        require_book(user, book.book_number)
    pdf = _get_or_build_pdf(db, unit, "revision")
    return _pdf_response(pdf, _filename(unit, "revision"))


@router.get("/units/{unit_id}/download/definitions/study.pdf")
def download_definitions_study(unit_id: int, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found")
    pdf = _get_or_build_pdf(db, unit, "definitions_study")
    return _pdf_response(pdf, _filename(unit, "definitions_study"))


@router.get("/units/{unit_id}/download/definitions/game.pdf")
def download_definitions_game(unit_id: int, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Unit not found")
    pdf = _get_or_build_pdf(db, unit, "definitions_game")
    return _pdf_response(pdf, _filename(unit, "definitions_guess_the_word"))


# ── Weekly Exam (teacher) ─────────────────────────────────────────────────────

@router.get("/teacher/exam/create")
async def exam_create_page(request: Request, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    """Teacher picks units and question counts to generate an exam PDF."""
    books_with_units = []
    for b in db.query(Book).order_by(Book.book_number).all():
        units = db.query(Unit).filter(Unit.book_id == b.id).order_by(Unit.unit_number).all()
        rows = []
        for u in units:
            wc = db.query(Word).filter(Word.unit_id == u.id).count()
            img_count = db.query(Word).filter(Word.unit_id == u.id, Word.image_url.isnot(None)).count()
            if wc > 0:
                rows.append({"id": u.id, "number": u.unit_number, "title": u.title or f"Unit {u.unit_number}",
                             "word_count": wc, "image_count": img_count})
        if rows:
            books_with_units.append({"book": b, "units": rows})
    return templates.TemplateResponse("teacher/exam_create.html", {
        "request": request, "user": user, "books_with_units": books_with_units,
    })


@router.get("/teacher/exam/download.pdf")
def exam_download(
    request: Request,
    unit_ids: str,
    num_image: int = 8,
    num_blank: int = 12,
    title: str = "Weekly Vocabulary Exam",
    db: Session = Depends(get_db),
    user: User = Depends(current_teacher),
):
    """Generate the exam PDF on-the-fly. Not cached (combinations vary)."""
    try:
        ids = [int(s) for s in unit_ids.split(",") if s.strip()]
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid unit_ids")
    if not ids:
        raise HTTPException(status_code=400, detail="Pick at least one unit")
    num_image = max(0, min(num_image, 50))
    num_blank = max(0, min(num_blank, 50))
    if num_image + num_blank == 0:
        raise HTTPException(status_code=400, detail="Pick at least one question for either section")

    units = db.query(Unit).filter(Unit.id.in_(ids)).order_by(Unit.unit_number).all()
    if not units:
        raise HTTPException(status_code=404, detail="No matching units")
    unit_label = "Units " + ", ".join(str(u.unit_number) for u in units)

    words = (
        db.query(Word)
        .filter(Word.unit_id.in_(ids))
        .order_by(Word.unit_id, Word.position)
        .all()
    )
    if not words:
        raise HTTPException(status_code=404, detail="Chosen units have no words")

    with _build_slot:
        pdf = generate_exam_pdf(unit_label, words, num_image, num_blank, exam_title=title)
        gc.collect()
    safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in title).strip().replace(" ", "_") or "exam"
    return _pdf_response(pdf, f"{safe}.pdf")
