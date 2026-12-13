from typing import Dict, List, Optional, Union, cast

from fastapi import APIRouter, Body, Path, Query, Response, Security

from ...context import ctx
from ...dao import (
    ActivityType,
    Artifact,
    Chapter,
    Job,
    LanguageCode,
    Novel,
    NovelSort,
    User,
    UserRole,
    Volume,
)
from ...exceptions import ServerErrors
from ..models import GlossaryPreviewRequest, NovelToc, Paginated
from ..models.assist import (
    Glossary,
    GlossaryEntries,
    GlossaryEntry,
    GlossaryImpact,
    GlossaryImportResult,
    GlossaryLockRequest,
    GlossaryMap,
    GlossaryMergeRequest,
    GlossaryMergeResult,
    GlossaryPreview,
    GlossaryRejectedAllowRequest,
    GlossaryReviewRequest,
)
from ..security import ensure_admin, ensure_user

# The root router
router = APIRouter()


def _require_glossary_edit(user: User) -> None:
    # Glossary terms feed future translations, so editing has the same tier gate.
    if not ctx.tier.translation_enabled(user):
        raise ServerErrors.tier_not_allowed


@router.get(
    "s",
    summary="Returns a list of novels",
)
def list_novels(
    search: str = Query(default="", help="Search query"),
    offset: int = Query(default=0, ge=0, help="Offset"),
    limit: int = Query(default=20, ge=1, le=100, help="Limit"),
    domain: str = Query(default="", help="Domain name"),
    language: Optional[LanguageCode] = Query(default=None, help="Source language code"),
    display_language: Optional[LanguageCode] = Query(
        default=None,
        help="Show a translated title, author and synopsis when one exists in this language",
    ),
    tags: List[str] = Query(default=[], help="Match novels having all of these tags"),
    manga: Optional[bool] = Query(default=None, help="Filter manga/comic entries"),
    mtl: Optional[bool] = Query(default=None, help="Filter machine-translated entries"),
    min_chapters: int = Query(default=0, ge=0, help="Minimum chapter count"),
    sort: NovelSort = Query(default=NovelSort.updated, help="Sort order"),
) -> Paginated[Novel]:
    return ctx.novels.list(
        limit=limit,
        offset=offset,
        search=search.strip(),
        domain=domain.strip(),
        language=language.value if language else None,
        display_language=display_language.value if display_language else None,
        tags=[t.strip() for t in tags if t.strip()],
        manga=manga,
        mtl=mtl,
        min_chapters=min_chapters,
        sort=sort,
    )


@router.get(
    "/domains",
    summary="Returns a list of sources that are used in available novels",
)
def list_sources() -> Dict[str, int]:
    return ctx.novels.list_domains()


@router.get(
    "/tags",
    summary="Returns tags used across available novels with their counts",
)
def list_tags() -> Dict[str, int]:
    return ctx.novels.list_tags()


@router.get("/{novel_id}", summary="Returns a novel")
def get_novel(
    novel_id: str = Path(),
    language: Optional[LanguageCode] = Query(default=None),
    user: User = Security(ensure_user),
) -> Novel:
    # Resolve first: `novel_id` may be a slug, and activity is keyed by the id.
    novel = ctx.novels.get(novel_id, language)
    ctx.activity.record(user.id, ActivityType.NOVEL, novel.id)
    if language:
        ctx.activity.record(user.id, ActivityType.NOVEL_TRANSLATION, novel.id)
    return novel


@router.get("/{novel_id}/languages", summary="Gets available translation languages")
def get_novel_languages(
    novel_id: str = Path(),
) -> List[LanguageCode]:
    return ctx.novels.list_translation_languages(ctx.novels.resolve_id(novel_id))


@router.get("/{novel_id}/toc", summary="Gets the full table of contents")
def get_novel_toc(
    novel_id: str = Path(),
    language: Optional[LanguageCode] = Query(default=None),
) -> NovelToc:
    """Every chapter of a novel in one payload, for a whole-list TOC.

    `novel_id` may be the id or the slug, like the other novel routes.
    """
    novel = ctx.novels.get(novel_id)
    return NovelToc(
        novel_id=novel.id,
        volumes=ctx.volumes.list(novel.id, language),
        chapters=ctx.chapters.list_toc(novel.id, language),
    )


@router.get("/{novel_id}/volumes", summary="Gets volumes")
async def get_novel_volumes(
    novel_id: str = Path(),
    language: Optional[LanguageCode] = Query(default=None),
) -> List[Volume]:
    return ctx.volumes.list(ctx.novels.resolve_id(novel_id), language)


@router.get("/{novel_id}/chapters", summary="Gets all chapters")
async def get_novel_chapters(
    novel_id: str = Path(),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    language: Optional[LanguageCode] = Query(default=None),
) -> Paginated[Chapter]:
    return ctx.chapters.list_page(
        limit=limit,
        offset=offset,
        novel_id=ctx.novels.resolve_id(novel_id),
        language=language,
    )


@router.get("/{novel_id}/artifacts", summary="Gets latest artifacts")
async def get_novel_artifacts(
    user: User = Security(ensure_user),
    novel_id: str = Path(),
    language: Optional[LanguageCode] = Query(default=None),
    volume: Optional[int] = Query(default=None),
) -> List[Artifact]:
    user_id = None if user.role == UserRole.ADMIN else user.id
    return ctx.artifacts.list_latest(
        ctx.novels.resolve_id(novel_id), language, volume, user_id=user_id
    )


@router.get(
    "/{novel_id}/glossaries",
    summary="Gets translation glossaries by language",
    response_model=Union[GlossaryMap, GlossaryEntries],
)
def get_novel_glossaries(
    novel_id: str = Path(),
    language: Optional[LanguageCode] = Query(default=None),
    details: bool = Query(
        default=False,
        description="Return each language as {terms, details} instead of a flat map",
    ),
) -> Union[GlossaryMap, GlossaryEntries]:
    return ctx.novels.list_glossaries(
        ctx.novels.resolve_id(novel_id), language, include_details=details
    )


@router.get(
    "/{novel_id}/glossary/job",
    summary="Gets the active glossary build job for a language",
)
def get_novel_glossary_job(
    novel_id: str = Path(),
    language: Optional[LanguageCode] = Query(default=None),
) -> Optional[Job]:
    return ctx.jobs.get_active_glossary(
        ctx.novels.resolve_id(novel_id),
        language.value if language else None,
    )


@router.post(
    "/{novel_id}/glossary/preview",
    summary="Previews locally mined glossary candidates without a model call",
    response_model=GlossaryPreview,
)
def preview_novel_glossary(
    novel_id: str = Path(),
    body: GlossaryPreviewRequest = Body(),
    language: Optional[LanguageCode] = Query(default=None),
) -> GlossaryPreview:
    return cast(
        GlossaryPreview,
        ctx.novels.preview_glossary(
            ctx.novels.resolve_id(novel_id),
            language,
            chapter_limit=body.chapter_limit,
            extractor=body.extractor,
            ngram_min_freq=body.ngram_min_freq,
            max_candidates=body.max_candidates,
            min_frequency=body.min_frequency,
        ),
    )


@router.get(
    "/{novel_id}/glossary/impact",
    summary="Lists translated chapters that use an old glossary term",
    response_model=GlossaryImpact,
)
def get_novel_glossary_impact(
    novel_id: str = Path(),
    language: Optional[LanguageCode] = Query(default=None),
    user: User = Security(ensure_user),
) -> GlossaryImpact:
    return cast(
        GlossaryImpact,
        ctx.novels.glossary_impact(
            ctx.novels.resolve_id(novel_id),
            language,
        ),
    )


@router.get(
    "/{novel_id}/glossary/export",
    summary="Downloads one language's glossary as a UTF-8 CSV",
)
def export_novel_glossary(
    novel_id: str = Path(),
    language: Optional[LanguageCode] = Query(default=None),
) -> Response:
    content, filename = ctx.novels.export_glossary(
        ctx.novels.resolve_id(novel_id),
        language,
    )
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/{novel_id}/glossary/import",
    summary="Imports glossary terms from a CSV; locked terms are skipped",
    response_model=GlossaryImportResult,
)
def import_novel_glossary(
    novel_id: str = Path(),
    language: LanguageCode = Query(),
    revision: Optional[int] = Query(
        default=None,
        ge=0,
        description="The revision returned by the details read; checked before the import",
    ),
    body: bytes = Body(media_type="text/csv"),
    user: User = Security(ensure_user),
) -> GlossaryImportResult:
    _require_glossary_edit(user)
    return cast(
        GlossaryImportResult,
        ctx.novels.import_glossary(
            ctx.novels.resolve_id(novel_id),
            language,
            body,
            expected_revision=revision,
        ),
    )


@router.post(
    "/{novel_id}/glossary/lock",
    summary="Locks or unlocks one glossary term",
    response_model=GlossaryEntry,
)
def lock_novel_glossary(
    novel_id: str = Path(),
    language: LanguageCode = Query(),
    body: GlossaryLockRequest = Body(),
    user: User = Security(ensure_user),
) -> GlossaryEntry:
    _require_glossary_edit(user)
    return cast(
        GlossaryEntry,
        ctx.novels.set_glossary_lock(
            ctx.novels.resolve_id(novel_id),
            language,
            body.source,
            body.locked,
            body.revision,
        ),
    )


@router.post(
    "/{novel_id}/glossary/review",
    summary="Saves the review call and reason of glossary terms",
    response_model=GlossaryEntry,
)
def save_novel_glossary_review(
    novel_id: str = Path(),
    language: LanguageCode = Query(),
    body: GlossaryReviewRequest = Body(),
    user: User = Security(ensure_user),
) -> GlossaryEntry:
    _require_glossary_edit(user)
    return cast(
        GlossaryEntry,
        ctx.novels.set_glossary_review(
            ctx.novels.resolve_id(novel_id),
            language,
            body.review,
            body.revision,
        ),
    )


@router.post(
    "/{novel_id}/glossary/rejected/allow",
    summary="Allows rejected terms back into later glossary builds",
    response_model=GlossaryEntry,
)
def allow_rejected_glossary_terms(
    novel_id: str = Path(),
    language: LanguageCode = Query(),
    body: GlossaryRejectedAllowRequest = Body(),
    user: User = Security(ensure_user),
) -> GlossaryEntry:
    _require_glossary_edit(user)
    return cast(
        GlossaryEntry,
        ctx.novels.allow_rejected(
            ctx.novels.resolve_id(novel_id),
            language,
            body.term,
            body.revision,
        ),
    )


@router.post(
    "/{novel_id}/glossary/merge",
    summary="Merges one glossary term into another and records the dropped term",
    response_model=GlossaryMergeResult,
)
def merge_novel_glossary_terms(
    novel_id: str = Path(),
    language: LanguageCode = Query(),
    body: GlossaryMergeRequest = Body(),
    user: User = Security(ensure_user),
) -> GlossaryMergeResult:
    _require_glossary_edit(user)
    return cast(
        GlossaryMergeResult,
        ctx.novels.merge_glossary_terms(
            ctx.novels.resolve_id(novel_id),
            language,
            body.source,
            body.target,
            body.revision,
        ),
    )


@router.put(
    "/{novel_id}/glossary",
    summary="Replaces the translation glossary of a language",
    response_model=Glossary,
)
def update_novel_glossary(
    novel_id: str = Path(),
    language: LanguageCode = Query(),
    terms: Dict[str, str] = Body(),
    revision: Optional[int] = Query(
        default=None,
        ge=0,
        description="The revision returned by the details read; a mismatching save is rejected",
    ),
    user: User = Security(ensure_user),
) -> Glossary:
    _require_glossary_edit(user)
    return ctx.novels.update_glossary(
        ctx.novels.resolve_id(novel_id), language, terms, expected_revision=revision
    )


@router.get("/{novel_id}/recommended", summary="Gets recommended novels based on similarity")
def get_novel_recommended(
    novel_id: str = Path(),
    limit: int = Query(default=8, ge=4, le=20),
) -> List[Novel]:
    return ctx.recommendations.get(ctx.novels.resolve_id(novel_id), limit)


@router.delete(
    "/{novel_id}",
    summary="Removes a novel, or only one translation of it when a language is given",
    dependencies=[Security(ensure_admin)],
)
def delete_novel(
    novel_id: str = Path(),
    language: Optional[LanguageCode] = Query(default=None),
) -> bool:
    ctx.novels.delete(ctx.novels.resolve_id(novel_id), language)
    return True
