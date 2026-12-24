"""Shared FastAPI dependencies — auth guards used across all routers."""
from datetime import datetime, timezone
from fastapi import Cookie, Depends, HTTPException, status
from jose import JWTError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.services.auth_service import decode_token, get_user_by_id


def _resolve_user(token: str | None, db: Session) -> User:
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = decode_token(token)
        user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    user = get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    _touch(user, db)
    return user


def _touch(user: User, db: Session) -> None:
    """Record when the account last used the site, for the teacher (at most every 10 min)."""
    now = datetime.now(timezone.utc)
    last = user.last_seen
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    if last is None or (now - last).total_seconds() > 600:
        try:
            user.last_seen = now
            db.commit()
        except Exception:
            db.rollback()


def current_user(
    access_token: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User:
    return _resolve_user(access_token, db)


def current_student(user: User = Depends(current_user)) -> User:
    if user.role not in ("student", "teacher"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Students only")
    return user


def allowed_book_numbers(user: User) -> set[int] | None:
    """Book numbers this user may open; None = all books (teachers, and students with
    no books set, which is every student created before 2026-12-23)."""
    if user.role == "teacher" or not (user.allowed_books or "").strip():
        return None
    return {int(x) for x in user.allowed_books.replace(" ", "").split(",") if x.isdigit()}


def require_book(user: User, book_number: int) -> None:
    allowed = allowed_book_numbers(user)
    if allowed is not None and book_number not in allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="This book is locked. Ask your teacher to unlock it.")


def current_teacher(user: User = Depends(current_user)) -> User:
    if user.role != "teacher":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Teachers only")
    return user
