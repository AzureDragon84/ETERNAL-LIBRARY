from typing import List, Optional

from fastapi import APIRouter, Path, Query, Security

from ...context import ctx
from ...dao import Artifact, LanguageCode, OutputFormat, User, UserRole
from ..models import Paginated
from ..security import ensure_user

# The root router
router = APIRouter()


@router.get(
    "s",
    summary="Returns a list of artifacts",
    dependencies=[Security(ensure_user)],
)
def list_artifacts(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    job_id: Optional[str] = Query(default=None),
    user_id: Optional[str] = Query(default=None),
    novel_id: Optional[str] = Query(default=None),
    format: Optional[OutputFormat] = Query(default=None),
    language: Optional[LanguageCode] = Query(default=None),
    volume: Optional[int] = Query(default=None),
    user: User = Security(ensure_user),
) -> Paginated[Artifact]:
    if user.role != UserRole.ADMIN:
        user_id = user.id
    return ctx.artifacts.list(
        limit=limit,
        offset=offset,
        user_id=user_id,
        job_id=job_id,
        format=format,
        novel_id=novel_id,
        language=language,
        volume=volume,
    )


@router.get("/enabled-formats", summary="Returns a list of enabled formats for the current user")
def get_enabled_formats(
    user: User = Security(ensure_user),
) -> List[OutputFormat]:
    return list(sorted(ctx.tier.enabled_formats(user)))


@router.get("/{artifact_id}", summary="Returns a artifact")
def get_artifact(
    user: User = Security(ensure_user),
    artifact_id: str = Path(),
) -> Artifact:
    return ctx.artifacts.verify_access(user, artifact_id)
