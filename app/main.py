from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from sqlalchemy import text

from app.database import Base, engine
from app.routers import auth, books, homework, media, submissions, admin, pdfs, words, teacher_home

# Create all tables (dev convenience — in prod use Alembic)
Base.metadata.create_all(bind=engine)
from app.schema_patch import ensure_columns  # noqa: E402
ensure_columns(engine)

# Unit PDFs used to be cached inside Neon (unit_pdf_cache, ~3 MB per PDF).
# They now live in a temporary server-disk cache (app/routers/pdfs.py), so the
# old table is removed to give its space back to the free 1 GB plan.
# IF EXISTS makes this a no-op after the first start.
with engine.begin() as _conn:
    _conn.execute(text("DROP TABLE IF EXISTS unit_pdf_cache"))

app = FastAPI(title="ESL Learning Platform", docs_url="/api/docs")

# Static files
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# Routers
app.include_router(auth.router)
app.include_router(books.router)
app.include_router(homework.router)
app.include_router(media.router)
app.include_router(submissions.router)
app.include_router(teacher_home.router)
app.include_router(admin.router)
app.include_router(pdfs.router)
app.include_router(words.router)

templates = Jinja2Templates(directory="app/templates")


# Phones kept an old base.css after updates (no Cache-Control, same URL), so new buttons
# showed unstyled. base.html adds ?v=<hash of the files> to its CSS/JS links, and CSS/JS
# are always re-checked with the server (a cheap 304 when unchanged).
def _asset_version() -> str:
    import hashlib
    h = hashlib.sha1()
    for path in ("app/static/css/base.css", "app/static/js/say.js"):
        with open(path, "rb") as f:
            h.update(f.read())
    return h.hexdigest()[:10]


ASSET_V = _asset_version()
for _t in (templates, auth.templates, books.templates, homework.templates, admin.templates, pdfs.templates, words.templates):
    _t.env.globals["asset_v"] = ASSET_V


@app.middleware("http")
async def revalidate_css_js(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/") and path.endswith((".css", ".js")):
        response.headers["Cache-Control"] = "no-cache"
    return response


_LOCKED_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Book locked</title>
<style>body{font-family:system-ui,sans-serif;background:#faf7f2;color:#1a1209;display:grid;place-items:center;
min-height:100vh;margin:0;padding:1.5rem;box-sizing:border-box;text-align:center}
.box{max-width:420px}.lock{font-size:3rem}h1{font-size:1.4rem;margin:.5rem 0}
p{color:#5c5248;line-height:1.6}p.ar{font-size:1.1rem;direction:rtl}
a{display:inline-block;margin-top:1rem;padding:.75rem 1.4rem;border-radius:999px;background:#1a1209;color:#fff;text-decoration:none;font-weight:700}
</style></head><body><div class="box"><div class="lock">&#128274;</div><h1>This book is locked</h1>
<p>Ask your teacher to unlock it.</p><p class="ar">هذا الكتاب مقفل. اطلب من أستاذك فتحه.</p>
<a href="/books">&larr; My books</a></div></body></html>"""


@app.exception_handler(StarletteHTTPException)
async def auth_redirect_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 401:
        # HTML routes redirect to login; API routes return JSON
        if not request.url.path.startswith("/api/"):
            return RedirectResponse(url="/login", status_code=302)
    if exc.status_code == 403 and str(exc.detail).startswith("This book is locked") \
            and not request.url.path.startswith("/api/"):
        from fastapi.responses import HTMLResponse
        return HTMLResponse(status_code=403, content=_LOCKED_PAGE)
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.get("/")
async def root(request: Request):
    token = request.cookies.get("access_token")
    if token:
        return RedirectResponse(url="/dashboard")
    return RedirectResponse(url="/login")


@app.get("/homework")
async def homework_list_page(request: Request):
    from app.database import SessionLocal
    from app.routers.deps import _resolve_user
    from app.models.homework import HomeworkAssignment, AssignmentStudent
    from app.models.submission import Submission

    db = SessionLocal()
    try:
        token = request.cookies.get("access_token")
        try:
            user = _resolve_user(token, db)
        except Exception:
            return RedirectResponse(url="/login")

        if user.role == "teacher":
            return RedirectResponse(url="/teacher")

        rows = (
            db.query(AssignmentStudent)
            .filter(AssignmentStudent.student_id == user.id)
            .join(HomeworkAssignment, AssignmentStudent.assignment_id == HomeworkAssignment.id)
            .filter(HomeworkAssignment.is_active == True)
            .all()
        )

        sections = {"listening": [], "reading": [], "writing": [], "story": []}
        for row in rows:
            hw = row.assignment
            sub = db.query(Submission).filter(
                Submission.assignment_id == hw.id,
                Submission.student_id == user.id,
            ).first()
            item = {
                "id": hw.id,
                "type": hw.type,
                "title": hw.title,
                "due_date": hw.due_date,
                "status": "complete" if (sub and sub.is_complete) else ("in_progress" if sub else "not_started"),
            }
            if hw.type == "listening":
                sections["listening"].append(item)
            elif hw.type in ("reading", "grammar"):
                sections["reading"].append(item)
            elif hw.type == "writing":
                sections["writing"].append(item)
            elif hw.type == "general_topic":
                sections["story"].append(item)

        return templates.TemplateResponse("student/homework.html", {
            "request": request,
            "user": user,
            "sections": type("Sections", (), sections)(),
        })
    finally:
        db.close()


@app.get("/dashboard")
async def dashboard(request: Request):
    from app.database import SessionLocal
    from app.routers.deps import _resolve_user
    from app.models.homework import HomeworkAssignment, AssignmentStudent
    from app.models.submission import Submission
    from jose import JWTError

    db = SessionLocal()
    try:
        token = request.cookies.get("access_token")
        try:
            user = _resolve_user(token, db)
        except Exception:
            return RedirectResponse(url="/login")

        if user.role == "teacher":
            return RedirectResponse(url="/teacher")

        # Homework assigned to this student
        rows = (
            db.query(AssignmentStudent)
            .filter(AssignmentStudent.student_id == user.id)
            .join(HomeworkAssignment, AssignmentStudent.assignment_id == HomeworkAssignment.id)
            .filter(HomeworkAssignment.is_active == True)
            .all()
        )
        hw_list = []
        for row in rows:
            hw = row.assignment
            sub = db.query(Submission).filter(
                Submission.assignment_id == hw.id,
                Submission.student_id == user.id,
            ).first()
            hw_list.append({
                "id": hw.id,
                "type": hw.type,
                "title": hw.title,
                "due_date": hw.due_date,
                "status": "complete" if (sub and sub.is_complete) else ("in_progress" if sub else "not_started"),
                "score": float(sub.score) if sub and sub.score is not None else None,
                "teacher_score": float(sub.teacher_score) if sub and sub.teacher_score is not None else None,
            })

        from app.models.book import Book
        # Show the full 6-book library to every student (no CEFR filter)
        books = db.query(Book).order_by(Book.book_number).all()
        from app.routers.deps import allowed_book_numbers

        return templates.TemplateResponse("student/dashboard.html", {
            "request": request,
            "user": user,
            "homework": hw_list,
            "books": books,
            "allowed": allowed_book_numbers(user),
        })
    finally:
        db.close()
