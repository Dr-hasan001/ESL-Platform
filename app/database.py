from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

engine = create_engine(
    settings.database_url,
    # SQLite needs this flag; Postgres ignores it
    connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {},
    # Neon's free tier suspends the database after ~5 min idle and drops open
    # connections; test each pooled connection before use so the first request
    # after a quiet spell reconnects instead of failing.
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
