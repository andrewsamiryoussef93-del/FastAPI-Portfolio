import logging
import os
import secrets
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Generator

import markdown as md
from dotenv import load_dotenv

import database
import models
from logger_config import setup_logging
from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from auth import check_credentials, is_logged_in, require_login

load_dotenv()
setup_logging()
log = logging.getLogger(__name__)

# ============================================================
# CONFIGURATIE-CONTROLES — crashen liever vroeg dan laat
# ============================================================

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    log.critical("SECRET_KEY ontbreekt; applicatie start niet.")
    raise RuntimeError(
        "SECRET_KEY moet in de environment staan voor veilige sessies. "
        "Genereer bijv.: python -c \"import secrets; print(secrets.token_urlsafe(32))\""
    )

if os.getenv("ADMIN_PASSWORD", "changeme") == "changeme":
    log.warning(
        "ADMIN_PASSWORD is nog de standaardwaarde 'changeme'. "
        "Stel een sterk wachtwoord in via de .env."
    )

# ============================================================
# IN-MEMORY RATE LIMITER (login endpoint)
# ============================================================

_LOGIN_MAX_ATTEMPTS = 5       # Max mislukte pogingen …
_LOGIN_WINDOW_SECONDS = 900   # … binnen dit tijdvenster (15 min)
_login_failures: dict[str, list[float]] = defaultdict(list)


def _get_client_ip(request: Request) -> str:
    """Retourneert het IP van de client, met respect voor X-Forwarded-For."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _is_rate_limited(ip: str) -> bool:
    """Controleert of een IP geblokkeerd is op basis van recente mislukkingen."""
    now = time.monotonic()
    _login_failures[ip] = [
        t for t in _login_failures[ip] if now - t < _LOGIN_WINDOW_SECONDS
    ]
    return len(_login_failures[ip]) >= _LOGIN_MAX_ATTEMPTS


def _record_login_failure(ip: str) -> None:
    """Registreert een mislukte loginpoging voor een IP."""
    _login_failures[ip].append(time.monotonic())


def _clear_login_failures(ip: str) -> None:
    """Wist mislukte pogingen na een succesvolle login."""
    _login_failures.pop(ip, None)


# ============================================================
# LIFESPAN (startup / shutdown)
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Seed de database bij de eerste start; ruim op bij afsluiten."""
    models.Base.metadata.create_all(bind=database.engine)
    database.ensure_schema_migrations()
    log.info("Database-schema klaar via create_all op %s.", database.engine.url.database)
    log.info("Applicatie start; database seed controleren.")
    with database.SessionLocal() as db:
        if db.query(models.Project).count() == 0:
            log.info("Lege database: demo-projecten worden ingevoegd.")
            demo_projects = [
                models.Project(
                    title="Portfolio CMS",
                    description=(
                        "## Overview\n\nThis is the very website you're looking at! "
                        "A **full-stack portfolio** built from scratch.\n\n"
                        "## Features\n\n- Custom CMS with full CRUD operations\n"
                        "- Markdown support for project descriptions\n"
                        "- Session-based authentication for the admin panel\n"
                        "- Responsive design with Tailwind CSS\n\n"
                        "## What I Learned\n\nBuilding this project taught me how to "
                        "architect a full-stack application from the ground up, connecting "
                        "a Python backend to a SQLite database and serving dynamic HTML templates."
                    ),
                    tech_stack="Python, FastAPI, SQLite, SQLAlchemy, Jinja2, Tailwind CSS",
                    github_link="https://github.com",
                    is_featured=True,
                    display_order=1,
                ),
                models.Project(
                    title="Data Dashboard",
                    description=(
                        "## Overview\n\nA **real-time data dashboard** that pulls from "
                        "multiple APIs and presents insights in a clean interface.\n\n"
                        "## Key Features\n\n- Live data polling every 30 seconds\n"
                        "- Interactive charts with drill-down capability\n"
                        "- CSV export functionality\n"
                        "- Mobile-responsive layout"
                    ),
                    tech_stack="Python, Pandas, Plotly, FastAPI, PostgreSQL",
                    github_link="https://github.com",
                    live_link="https://example.com",
                    is_featured=True,
                    display_order=2,
                ),
                models.Project(
                    title="CLI Task Manager",
                    description=(
                        "## Overview\n\nA **CLI application** that brings project "
                        "management to the terminal.\n\n"
                        "## Features\n\n- Add, complete, and delete tasks\n"
                        "- Priority levels and due dates\n"
                        "- Rich colored output with progress bars\n"
                        "- JSON file persistence"
                    ),
                    tech_stack="Python, Click, Rich, JSON",
                    github_link="https://github.com",
                    is_featured=True,
                    display_order=3,
                ),
            ]
            for p in demo_projects:
                db.add(p)
            db.commit()
            log.info("Demo-data toegevoegd (%s projecten).", len(demo_projects))
        else:
            log.info("Database bevat al projecten; seed overgeslagen.")
    yield
    log.info("Applicatie stopt.")


# ============================================================
# APP SETUP
# ============================================================

app = FastAPI(title="Portfolio CMS", lifespan=lifespan)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

static_dir = os.path.join(BASE_DIR, "static")

if os.path.isdir(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and close it when the request is done."""
    db = database.SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _hero_sort_key(path: Path) -> tuple[int, int, str]:
    stem = path.stem
    suffix = stem.removeprefix("hero_car_")
    ext_priority = 0 if path.suffix.lower() == ".webp" else 1
    return (int(suffix), ext_priority, path.name) if suffix.isdigit() else (10_000, ext_priority, path.name)


def _list_home_hero_images() -> list[str]:
    """
    Zoek alle static/hero_car_* bestanden voor de homepage-carousel.
    Als zowel .webp als .jpg/.png bestaan, krijgt .webp voorrang.
    """
    hero_dir = Path(static_dir)
    candidates: list[Path] = []
    for ext in ("webp", "jpg", "jpeg", "png"):
        candidates.extend(hero_dir.glob(f"hero_car_*.{ext}"))
    files = sorted(candidates, key=_hero_sort_key)
    # Houd per basisnaam alleen de eerste variant (webp heeft voorrang door sort key).
    dedup: dict[str, Path] = {}
    for path in files:
        key = path.stem
        if key not in dedup:
            dedup[key] = path
    return [f"/static/{p.name}" for p in dedup.values()]


# Tabellen worden ook bij elke app-start aangemaakt in lifespan() (create_all + migraties).
models.Base.metadata.create_all(bind=database.engine)
database.ensure_schema_migrations()


# --- Jinja2 Helper Filters ---
def render_markdown(text: str) -> str:
    """Zet Markdown-tekst om naar HTML."""
    return md.markdown(text, extensions=["fenced_code", "tables", "nl2br"])


def prefer_webp(image_url: str | None) -> str | None:
    """
    Gebruik een .webp-variant als die lokaal in /static bestaat.
    Handig voor performance zonder bestaande content-URLs te breken.
    """
    if not image_url or not image_url.startswith("/static/"):
        return image_url
    rel = image_url.removeprefix("/static/")
    path = Path(rel)
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        return image_url
    candidate = path.with_suffix(".webp")
    abs_candidate = (Path(static_dir) / candidate).resolve()
    if abs_candidate.is_file():
        return f"/static/{candidate.as_posix()}"
    return image_url


templates.env.filters["markdown"] = render_markdown
templates.env.filters["prefer_webp"] = prefer_webp


# ============================================================
# CSRF MIDDLEWARE + DEPENDENCY
# ============================================================

class EnsureAdminCsrfMiddleware:
    """
    Zet op GET/HEAD onder /admin een csrf_token in de sessie (als die er nog niet is).
    Pure ASGI (geen BaseHTTPMiddleware): leest nooit de body.
    Draait BINNEN SessionMiddleware zodat scope['session'] bestaat.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path") or ""
            method = scope.get("method") or ""
            if path.startswith("/admin") and method in ("GET", "HEAD"):
                sess = scope.get("session")
                if sess is not None and not sess.get("csrf_token"):
                    sess["csrf_token"] = secrets.token_urlsafe(32)
        await self.app(scope, receive, send)


async def verify_admin_csrf(request: Request) -> None:
    """
    Valideert CSRF voor POST/PUT/PATCH/DELETE onder /admin.
    Draait als route-dependency — deelt de form()-cache met de route zelf.
    """
    path = request.url.path
    if not path.startswith("/admin"):
        return
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return

    session_token = request.session.get("csrf_token")
    try:
        form = await request.form()
    except Exception:
        log.warning("CSRF: formulier kon niet worden gelezen path=%s", path, exc_info=True)
        raise HTTPException(status_code=400, detail="Ongeldig formulier") from None

    raw = form.get("csrf_token")
    submitted = raw if isinstance(raw, str) else None

    if (
        not session_token
        or not submitted
        or not secrets.compare_digest(submitted, session_token)
    ):
        log.warning("CSRF-validatie mislukt method=%s path=%s", request.method, path)
        if path == "/admin/login":
            raise HTTPException(
                status_code=303,
                detail="CSRF mislukt",
                headers={"Location": "/admin/login?error=csrf"},
            )
        raise HTTPException(status_code=403, detail="CSRF-token ontbreekt of is ongeldig.")


# ============================================================
# MIDDLEWARE (volgorde: binnenste laag eerst)
# ============================================================

# 1. Binnenste laag: CSRF-token in sessie zetten op admin GET/HEAD.
app.add_middleware(EnsureAdminCsrfMiddleware)

# 2. Buitenste laag: sessie laden/opslaan (moet als laatste worden toegevoegd).
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    session_cookie="portfolio_session",
)


# ============================================================
# EXCEPTION HANDLERS
# ============================================================

@app.exception_handler(RequestValidationError)
async def log_request_validation_error(request: Request, exc: RequestValidationError):
    """422 naar log (o.a. ontbrekende Form-velden); daarna standaard FastAPI-antwoord."""
    log.warning(
        "Request validatie 422: %s %s errors=%s",
        request.method,
        request.url.path,
        exc.errors(),
    )
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(StarletteHTTPException)
async def custom_http_exception_handler(request: Request, exc: StarletteHTTPException):
    hdrs = getattr(exc, "headers", None)
    if exc.status_code == 303 and hdrs:
        loc = hdrs.get("Location")
        if loc:
            return RedirectResponse(url=loc, status_code=303)
    if exc.status_code == 404:
        return templates.TemplateResponse(
            request=request,
            name="404.html",
            context={},
            status_code=404,
        )
    return await http_exception_handler(request, exc)


# ============================================================
# PUBLIEKE ROUTES
# ============================================================

@app.get("/", response_class=HTMLResponse)
async def home(request: Request, db: Session = Depends(get_db)):
    """Home page: all projects ordered by display_order."""
    projects = (
        db.query(models.Project)
        .order_by(models.Project.display_order, models.Project.id)
        .all()
    )
    hero_image_paths = _list_home_hero_images()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "projects": projects,
            "hero_image_paths": hero_image_paths,
            "hero_timestamp": int(time.time()),
        },
    )


@app.get("/projects", response_class=HTMLResponse)
async def projects(request: Request, db: Session = Depends(get_db)):
    """Overzichtspagina van alle projecten."""
    all_projects = (
        db.query(models.Project)
        .order_by(models.Project.display_order, models.Project.id)
        .all()
    )
    return templates.TemplateResponse(
        request=request,
        name="projects.html",
        context={"projects": all_projects},
    )


@app.get("/projects/{project_id}", response_class=HTMLResponse)
async def project_detail(request: Request, project_id: int, db: Session = Depends(get_db)):
    """Detail page for a single project."""
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        log.warning("Projectdetail 404: id=%s", project_id)
        raise HTTPException(status_code=404, detail="Project not found")
    return templates.TemplateResponse(
        request=request,
        name="project_detail.html",
        context={
            "project": project,
            "description_html": render_markdown(project.description),
        },
    )


@app.get("/contact", response_class=HTMLResponse)
async def contact(request: Request):
    """Contactpagina."""
    return templates.TemplateResponse(request=request, name="contact.html", context={})


@app.get("/sitemap.xml")
async def sitemap_xml(request: Request):
    """Eenvoudige XML sitemap voor zoekmachines."""
    base = str(request.base_url).rstrip("/")
    urls = [
        f"{base}/",
        f"{base}/projects",
        f"{base}/contact",
    ]
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join([f"  <url><loc>{u}</loc></url>\n" for u in urls])
        + "</urlset>"
    )
    return Response(content=body, media_type="application/xml")


@app.get("/robots.txt")
async def robots_txt(request: Request):
    """Robots-regels met verwijzing naar sitemap."""
    base = str(request.base_url).rstrip("/")
    body = f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n"
    return Response(content=body, media_type="text/plain")


@app.get("/favicon.ico")
async def favicon_ico_redirect():
    """Voorkom favicon 404's door standaard naar statische favicon te wijzen."""
    return RedirectResponse(url="/static/favicon.svg", status_code=302)


# ============================================================
# ADMIN ROUTES
# ============================================================

@app.get("/admin/login", response_class=HTMLResponse)
async def admin_login(request: Request, error: str | None = None):
    """Inlogpagina voor het admin-paneel."""
    if is_logged_in(request):
        return RedirectResponse(url="/admin", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="admin/login.html",
        context={"error": error},
    )


@app.post("/admin/login", dependencies=[Depends(verify_admin_csrf)])
async def admin_login_post(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    csrf_token: str = Form(""),
):
    """Verwerkt het inlogformulier (met rate limiting per IP)."""
    ip = _get_client_ip(request)

    if _is_rate_limited(ip):
        log.warning("Login geblokkeerd door rate limiter: ip=%s username=%r", ip, username)
        return RedirectResponse(url="/admin/login?error=ratelimit", status_code=302)

    if check_credentials(username, password):
        _clear_login_failures(ip)
        request.session["admin_logged_in"] = True
        # Roteer het CSRF-token na login om session-fixation te voorkomen.
        request.session["csrf_token"] = secrets.token_urlsafe(32)
        log.info("Admin succesvol ingelogd (username=%s ip=%s)", username, ip)
        return RedirectResponse(url="/admin", status_code=302)

    _record_login_failure(ip)
    log.warning(
        "Mislukte loginpoging #%s voor ip=%s username=%r",
        len(_login_failures[ip]),
        ip,
        username,
    )
    return RedirectResponse(url="/admin/login?error=1", status_code=302)


@app.get("/admin/logout")
async def admin_logout(request: Request):
    """Logt de admin uit en wist de sessie."""
    log.info("Admin uitgelogd")
    request.session.clear()
    return RedirectResponse(url="/admin/login", status_code=302)


@app.get("/admin", response_class=HTMLResponse)
@require_login
async def admin_dashboard(request: Request, db: Session = Depends(get_db)):
    """Admin dashboard met overzicht van alle projecten."""
    all_projects = (
        db.query(models.Project)
        .order_by(models.Project.display_order, models.Project.id)
        .all()
    )
    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={"projects": all_projects},
    )




@app.get("/admin/hero")
@require_login
async def admin_hero_legacy_redirect():
    """Legacy endpoint na verwijderen van HeroImage-databasebeheer."""
    return RedirectResponse(url="/admin", status_code=302)


@app.get("/admin/projects/new", response_class=HTMLResponse)
@require_login
async def admin_new_project(request: Request):
    """Formulier om een nieuw project aan te maken (CREATE)."""
    return templates.TemplateResponse(
        request=request,
        name="admin/editor.html",
        context={"project": None, "action": "create"},
    )


@app.post("/admin/projects/new", dependencies=[Depends(verify_admin_csrf)])
@require_login
async def admin_create_project(
    request: Request,
    title: str = Form(...),
    description: str = Form(...),
    tech_stack: str = Form(...),
    github_link: str = Form(""),
    live_link: str = Form(""),
    image_url: str = Form(""),
    extra_images: str = Form(""),
    is_featured: bool = Form(False),
    display_order: int = Form(0),
    db: Session = Depends(get_db),
):
    """Persist a new project (CREATE)."""
    try:
        project = models.Project(
            title=title,
            description=description,
            tech_stack=tech_stack,
            github_link=github_link or None,
            live_link=live_link or None,
            image_url=image_url or None,
            extra_images=extra_images or None,
            is_featured=is_featured,
            display_order=display_order,
        )
    except ValueError as e:
        log.warning("Project aanmaken geweigerd (validatie): %s", e)
        raise HTTPException(status_code=422, detail=str(e)) from e
    db.add(project)
    db.commit()
    db.refresh(project)
    log.info("Project aangemaakt id=%s title=%r", project.id, title)
    return RedirectResponse(url="/admin", status_code=302)


@app.get("/admin/projects/{project_id}/edit", response_class=HTMLResponse)
@require_login
async def admin_edit_project(
    request: Request, project_id: int, db: Session = Depends(get_db)
):
    """Formulier om een bestaand project te bewerken (UPDATE)."""
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        log.warning("Admin bewerkformulier 404: project_id=%s", project_id)
        raise HTTPException(status_code=404, detail="Project not found")
    return templates.TemplateResponse(
        request=request,
        name="admin/editor.html",
        context={"project": project, "action": "update"},
    )


@app.post("/admin/projects/{project_id}/edit", dependencies=[Depends(verify_admin_csrf)])
@require_login
async def admin_update_project(
    request: Request,
    project_id: int,
    title: str = Form(...),
    description: str = Form(...),
    tech_stack: str = Form(...),
    github_link: str = Form(""),
    live_link: str = Form(""),
    image_url: str = Form(""),
    extra_images: str = Form(""),
    is_featured: bool = Form(False),
    display_order: int = Form(0),
    db: Session = Depends(get_db),
):
    """Update an existing project."""
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        log.warning("Project bijwerken 404: project_id=%s", project_id)
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        project.title = title
        project.description = description
        project.tech_stack = tech_stack
        project.github_link = github_link or None
        project.live_link = live_link or None
        project.image_url = image_url or None
        project.extra_images = extra_images or None
    except ValueError as e:
        log.warning("Project bijwerken geweigerd id=%s (validatie): %s", project_id, e)
        raise HTTPException(status_code=422, detail=str(e)) from e

    project.is_featured = is_featured
    project.display_order = display_order
    db.commit()
    log.info("Project bijgewerkt id=%s title=%r", project_id, title)
    return RedirectResponse(url="/admin", status_code=302)


@app.post("/admin/projects/{project_id}/delete", dependencies=[Depends(verify_admin_csrf)])
@require_login
async def admin_delete_project(
    request: Request,
    project_id: int,
    db: Session = Depends(get_db),
):
    """Verwijdert een project uit de database (DELETE)."""
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        log.warning("Project verwijderen 404: project_id=%s", project_id)
        raise HTTPException(status_code=404, detail="Project not found")
    title = project.title
    db.delete(project)
    db.commit()
    log.info("Project verwijderd id=%s title=%r", project_id, title)
    return RedirectResponse(url="/admin", status_code=302)
