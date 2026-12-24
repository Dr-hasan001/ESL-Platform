"""Teacher home ("Class"): open a book in class, add students, set the books each
student can open, and see every student's login. Added 2026-12-25 (Hassan).

Passwords are shown to the teacher on purpose (Hassan's decision, 2026-12-25): they
are kept readable only in the private database (users.plain_password), never in code.
"""
import re
import secrets
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.book import Book, Unit, Word, UnitProgress
from app.models.homework import HomeworkAssignment, AssignmentStudent
from app.models.submission import Submission
from app.models.user import User
from app.routers.deps import current_teacher
from app.services.auth_service import hash_password, verify_password

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

USERNAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,59}$")


def _books_with_content(db: Session):
    """Books that have words, with their units (id, number, title) for the unit picker."""
    rows = (
        db.query(Unit.book_id, Unit.id, Unit.unit_number, Unit.title)
        .join(Word, Word.unit_id == Unit.id)
        .group_by(Unit.book_id, Unit.id, Unit.unit_number, Unit.title)
        .order_by(Unit.book_id, Unit.unit_number)
        .all()
    )
    units_by_book: dict[int, list] = {}
    for book_id, uid, num, title in rows:
        units_by_book.setdefault(book_id, []).append({"id": uid, "n": num, "title": title or ""})
    books = []
    for b in db.query(Book).order_by(Book.book_number).all():
        units = units_by_book.get(b.id, [])
        books.append({"id": b.id, "number": b.book_number, "level": b.cefr_level,
                      "units": units, "ready": bool(units)})
    return books


def _book_set(user: User) -> list[int]:
    raw = (user.allowed_books or "").replace(" ", "")
    if not raw:
        return []          # empty = every book (old accounts)
    return sorted(int(x) for x in raw.split(",") if x.isdigit() and x != "0")


def _ago(dt: datetime | None) -> str:
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    days = (datetime.now(timezone.utc) - dt).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    return f"{days} days ago"


def _student_rows(db: Session):
    students = db.query(User).filter(User.role == "student").order_by(User.display_name).all()
    ids = [s.id for s in students]
    cards: dict[int, int] = {}
    units: dict[int, int] = {}
    if ids:
        for uid, seen in db.query(UnitProgress.user_id, UnitProgress.cards_seen).filter(UnitProgress.user_id.in_(ids)).all():
            n = len(seen or [])
            cards[uid] = cards.get(uid, 0) + n
            if n:
                units[uid] = units.get(uid, 0) + 1
    # homework past its due date and not handed in
    late: dict[int, list] = {}
    today = date.today()
    if ids:
        rows = (
            db.query(AssignmentStudent.student_id, HomeworkAssignment.title, HomeworkAssignment.due_date, HomeworkAssignment.id)
            .join(HomeworkAssignment, HomeworkAssignment.id == AssignmentStudent.assignment_id)
            .filter(AssignmentStudent.student_id.in_(ids), HomeworkAssignment.is_active == True,
                    HomeworkAssignment.due_date != None, HomeworkAssignment.due_date < today)
            .all()
        )
        done = {(s.assignment_id, s.student_id) for s in
                db.query(Submission).filter(Submission.student_id.in_(ids), Submission.is_complete == True).all()}
        for sid, title, due, hid in rows:
            if (hid, sid) not in done:
                late.setdefault(sid, []).append({"title": title, "days": (today - due).days})
    out = []
    for s in students:
        last = getattr(s, "last_seen", None)
        quiet_days = None
        if last:
            l2 = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
            quiet_days = (datetime.now(timezone.utc) - l2).days
        attention = []
        for h in late.get(s.id, []):
            attention.append(f"Homework “{h['title']}” is {h['days']} day{'s' if h['days'] != 1 else ''} late")
        if s.is_active and quiet_days is not None and quiet_days >= 7:
            attention.append(f"Has not opened the site for {quiet_days} days")
        out.append({
            "id": s.id,
            "name": s.display_name or s.username,
            "username": s.username,
            "password": s.plain_password or "",
            "books": _book_set(s),
            "all_books": not (s.allowed_books or "").strip(),
            "active": bool(s.is_active),
            "last_seen": _ago(last),
            "cards": cards.get(s.id, 0),
            "units": units.get(s.id, 0),
            "attention": attention,
        })
    out.sort(key=lambda r: (not r["active"], not r["attention"], r["name"].lower()))
    return out


@router.get("/teacher")
async def teacher_home(request: Request, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    books = _books_with_content(db)
    students = _student_rows(db)
    return templates.TemplateResponse("teacher/home.html", {
        "request": request, "user": user, "books": books, "students": students,
        "attention_count": sum(1 for s in students if s["attention"] and s["active"]),
    })


# ── Students ─────────────────────────────────────────────────────────────────

def _clean(name: str) -> str:
    return re.sub(r"[^a-z]", "", (name or "").lower())


class QuickStudent(BaseModel):
    first: str
    second: str
    third: str = ""
    books: list[int] = []
    username: str | None = None
    password: str | None = None


def _valid_books(db: Session, books: list[int]) -> str:
    numbers = {b.book_number for b in db.query(Book).all()}
    chosen = sorted({int(b) for b in books if int(b) in numbers})
    return ",".join(str(b) for b in chosen) if chosen else "0"   # "0" = no books


@router.post("/api/teacher/students")
async def add_student(body: QuickStudent, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    first, second = _clean(body.first), _clean(body.second)
    if not first or not second:
        raise HTTPException(400, "Type the first and second name in English letters.")
    username = (body.username or "").strip().lower() or f"{first}_{second}"
    if not USERNAME_RE.match(username):
        raise HTTPException(400, "A username uses small English letters, numbers and _ only (3 or more).")
    if db.query(User).filter(User.username == username).first():
        if body.username:
            raise HTTPException(409, f"The username {username} is taken. Choose another.")
        third = _clean(body.third)
        base = f"{first}_{second}_{third[:1]}" if third else f"{first}_{second}"
        username, n = base, 2
        while db.query(User).filter(User.username == username).first():
            username, n = f"{base}{n}", n + 1
    password = (body.password or "").strip() or f"{first[:10]}{secrets.randbelow(9000) + 1000}"
    if len(password) < 6:
        raise HTTPException(400, "A password needs 6 or more characters.")
    names = [n.strip().title() for n in (body.first, body.second, body.third) if n and n.strip()]
    student = User(
        username=username, display_name=" ".join(names), role="student",
        password_hash=hash_password(password), plain_password=password,
        allowed_books=_valid_books(db, body.books), is_active=True, cefr_level=None,
    )
    db.add(student)
    db.commit()
    return {"id": student.id, "username": username, "password": password, "name": student.display_name,
            "books": _book_set(student)}


class BooksBody(BaseModel):
    books: list[int]


@router.patch("/api/teacher/students/{student_id}/books")
async def set_books(student_id: int, body: BooksBody, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    s = db.query(User).filter(User.id == student_id, User.role == "student").first()
    if not s:
        raise HTTPException(404, "Student not found")
    s.allowed_books = _valid_books(db, body.books)
    db.commit()
    return {"books": _book_set(s)}


class PasswordBody(BaseModel):
    password: str


@router.post("/api/teacher/students/{student_id}/save-password")
async def save_current_password(student_id: int, body: PasswordBody, db: Session = Depends(get_db),
                                user: User = Depends(current_teacher)):
    """Show an existing password on the dashboard: saved only if it is the student's real one."""
    s = db.query(User).filter(User.id == student_id, User.role == "student").first()
    if not s:
        raise HTTPException(404, "Student not found")
    pw = body.password.strip()
    if not verify_password(pw, s.password_hash):
        raise HTTPException(400, "That is not this student's current password.")
    s.plain_password = pw
    db.commit()
    return {"password": pw}


@router.post("/api/teacher/students/{student_id}/new-password")
async def new_password(student_id: int, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    s = db.query(User).filter(User.id == student_id, User.role == "student").first()
    if not s:
        raise HTTPException(404, "Student not found")
    first = _clean((s.display_name or s.username).split(" ")[0]) or "student"
    pw = f"{first[:10]}{secrets.randbelow(9000) + 1000}"
    s.password_hash = hash_password(pw)
    s.plain_password = pw
    db.commit()
    return {"password": pw}


@router.post("/api/teacher/students/{student_id}/active")
async def set_active(student_id: int, db: Session = Depends(get_db), user: User = Depends(current_teacher)):
    s = db.query(User).filter(User.id == student_id, User.role == "student").first()
    if not s:
        raise HTTPException(404, "Student not found")
    s.is_active = not s.is_active
    db.commit()
    return {"active": s.is_active}
