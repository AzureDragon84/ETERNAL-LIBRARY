from typing import Optional

from fastapi import APIRouter, Body, Path, Query, Response, Security

from ...context import ctx
from ...dao import Job, JobPriority, JobStatus, JobType, User, UserRole
from ...exceptions import ServerErrors
from ...services.jobs import batch_cache
from ...services.llm.models import require
from ..models import (
    BuildGlossaryRequest,
    ExportRequest,
    FetchChaptersRequest,
    FetchLatestRequest,
    FetchMissingChaptersRequest,
    FetchNovelsRequest,
    FetchVolumesRequest,
    MakeArtifactsRequest,
    NarrateChaptersRequest,
    Paginated,
    SearchSourceRequest,
    SummarizeChaptersRequest,
    TranslateChaptersRequest,
    TranslateNovelsRequest,
    TranslateVolumesRequest,
)
from ..security import ensure_user

# The root router
router = APIRouter()


def _checked_model(value: Optional[str]) -> Optional[str]:
    """Reject an unknown model at job creation, not at request time."""
    if not value:
        return None
    try:
        require(value)
    except ValueError as error:
        raise ServerErrors.invalid_request.with_extra(str(error)) from error
    return value


@router.get(
    "s",
    summary="Returns a list of jobs",
    dependencies=[Security(ensure_user)],
)
def list_jobs(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    type: Optional[JobType] = Query(default=None),
    user_id: Optional[str] = Query(default=None),
    status: Optional[JobStatus] = Query(default=None),
    priority: Optional[JobPriority] = Query(default=None),
    parent_job_id: Optional[str] = Query(default=None),
    is_done: Optional[bool] = Query(default=None),
    user: User = Security(ensure_user),
) -> Paginated[Job]:
    if user.role != UserRole.ADMIN:
        user_id = user.id
    page = ctx.jobs.list(
        limit=limit,
        offset=offset,
        user_id=user_id,
        job_type=type,
        status=status,
        is_done=is_done,
        priority=priority,
        parent_job_id=parent_job_id,
    )
    return Paginated(
        total=page.total,
        offset=page.offset,
        limit=page.limit,
        items=page.items,
    )


@router.delete("/{job_id}", summary="Deletes a job")
def delete_job(
    user: User = Security(ensure_user),
    job_id: str = Path(),
) -> bool:
    ctx.jobs.verify_access(user, job_id)
    ctx.scheduler.stop_job(job_id)
    ctx.jobs.delete(job_id)
    return True


@router.get("/{job_id}", summary="Gets job details")
def get_job(
    user: User = Security(ensure_user),
    job_id: str = Path(),
) -> Job:
    ctx.jobs.verify_access(user, job_id)
    return ctx.jobs.get(job_id)


@router.post("/{job_id}/cancel", summary="Cancel a job")
def cancel_job(
    user: User = Security(ensure_user),
    job_id: str = Path(),
) -> bool:
    user_id = ctx.jobs.verify_access(user, job_id)
    who = "user" if user.id == user_id else "admin"
    ctx.scheduler.stop_job(job_id)
    ctx.jobs.cancel(job_id, who)
    return True


@router.post("/{job_id}/replay", summary="Replay a job")
def replay_job(
    user: User = Security(ensure_user),
    job_id: str = Path(),
) -> Job:
    ctx.jobs.verify_access(user, job_id)
    job = ctx.jobs.get(job_id)
    data = dict(**job.extra)
    if job.type == JobType.GLOSSARY:
        # A run from before the cache table kept its batches in the row.
        legacy = data.pop("glossary_resume", None)
        if isinstance(legacy, dict):
            batch_cache.import_batches(job.id, legacy)
        # Drop the report of the run that failed, so the new job does not start
        # with an old error or old progress counts. The paid batches are copied
        # from the cache table after the new job exists.
        data = {
            key: value
            for key, value in data.items()
            if key != "traceback" and not key.startswith("glossary_")
        }
        # The handler copies the paid batches before it builds a prompt.
        data["glossary_cache_from"] = job.id
    if job.type in (JobType.SEARCH_ALL_SOURCES, JobType.SEARCH_SOURCE):
        data["search_results"] = []
    if job.type == JobType.EXPORT:
        next_job = ctx.jobs._create(
            user=user,
            data=data,
            type=job.type,
            depends_on=job.depends_on,
        )
        return ctx.jobs.set_total(next_job, len(data.get("chapter_serials") or []) + 1)
    return ctx.jobs._create(
        user=user,
        data=data,
        type=job.type,
        depends_on=job.depends_on,
    )


@router.post("/create/fetch-novels", summary="Create a job to fetch multiple novels")
def fetch_novels(
    user: User = Security(ensure_user),
    body: FetchNovelsRequest = Body(),
) -> Job:
    urls = [str(url) for url in body.urls]
    if not urls:
        raise ServerErrors.no_novels_to_download
    if len(urls) == 1:
        return ctx.jobs.fetch_novel(user, urls[0], full=body.full)
    if body.full and not ctx.tier.full_novel_batch_allowed(user):
        raise ServerErrors.full_novel_not_allowed
    return ctx.jobs.fetch_many_novels(user, *urls, full=body.full)


@router.post(
    "/create/fetch-volumes", summary="Create a job to fetch all chapter contents for the volumes"
)
def fetch_volumes(
    user: User = Security(ensure_user),
    body: FetchVolumesRequest = Body(),
) -> Job:
    volumes = list(set(body.volumes))
    if not volumes:
        raise ServerErrors.no_volumes_to_download
    if len(volumes) == 1:
        return ctx.jobs.fetch_volume(user, volumes[0])
    return ctx.jobs.fetch_many_volumes(user, *volumes)


@router.post("/create/fetch-chapters", summary="Create a job to fetch chapter contents")
def fetch_chapters(
    user: User = Security(ensure_user),
    body: FetchChaptersRequest = Body(),
) -> Job:
    chapters = list(set(body.chapters))
    if not chapters:
        raise ServerErrors.no_chapters_to_download
    if len(chapters) == 1:
        return ctx.jobs.fetch_chapter(user, chapters[0])
    return ctx.jobs.fetch_many_chapters(user, *chapters)


@router.post("/create/make-artifacts", summary="Create a job to make novel artifacts")
def make_artifacts(
    user: User = Security(ensure_user),
    body: MakeArtifactsRequest = Body(),
    response: Response = Response(),
) -> Job:
    novel_id = ctx.novels.resolve_id(body.novel_id)
    requested = list(dict.fromkeys(body.formats))
    enabled = ctx.tier.enabled_formats(user)
    formats = [fmt for fmt in requested if fmt in enabled]
    rejected = [fmt.value for fmt in requested if fmt not in enabled]
    if not formats:
        raise ServerErrors.no_artifacts_to_create
    if rejected and response is not None:
        # The response stays the created Job (the SPA contract); the header
        # tells the caller which requested formats the tier dropped.
        response.headers["X-Rejected-Formats"] = ",".join(rejected)
    if body.volume is not None:
        # validate the volume exists for this novel (raises if not found)
        ctx.volumes.find(novel_id, body.volume)
    return ctx.jobs.make_many_artifacts(
        user,
        novel_id,
        *formats,
        language=body.language,
        volume=body.volume,
    )


@router.post("/create/export", summary="Create a background range-based zip export")
def create_export(
    user: User = Security(ensure_user),
    body: ExportRequest = Body(),
) -> Job:
    novel_id = ctx.novels.resolve_id(body.novel_id)
    serials = ctx.exports.resolve_serials(novel_id, body.ranges)
    contents = list(dict.fromkeys(body.contents))
    profiles = ctx.exports.summary_profiles(contents, body.summary_profiles)
    return ctx.jobs.create_export(
        user,
        novel_id,
        serials,
        ranges=body.ranges,
        contents=contents,
        summary_profiles=profiles,
        language=body.language,
    )


@router.post(
    "/create/fetch-missing",
    summary="Create a job to fetch missing (not yet downloaded) chapters for a novel",
)
def fetch_missing_chapters(
    user: User = Security(ensure_user),
    body: FetchMissingChaptersRequest = Body(),
) -> Job:
    return ctx.jobs.fetch_missing_chapters(user, ctx.novels.resolve_id(body.novel_id))


@router.post(
    "/create/fetch-latest",
    summary="Refresh metadata, download missing chapters, then make artifacts",
)
def fetch_latest(
    user: User = Security(ensure_user),
    body: FetchLatestRequest = Body(),
) -> Job:
    return ctx.jobs.fetch_latest(user, ctx.novels.resolve_id(body.novel_id))


@router.post("/create/translate-novels", summary="Create a job to translate novels")
def translate_novels(
    user: User = Security(ensure_user),
    body: TranslateNovelsRequest = Body(),
) -> Job:
    if not ctx.config.translator.enabled:
        raise ServerErrors.translation_disabled
    if not ctx.tier.translation_enabled(user):
        raise ServerErrors.tier_not_allowed
    novel_ids = list(dict.fromkeys(ctx.novels.resolve_id(n) for n in body.novel_ids))
    if not novel_ids:
        raise ServerErrors.no_novels_to_download
    # Full-novel translation and multi-novel batches fan out into many chapters.
    if (body.full or len(novel_ids) > 1) and not ctx.tier.batch_translation_enabled(user):
        raise ServerErrors.tier_not_allowed
    if len(novel_ids) == 1:
        return ctx.jobs.translate_novel(user, novel_ids[0], body.language, full=body.full)
    return ctx.jobs.translate_many_novels(user, *novel_ids, language=body.language, full=body.full)


@router.post("/create/translate-volumes", summary="Create a job to translate volumes")
def translate_volumes(
    user: User = Security(ensure_user),
    body: TranslateVolumesRequest = Body(),
) -> Job:
    if not ctx.config.translator.enabled:
        raise ServerErrors.translation_disabled
    if not ctx.tier.translation_enabled(user):
        raise ServerErrors.tier_not_allowed
    volume_ids = list(set(body.volumes))
    if not volume_ids:
        raise ServerErrors.no_volumes_to_download
    # Any volume translation fans out into every chapter it contains.
    if not ctx.tier.batch_translation_enabled(user):
        raise ServerErrors.tier_not_allowed
    if len(volume_ids) == 1:
        return ctx.jobs.translate_volume(user, volume_ids[0], body.language)
    return ctx.jobs.translate_many_volumes(user, *volume_ids, language=body.language)


@router.post("/create/translate-chapters", summary="Create a job to translate chapter contents")
def translate_chapters(
    user: User = Security(ensure_user),
    body: TranslateChaptersRequest = Body(),
) -> Job:
    if not ctx.config.translator.enabled:
        raise ServerErrors.translation_disabled
    if not ctx.tier.translation_enabled(user):
        raise ServerErrors.tier_not_allowed
    chapters = list(set(body.chapters))
    if not chapters:
        raise ServerErrors.no_chapters_to_download
    if len(chapters) > 1 and not ctx.tier.batch_translation_enabled(user):
        raise ServerErrors.tier_not_allowed
    model = _checked_model(body.model)
    if len(chapters) == 1:
        return ctx.jobs.translate_chapter(
            user,
            chapters[0],
            body.language,
            allow_oversize_split=body.allow_oversize_split,
            model=model,
        )
    return ctx.jobs.translate_many_chapters(
        user,
        *chapters,
        language=body.language,
        allow_oversize_split=body.allow_oversize_split,
        model=model,
    )


@router.post("/create/summarize", summary="Create a job to summarize chapters")
def summarize_chapters(
    user: User = Security(ensure_user),
    body: SummarizeChaptersRequest = Body(),
) -> Job:
    if not ctx.config.translator.enabled:
        raise ServerErrors.translation_disabled
    chapters = list(dict.fromkeys(body.chapters))
    if not chapters:
        raise ServerErrors.no_chapters_to_download
    return ctx.jobs.summarize_many(
        user,
        chapters,
        body.profiles,
        body.target_language or body.language,
        chapters_per_request=body.chapters_per_request,
        redo=body.redo,
        model=_checked_model(body.model),
    )


@router.post("/create/narrate", summary="Create a job to narrate chapters or summaries")
def narrate_chapters(
    user: User = Security(ensure_user),
    body: NarrateChaptersRequest = Body(),
) -> Job:
    chapters = list(dict.fromkeys(body.chapters))
    if not chapters:
        raise ServerErrors.no_chapters_to_download
    return ctx.jobs.narrate_many(
        user,
        chapters,
        body.sources,
        body.profiles,
        body.target_language or body.language,
        voice=body.voice,
        system_voice=body.system_voice,
        rate=body.rate,
        pitch=body.pitch,
    )


@router.post(
    "/create/build-glossary",
    summary="Create a job to build or enrich a novel's translation glossary",
)
def build_glossary(
    user: User = Security(ensure_user),
    body: BuildGlossaryRequest = Body(),
) -> Job:
    if not ctx.config.translator.enabled:
        raise ServerErrors.translation_disabled
    if not ctx.tier.translation_enabled(user):
        raise ServerErrors.tier_not_allowed
    return ctx.jobs.build_glossary(
        user,
        ctx.novels.resolve_id(body.novel_id),
        body.language,
        chapter_limit=body.chapter_limit,
        model=_checked_model(body.model),
        extractor=body.extractor,
        ngram_min_freq=body.ngram_min_freq,
        max_candidates=body.max_candidates,
        min_frequency=body.min_frequency,
        details_only=body.details_only,
    )


@router.post("/create/search-sources", summary="Create a job to search novels in available sources")
def search_sources(
    user: User = Security(ensure_user),
    body: SearchSourceRequest = Body(),
) -> Job:
    if body.domain:
        return ctx.jobs.search_single_source(user, body.query, body.domain)
    else:
        return ctx.jobs.search_all_sources(user, body.query)
