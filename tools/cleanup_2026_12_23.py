"""
One-time cleanup (Hassan, 2026-12-23): remove the old students and the old homework.

- Deletes every student account except the ones in KEEP, together with everything
  they did on the site (homework answers, scores, unit progress, media plays).
- Deletes all homework that exists at the moment this runs (the old PM 82 / PM 91
  homework), with its questions, passages and submissions.
- Teacher accounts are never touched.
- Gives the three new students easier passwords (Hassan asked for readable ones);
  set once, so a later reset on the teacher page is not undone.

Runs on every deploy (render.yaml) but does its work only once: it records itself
in the maintenance_log table and skips when that row exists, so students and
homework created later are never removed.

Run: python tools/cleanup_2026_12_23.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text  # noqa: E402

from app.database import engine  # noqa: E402

NAME = "cleanup_2026_12_23_old_students_and_homework"
KEEP = ("abbas_zaki", "ali_yaqoob", "hussein_mohammed", "student1")


def db_size(conn) -> str:
    if engine.dialect.name != "postgresql":
        return "n/a (sqlite)"
    return conn.execute(text("SELECT pg_size_pretty(pg_database_size(current_database()))")).scalar()


PW_NAME = "passwords_2026_12_23_readable"
# (username, bcrypt hash) - the passwords themselves were given to Hassan privately.
NEW_PASSWORDS = [
    ("abbas_zaki", "$2b$12$XotPTjvFoFGqDX67bztyKuGqvXskMIqzNoHchwnaa7KAQjsoi.9m6"),
    ("ali_yaqoob", "$2b$12$hCW3vREvCIoPChK5uIXnluzs.28.wRYVw52qpme5l.YBTrn4.v4Ci"),
    ("hussein_mohammed", "$2b$12$oklYyse7b7jnn41CaSKoMeFJrbcbtPg9bCwepje5q/8014zH8rwWG"),
]


def set_passwords() -> None:
    with engine.begin() as conn:
        if conn.execute(text("SELECT 1 FROM maintenance_log WHERE name = :n"), {"n": PW_NAME}).first():
            return
        for username, pw_hash in NEW_PASSWORDS:
            conn.execute(text("UPDATE users SET password_hash = :h, plain_password = NULL WHERE username = :u"),
                         {"h": pw_hash, "u": username})
        conn.execute(text("INSERT INTO maintenance_log (name) VALUES (:n)"), {"n": PW_NAME})
    print("new students' passwords set")


def main() -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS maintenance_log ("
                          "name VARCHAR(120) PRIMARY KEY, done_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"))
        done = conn.execute(text("SELECT 1 FROM maintenance_log WHERE name = :n"), {"n": NAME}).first()
    set_passwords()
    if done:
        print("cleanup 2026-12-23: already done, skipping")
        return

    keep = ", ".join(f"'{u}'" for u in KEEP)
    old = f"(SELECT id FROM users WHERE role = 'student' AND username NOT IN ({keep}))"
    with engine.begin() as conn:
        before = db_size(conn)
        n_students = conn.execute(text(f"SELECT COUNT(*) FROM users WHERE id IN {old}")).scalar()
        n_hw = conn.execute(text("SELECT COUNT(*) FROM homework_assignments")).scalar()

        # Old homework, everything hanging off it first.
        conn.execute(text("DELETE FROM submission_answers WHERE submission_id IN "
                          "(SELECT id FROM submissions WHERE assignment_id IN (SELECT id FROM homework_assignments))"))
        conn.execute(text("DELETE FROM submissions WHERE assignment_id IN (SELECT id FROM homework_assignments)"))
        conn.execute(text("DELETE FROM media_play_events WHERE assignment_id IN (SELECT id FROM homework_assignments)"))
        for table in ("assignment_students", "homework_questions", "hw_listening", "hw_reading",
                      "hw_grammar", "hw_writing", "hw_general_topic"):
            conn.execute(text(f"DELETE FROM {table} WHERE assignment_id IN (SELECT id FROM homework_assignments)"))
        conn.execute(text("DELETE FROM homework_assignments"))

        # Old students and anything else that is theirs.
        conn.execute(text(f"DELETE FROM submission_answers WHERE submission_id IN "
                          f"(SELECT id FROM submissions WHERE student_id IN {old})"))
        conn.execute(text(f"DELETE FROM submissions WHERE student_id IN {old}"))
        for table, col in (("assignment_students", "student_id"), ("unit_progress", "user_id"),
                           ("media_play_events", "user_id")):
            conn.execute(text(f"DELETE FROM {table} WHERE {col} IN {old}"))
        conn.execute(text(f"DELETE FROM users WHERE id IN {old}"))

        conn.execute(text("INSERT INTO maintenance_log (name) VALUES (:n)"), {"n": NAME})
    print(f"cleanup 2026-12-23: removed {n_students} students and {n_hw} homework assignments")

    # Give the freed space back for reuse (plain VACUUM: no long locks).
    if engine.dialect.name == "postgresql":
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            for table in ("submission_answers", "submissions", "assignment_students", "homework_questions",
                          "hw_reading", "hw_listening", "hw_grammar", "hw_writing", "hw_general_topic",
                          "homework_assignments", "unit_progress", "media_play_events", "users"):
                conn.execute(text(f"VACUUM ANALYZE {table}"))
            print(f"database size: before {before}, after {db_size(conn)}")


if __name__ == "__main__":
    main()
