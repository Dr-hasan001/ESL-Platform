"""Columns added after the tables were first created (the app has no migrations yet).

create_all() makes missing tables but never adds a column to an existing table, so
each new column is added here, once, before anything reads the users table.
Safe to call any number of times; works on Postgres (Neon) and SQLite (local).
"""
from sqlalchemy import inspect, text


def ensure_columns(engine) -> None:
    cols = {c["name"] for c in inspect(engine).get_columns("users")}
    with engine.begin() as conn:
        if "allowed_books" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN allowed_books VARCHAR(40)"))
        if "last_seen" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN last_seen TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "ALTER TABLE users ADD COLUMN last_seen TIMESTAMP"))
