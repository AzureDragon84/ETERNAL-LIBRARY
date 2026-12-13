from fastapi import APIRouter, Security

from ..security import ensure_admin, ensure_user
from .admin import router as admin
from .artifacts import router as artifact
from .assist import router as assist
from .auth import router as auth
from .chapters import router as chapter
from .history import router as history
from .jobs import router as job
from .libraries import router as library
from .llm import router as llm
from .meta import router as metadata
from .novels import router as novel
from .settings import router as settings
from .sources import router as sources
from .users import router as user
from .volumes import router as volume

router = APIRouter()

router.include_router(
    auth,
    prefix="/auth",
    tags=["Auth"],
)

router.include_router(
    user,
    prefix="/user",
    tags=["Users"],
    dependencies=[Security(ensure_admin)],
)

router.include_router(
    settings,
    prefix="/settings",
    tags=["Settings"],
    dependencies=[Security(ensure_user)],
)

router.include_router(
    job,
    prefix="/job",
    tags=["Jobs"],
    dependencies=[Security(ensure_user)],
)

router.include_router(
    novel,
    prefix="/novel",
    tags=["Novels"],
    dependencies=[Security(ensure_user)],
)

router.include_router(
    library,
    prefix="/library",
    tags=["Libraries"],
    dependencies=[Security(ensure_user)],
)

router.include_router(
    volume,
    prefix="/volume",
    tags=["Volumes"],
    dependencies=[Security(ensure_user)],
)

router.include_router(
    chapter,
    prefix="/chapter",
    tags=["Chapters"],
    dependencies=[Security(ensure_user)],
)

router.include_router(
    artifact,
    prefix="/artifact",
    tags=["Artifacts"],
    dependencies=[Security(ensure_user)],
)

router.include_router(
    history,
    prefix="/read-history",
    tags=["Read History"],
    dependencies=[Security(ensure_user)],
)

router.include_router(
    metadata,
    prefix="/meta",
    tags=["Metadata"],
)

router.include_router(
    sources,
    prefix="/source",
    tags=["Sources"],
    dependencies=[Security(ensure_user)],
)

router.include_router(
    admin,
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Security(ensure_admin)],
)

router.include_router(
    llm,
    prefix="/admin/llm",
    tags=["LLM"],
    dependencies=[Security(ensure_admin)],
)

router.include_router(
    assist,
    prefix="/assist",
    tags=["Summaries & Audio"],
    dependencies=[Security(ensure_user)],
)


@router.api_route("/ping", methods=["GET", "HEAD", "OPTIONS"], include_in_schema=False)
def ping() -> str:
    return "pong"
