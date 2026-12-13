from typing import List, Optional

from fastapi import APIRouter, Path, Query, Response

from ...context import ctx
from ...exceptions import ServerErrors
from ...services.calculator import estimate
from ..models.assist import (
    ChapterSummaryItem,
    NarrationDetail,
    NovelCoverage,
    SummaryDetail,
    SummaryPage,
    TranslationEstimate,
    TranslationEstimateRequest,
)

router = APIRouter()


@router.get(
    "/coverage",
    summary="Per-chapter translation/summary/audio coverage",
    response_model=NovelCoverage,
)
def get_coverage(
    novel_id: str = Query(description="Novel id or slug"),
    language: Optional[str] = Query(
        default=None,
        description="Target language; defaults to translator.target_language (`en`)",
    ),
    profiles: List[str] = Query(
        default=[],
        description="Summary profiles to flag; empty means every configured profile",
    ),
) -> dict:
    return ctx.coverage.novel(novel_id, language, profiles)


@router.post(
    "/estimate",
    summary="Estimate translation tokens for stored chapters",
    response_model=TranslationEstimate,
)
def estimate_translation(body: TranslationEstimateRequest) -> dict:
    try:
        return estimate(
            body.novel_id,
            body.chapter_serials,
            operation="translate",
            target_language=body.target_language,
        )
    except (ValueError, RuntimeError) as error:
        raise ServerErrors.invalid_request.with_extra(str(error)) from error


@router.get("/summaries", summary="List stored summaries", response_model=SummaryPage)
def list_summaries(
    novel_id: Optional[str] = Query(default=None, description="Novel id or slug"),
    profile: Optional[str] = Query(default=None, description="Summary profile"),
    language: Optional[str] = Query(default=None, description="Language of the summaries"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    return ctx.summarizer.list_page(
        novel_id=novel_id,
        profile=profile,
        language=language,
        offset=offset,
        limit=limit,
    )


@router.get("/summaries/export", summary="Download a novel's summaries as a zip")
def export_summaries(
    novel_id: str = Query(description="Novel id or slug"),
    profile: str = Query(description="Summary profile to export"),
    language: Optional[str] = Query(
        default=None,
        description="Language of the summaries; defaults to translator.target_language",
    ),
) -> Response:
    data, filename, count = ctx.summarizer.export_archive(novel_id, profile, language)
    if not count:
        raise ServerErrors.no_summaries.with_extra(
            f"No {profile} summaries in {ctx.coverage.language(language)} to export"
        )
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/summaries/chapter/{chapter_id}",
    summary="List a chapter's summaries",
    response_model=List[ChapterSummaryItem],
)
def list_chapter_summaries(
    chapter_id: str = Path(),
    language: Optional[str] = Query(default=None),
) -> list:
    chapter = ctx.chapters.get(chapter_id)
    return ctx.summarizer.list_for_chapter(chapter, language)


@router.get(
    "/summary/{summary_id}",
    summary="Read one summary",
    response_model=SummaryDetail,
)
def get_summary(summary_id: str = Path()) -> dict:
    row = ctx.summarizer.get(summary_id)
    return {
        "summary": ctx.summarizer.serialize(row),
        "content": ctx.summarizer.summary_text(row),
    }


@router.get(
    "/narrations/chapter/{chapter_id}",
    summary="List a chapter's narrations",
    response_model=List[NarrationDetail],
)
def list_narrations(
    chapter_id: str = Path(),
    language: Optional[str] = Query(default=None),
) -> list:
    chapter = ctx.chapters.get(chapter_id)
    return ctx.narrator.list_for_chapter(chapter, language)


@router.get(
    "/narration/{narration_id}",
    summary="Read one narration",
    response_model=NarrationDetail,
)
def get_narration(narration_id: str = Path()) -> dict:
    return ctx.narrator.get_detail(narration_id)
