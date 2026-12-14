import asyncio
from contextlib import asynccontextmanager
import logging
import mimetypes
from pathlib import Path
import threading
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse

from ..assets.version import get_version
from ..context import ctx
from ..exceptions import ServerErrors, get_exception_handlers
from .api import router as api
from .middleware.staticfiles import CustomStaticFiles, StaticFilesGuard

# The SPA is the single build committed next to this module and produced from
# `ui/`. Hashed assets may change between builds, so revalidate them
# instead of caching them as immutable.
web_dir = (Path(__file__).parent / "web").absolute()

logger = logging.getLogger(__name__)


def _backfill_glossary_stale() -> None:
    """Store the stale-term scan for glossaries written before it existed.

    The glossary page reads stored rows only, so an old glossary needs its
    first scan. Idempotent, and skipped once every chapter has a row.
    """
    try:
        count = ctx.novels.backfill_glossary_stale()
        if count:
            logger.info("Scanned %d glossaries for stale chapters", count)
    except Exception:
        logger.exception("Glossary stale scan backfill failed")


def _backfill_novel_slugs() -> None:
    """Give novels created before slugs existed one, off the startup path.

    Runs in a thread so a large library never delays the server coming up; the
    work is idempotent and only touches rows where the slug is still NULL.
    """
    try:
        from ..services.slugs import backfill

        count = backfill()
        if count:
            logger.info("Assigned URL slugs to %d novels", count)
    except Exception:
        logger.exception("Novel slug backfill failed")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        ctx.setup()
        ctx.mail.start()
        ctx.scheduler.start()
        ctx.recommendations.warmup()
        threading.Thread(
            target=_backfill_novel_slugs,
            name="novel-slug-backfill",
            daemon=True,
        ).start()
        threading.Thread(
            target=_backfill_glossary_stale,
            name="glossary-stale-backfill",
            daemon=True,
        ).start()
        yield
    finally:
        ctx.destroy()


app = FastAPI(
    version=get_version(),
    title="Eternal Library",
    description="Download novels from online sources and generate e-books",
    lifespan=lifespan,
    exception_handlers=get_exception_handlers(),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    contact={
        "email": "lncrawl@pm.me",
        "name": "Eternal Library",
        "url": "https://github.com/lncrawl/lightnovel-crawler",
    },
    license_info={
        "name": "License: GPLv3",
        "url": "https://raw.githubusercontent.com/lncrawl/lightnovel-crawler/dev/LICENSE",
    },
)


# Add middleares
# The SPA is served from this origin, so normal use needs no cross-origin
# grant. Allow only the configured base URL plus the local Vite dev origins; a
# wildcard with credentials would let any site call the API with the stored
# bearer token.
_cors_origins = []
_parsed_base = urlparse(ctx.config.server.base_url)
if _parsed_base.scheme and _parsed_base.netloc:
    _cors_origins.append(f"{_parsed_base.scheme}://{_parsed_base.netloc}")
_cors_origins += ["http://localhost:5173", "http://127.0.0.1:5173"]

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=list(dict.fromkeys(_cors_origins)),
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Refresh-Token", "X-Rejected-Formats"],
)

app.add_middleware(
    GZipMiddleware,
    minimum_size=1000,
)

app.add_middleware(StaticFilesGuard, prefix="/static")


# Add APIs
app.include_router(api, prefix="/api")


# Mount static files
app.mount("/static", CustomStaticFiles(), name="static")


# Lightweight liveness probe — no auth, used by Docker healthcheck
@app.get("/health", include_in_schema=False)
async def health():
    job_count = ctx.jobs.count()
    user_count = ctx.users.count()
    return {
        "status": "ok",
        "version": get_version(),
        "users": user_count,
        "jobs": job_count,
    }


# Mount frontend
@app.get("/{fallback:path}", include_in_schema=False)
async def serve_web(fallback: str):
    # Unknown API paths must fail fast, not silently serve the SPA shell.
    if fallback == "api" or fallback.startswith("api/"):
        raise ServerErrors.not_found
    target_file = web_dir.joinpath(fallback)
    if not target_file.is_relative_to(web_dir):
        raise ServerErrors.not_found
    loop = asyncio.get_event_loop()
    if not await loop.run_in_executor(None, target_file.is_file):
        target_file = web_dir / "index.html"
    mime_type, _ = mimetypes.guess_type(target_file)
    if not mime_type:
        mime_type = "application/octet-stream"
    if mime_type == "text/javascript":
        mime_type = "application/javascript"
    if target_file.name in {"index.html", "sw.js"}:
        return FileResponse(
            target_file,
            media_type=mime_type,
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )
    return FileResponse(
        target_file,
        media_type=mime_type,
        headers={"Cache-Control": "no-cache"},
    )
