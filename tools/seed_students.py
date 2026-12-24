"""
seed_students.py — Create login accounts for all real students.

Run:  python tools/seed_students.py

Idempotent: uses get_or_create, so safe to re-run on every deploy.
Prints usernames and status only (never passwords: the deploy log is not private).
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app.database import SessionLocal, Base, engine
from app.models import *  # noqa: F401 — register all models with Base
from app.models.user import User
from app.services.auth_service import hash_password

Base.metadata.create_all(bind=engine)
from app.schema_patch import ensure_columns  # noqa: E402
ensure_columns(engine)

# Add plain_password column if it doesn't exist (safe to run on existing databases)
from sqlalchemy import text, inspect as sa_inspect
with engine.connect() as conn:
    existing_cols = [col["name"] for col in sa_inspect(engine).get_columns("users")]
    if "plain_password" not in existing_cols:
        conn.execute(text("ALTER TABLE users ADD COLUMN plain_password VARCHAR(100)"))
        conn.commit()
    if "class_name" not in existing_cols:
        conn.execute(text("ALTER TABLE users ADD COLUMN class_name VARCHAR(60)"))
        conn.commit()

db = SessionLocal()


def get_or_create(model, defaults=None, **kwargs):
    obj = db.query(model).filter_by(**kwargs).first()
    if obj:
        return obj, False
    obj = model(**{**kwargs, **(defaults or {})})
    db.add(obj)
    db.flush()
    return obj, True


# ── Student roster ────────────────────────────────────────────────────────────
# (username, plain_password, display_name, cefr_level, class_name)
STUDENTS = [
    # The 29 PM 91 / PM 82 accounts were removed on 2026-12-23 (Hassan), together
    # with their work (tools/cleanup_2026_12_23.py). Do not add them back.
]

# ── Students who bought specific books (from 2026-12-23) ─────────────────────────
# This repo is public, so these passwords are stored only as bcrypt hashes; the
# teacher got the passwords privately. Books: "1" = Book 1 only, "1,3" = Books 1 and 3.
# The password is set only when the account is created, so a reset on the
# teacher page is not undone by the next deploy.
# (username, bcrypt_hash, display_name, cefr_level, books)
BOOK_STUDENTS = [
    ("abbas_zaki", "$2b$12$XotPTjvFoFGqDX67bztyKuGqvXskMIqzNoHchwnaa7KAQjsoi.9m6", "Abbas Zaki", "A1", "1"),
    ("ali_yaqoob", "$2b$12$hCW3vREvCIoPChK5uIXnluzs.28.wRYVw52qpme5l.YBTrn4.v4Ci", "Ali Yaqoob", "B1", "3"),
    ("hussein_mohammed", "$2b$12$oklYyse7b7jnn41CaSKoMeFJrbcbtPg9bCwepje5q/8014zH8rwWG", "Hussein Mohammed", "B1", "3"),
    ("muhtadi_ahmed", "$2b$12$QhmJE057kyTMUBn1q5dp2u68GrQ/m4ti1B2piTgZeGsla9bhiOXMu", "Muhtadi Ahmed Ghalib", "A1", "1,2,3,4"),
    ("mustafa_ali", "$2b$12$wpOKf9QA/6XJogMzBiSRT.vw2F46EaPXxSsUwrymYod/eIRBGQLb2", "Mustafa Ali", "A1", "1"),
]

print("Creating student accounts…")
results = []
for username, password, display_name, level, cls in STUDENTS:
    user, created = get_or_create(
        User,
        username=username,
        defaults={
            "password_hash": hash_password(password),
            "plain_password": password,
            "role": "student",
            "display_name": display_name,
            "cefr_level": level,
            "class_name": cls,
        },
    )
    # Always sync password and class on re-run
    if not created:
        user.password_hash = hash_password(password)
        user.plain_password = password
        user.class_name = cls
    results.append((username, password, display_name, "CREATED" if created else "exists"))

for username, pw_hash, display_name, level, books in BOOK_STUDENTS:
    user, created = get_or_create(
        User,
        username=username,
        defaults={
            "password_hash": pw_hash,
            "role": "student",
            "display_name": display_name,
            "cefr_level": level,
        },
    )
    if created:
        user.allowed_books = books   # afterwards the teacher dashboard decides the books
    results.append((username, "", display_name, ("CREATED" if created else "exists") + f"  books {books}"))

db.commit()
db.close()

# ── Print the roster (no passwords) ───────────────────────────────────────────────────
print()
print("=" * 68)
print(f"{'Display Name':<30} {'Username':<18} {'Status'}")
print("-" * 68)
for username, password, display_name, status in results:
    print(f"{display_name:<30} {username:<18} {status}")
print("=" * 68)
print()
