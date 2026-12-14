from __future__ import annotations

from threading import Lock
from typing import Any, Callable, Iterable, List, Optional, Sequence, TypeVar, Union

from sqlalchemy.orm import aliased
import sqlmodel as sq
from sqlmodel import Session

from ...context import ctx
from ...dao import (
    ActivityType,
    GlossaryBatchCache,
    Job,
    JobPriority,
    JobStatus,
    JobType,
    LanguageCode,
    Novel,
    OutputFormat,
    User,
    UserRole,
)
from ...exceptions import ServerErrors
from ...server.models import Paginated
from ...utils.time_utils import current_timestamp
from .utils import select_ancestors, select_descendants

T = TypeVar("T")

# One glossary build per novel and target language. The lock closes the race
# between two requests that both see no active job before either creates one.
_GLOSSARY_LOCK = Lock()


def _lang(value: Optional[Union[LanguageCode, str]]) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, LanguageCode):
        return value.value
    return str(value)


def _target_language(value: Optional[Union[LanguageCode, str]]) -> str:
    """The requested target language, else the configured default (`en`)."""
    return _lang(value) or ctx.config.translator.target_language or "en"


_CHINESE_LANGUAGES = frozenset({"zh", "zh-cn", "zh-tw", "zh-hans", "zh-hant"})


def _is_chinese(novel: Novel) -> bool:
    language = (novel.language or "").strip().lower().replace("_", "-")
    return language in _CHINESE_LANGUAGES


# Job types that make HTTP requests to a single source domain in their own run().
# Only these are throttled to one running job per domain across the runner pool.
_DOMAIN_JOB_TYPES = frozenset(
    {
        JobType.NOVEL,
        JobType.FULL_NOVEL,
        JobType.CHAPTER,
        JobType.FETCH_MISSING,
        JobType.FETCH_LATEST,
        JobType.SEARCH_SOURCE,
    }
)


class JobService:
    # -------------------------------------------------------------------------
    #                               GET Jobs
    # -------------------------------------------------------------------------
    def list(
        self,
        offset: int = 0,
        limit: int = 20,
        *,
        user_id: Optional[str] = None,
        job_type: Optional[JobType] = None,
        priority: Optional[JobPriority] = None,
        status: Optional[JobStatus] = None,
        is_done: Optional[bool] = None,
        parent_job_id: Optional[str] = None,
    ) -> Paginated[Job]:
        with ctx.db.session() as sess:
            stmt = sq.select(Job)
            cnt = sq.select(sq.func.count()).select_from(Job)

            # Apply filters
            conditions: List[Any] = []
            if user_id is not None:
                conditions.append(Job.user_id == user_id)
            if job_type is not None:
                conditions.append(Job.type == job_type)
            if status is not None:
                conditions.append(Job.status == status)
            if is_done is not None:
                conditions.append(sq.col(Job.is_done).is_(bool(is_done)))
            if priority is not None:
                conditions.append(Job.priority == priority)
            if parent_job_id is not None:
                conditions.append(Job.parent_job_id == parent_job_id)
            else:
                conditions.append(
                    sq.or_(
                        Job.status == JobStatus.PAUSED,
                        sq.col(Job.parent_job_id).is_(None),
                    )
                )

            if conditions:
                stmt = stmt.where(*conditions)
                cnt = cnt.where(*conditions)

            # Apply sorting
            if parent_job_id is not None:
                stmt = stmt.order_by(sq.asc(Job.created_at))
            else:
                stmt = stmt.order_by(sq.desc(Job.created_at))

            # Apply pagination
            stmt = stmt.offset(offset).limit(limit)

            total = sess.exec(cnt).one()
            items = sess.exec(stmt).all()

            return Paginated(
                total=total,
                offset=offset,
                limit=limit,
                items=list(items),
            )

    def count(self) -> int:
        with ctx.db.session() as sess:
            return sess.scalar(sq.select(sq.func.count()).select_from(Job)) or 0

    def get(self, job_id: str) -> Job:
        with ctx.db.session() as sess:
            job = sess.get(Job, job_id)
            if not job:
                raise ServerErrors.no_such_job
            return job

    def get_user_id(self, job_id: str) -> Optional[str]:
        with ctx.db.session() as sess:
            stmt = sq.select(Job.user_id).where(Job.id == job_id)
            return sess.exec(stmt).first()

    def verify_access(self, user: User, job_id: str) -> str:
        user_id = self.get_user_id(job_id)
        if not user_id:
            raise ServerErrors.no_such_job
        if user_id != user.id and user.role != UserRole.ADMIN:
            raise ServerErrors.forbidden
        return user_id

    def get_children_ids(self, parent_job_id: str) -> List[str]:
        with ctx.db.session() as sess:
            stmt = sq.select(Job.id).where(Job.parent_job_id == parent_job_id)
            return list(sess.exec(stmt).all())

    def get_children(self, parent_job_id: str) -> List[Job]:
        with ctx.db.session() as sess:
            stmt = sq.select(Job).where(Job.parent_job_id == parent_job_id)
            return list(sess.exec(stmt).all())

    def get_chapter_job(self, user_id: str, chapter_id: str) -> Optional[Job]:
        with ctx.db.session() as sess:
            return sess.exec(
                sq.select(Job)
                .where(
                    Job.user_id == user_id,
                    Job.type == JobType.CHAPTER,
                    sq.col(Job.parent_job_id).is_(None),
                    Job.extra["chapter_id"].as_string() == chapter_id,
                )
                .limit(1)
            ).first()

    def get_active_glossary(
        self,
        novel_id: str,
        language: Optional[Union[LanguageCode, str]] = None,
    ) -> Optional[Job]:
        """The unfinished glossary job for a novel and target language, if any."""
        target = _target_language(language)
        with ctx.db.session() as sess:
            return sess.exec(
                sq.select(Job)
                .where(
                    Job.type == JobType.GLOSSARY,
                    sq.col(Job.is_done).is_(False),
                    Job.extra["novel_id"].as_string() == novel_id,
                    Job.extra["language"].as_string() == target,
                )
                .order_by(sq.desc(Job.created_at))
                .limit(1)
            ).first()

    def get_chapter_translation_job(
        self, user_id: str, chapter_id: str, language: LanguageCode
    ) -> Optional[Job]:
        with ctx.db.session() as sess:
            return sess.exec(
                sq.select(Job)
                .where(
                    Job.user_id == user_id,
                    Job.type == JobType.CHAPTER_TRANSLATION,
                    sq.col(Job.parent_job_id).is_(None),
                    Job.extra["chapter_id"].as_string() == chapter_id,
                    Job.extra["language"].as_string() == language,
                )
                .limit(1)
            ).first()

    def get_root(self, job_id: str) -> Optional[Job]:
        with ctx.db.session() as sess:
            return sess.scalar(
                sq.select(Job)
                .where(sq.col(Job.parent_job_id).is_(None))
                .where(sq.col(Job.id).in_(select_ancestors(job_id)))
                .limit(1)
            )

    # -------------------------------------------------------------------------
    #                              CREATE Jobs
    # -------------------------------------------------------------------------
    def fetch_novel(
        self,
        user: User,
        url: str,
        *,
        full: bool = False,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        domain = ctx.sources.get_domain(url)
        ctx.sources.get_source(domain)  # validate
        data.update({"url": url})
        novel = ctx.novels.find_by_url(url)
        if novel:
            data["novel_id"] = novel.id
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.FULL_NOVEL if full else JobType.NOVEL,
        )

    def fetch_many_novels(
        self,
        user: User,
        *urls: str,
        full: bool = False,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        data.update({"urls": list(set(urls))})
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.FULL_NOVEL_BATCH if full else JobType.NOVEL_BATCH,
        )

    def fetch_volume(
        self,
        user: User,
        volume_id: str,
        *,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        volume = ctx.volumes.get(volume_id)
        data.update(
            {
                "volume_id": volume_id,
                "volume_serial": volume.serial,
            }
        )
        if not data.get("novel_title"):
            novel = ctx.novels.get(volume.novel_id)
            data.update(
                {
                    "novel_id": novel.id,
                    "novel_title": novel.title,
                }
            )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.VOLUME,
        )

    def fetch_many_volumes(
        self,
        user: User,
        *volume_ids: str,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        data.update(
            {
                "volume_ids": volume_ids,
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.VOLUME_BATCH,
        )

    def fetch_chapter(
        self,
        user: User,
        chapter_id: str,
        *,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        chapter = ctx.chapters.get(chapter_id)
        data.update(
            {
                "chapter_id": chapter_id,
                "chapter_serial": chapter.serial,
            }
        )
        if not data.get("novel_title"):
            novel = ctx.novels.get(chapter.novel_id)
            data.update(
                {
                    "novel_id": novel.id,
                    "novel_title": novel.title,
                }
            )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.CHAPTER,
        )

    def fetch_many_chapters(
        self,
        user: User,
        *chapter_ids: str,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        data.update(
            {
                "chapter_ids": chapter_ids,
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.CHAPTER_BATCH,
        )

    def translate_chapter(
        self,
        user: User,
        chapter_id: str,
        language: LanguageCode,
        *,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        allow_oversize_split: bool = False,
        model: Optional[str] = None,
        **data: Any,
    ) -> Job:
        chapter = ctx.chapters.get(chapter_id)
        novel = ctx.novels.get(chapter.novel_id)
        self._ensure_translatable(novel, language)
        data.update(
            {
                "chapter_id": chapter_id,
                "chapter_serial": chapter.serial,
                "novel_id": novel.id,
                "novel_title": novel.title,
                "language": language,
                "allow_oversize_split": bool(allow_oversize_split),
                "model": model or "",
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.CHAPTER_TRANSLATION,
        )

    def translate_many_chapters(
        self,
        user: User,
        *chapter_ids: str,
        language: LanguageCode,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        allow_oversize_split: bool = False,
        model: Optional[str] = None,
        **data: Any,
    ) -> Job:
        for chapter_id in chapter_ids:
            chapter = ctx.chapters.get(chapter_id)
            self._ensure_translatable(ctx.novels.get(chapter.novel_id), language)
        data.update(
            {
                "chapter_ids": list(chapter_ids),
                "language": language,
                "allow_oversize_split": bool(allow_oversize_split),
                "model": model or "",
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.CHAPTER_TRANSLATION_BATCH,
        )

    def translate_novel(
        self,
        user: User,
        novel_id: str,
        language: LanguageCode,
        *,
        full: bool = False,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        novel = ctx.novels.get(novel_id)
        self._ensure_translatable(novel, language)
        data.update(
            {
                "novel_id": novel_id,
                "novel_title": novel.title,
                "language": language,
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.FULL_NOVEL_TRANSLATION if full else JobType.NOVEL_TRANSLATION,
        )

    def translate_many_novels(
        self,
        user: User,
        *novel_ids: str,
        language: LanguageCode,
        full: bool = False,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        for novel_id in novel_ids:
            self._ensure_translatable(ctx.novels.get(novel_id), language)
        data.update(
            {
                "novel_ids": list(novel_ids),
                "language": language,
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.FULL_NOVEL_TRANSLATION_BATCH if full else JobType.NOVEL_TRANSLATION_BATCH,
        )

    def translate_volume(
        self,
        user: User,
        volume_id: str,
        language: LanguageCode,
        *,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        volume = ctx.volumes.get(volume_id)
        novel = ctx.novels.get(volume.novel_id)
        self._ensure_translatable(novel, language)
        data.update(
            {
                "volume_id": volume_id,
                "volume_serial": volume.serial,
                "novel_id": novel.id,
                "novel_title": novel.title,
                "language": language,
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.VOLUME_TRANSLATION,
        )

    def translate_many_volumes(
        self,
        user: User,
        *volume_ids: str,
        language: LanguageCode,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        for volume_id in volume_ids:
            volume = ctx.volumes.get(volume_id)
            self._ensure_translatable(ctx.novels.get(volume.novel_id), language)
        data.update(
            {
                "volume_ids": list(volume_ids),
                "language": language,
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.VOLUME_TRANSLATION_BATCH,
        )

    def make_artifact(
        self,
        user: User,
        novel_id: str,
        format: OutputFormat,
        *,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        language: Optional[LanguageCode] = None,
        volume: Optional[int] = None,
        **data: Any,
    ) -> Job:
        data.update(
            {
                "novel_id": novel_id,
                "format": format,
                "language": language,
                "volume": volume,
            }
        )
        if not data.get("novel_title"):
            novel = ctx.novels.get(novel_id)
            data.update(
                {
                    "novel_title": novel.title,
                }
            )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.ARTIFACT,
        )

    def make_many_artifacts(
        self,
        user: User,
        novel_id: str,
        *formats: OutputFormat,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        language: Optional[LanguageCode] = None,
        volume: Optional[int] = None,
        **data: Any,
    ) -> Job:
        data.update(
            {
                "novel_id": novel_id,
                "formats": formats,
                "language": language,
                "volume": volume,
            }
        )
        if not data.get("novel_title"):
            novel = ctx.novels.get(novel_id)
            data.update(
                {
                    "novel_title": novel.title,
                }
            )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.ARTIFACT_BATCH,
        )

    def create_export(
        self,
        user: User,
        novel_id: str,
        serials: List[int],
        *,
        ranges: str,
        contents: Sequence[str],
        summary_profiles: List[str],
        language: Optional[Union[LanguageCode, str]] = None,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        novel = ctx.novels.get(novel_id)
        target = _target_language(language)
        data.update(
            {
                "novel_id": novel.id,
                "novel_title": novel.title,
                "chapter_serials": sorted({int(serial) for serial in serials}),
                "ranges": ranges,
                "contents": list(dict.fromkeys(contents)),
                "summary_profiles": list(dict.fromkeys(summary_profiles)),
                "language": target,
            }
        )
        job = self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.EXPORT,
        )
        # One unit per chapter plus one for writing and registering the zip.
        # Set it explicitly: the generic create path keeps the Job.total default
        # for a top-level row, so a range job would otherwise finish after the
        # first chapter and show no progress.
        return self.set_total(job, len(data["chapter_serials"]) + 1)

    def set_total(self, job: Job, total: int) -> Job:
        """Set a job's total after creation and return the refreshed row."""
        wanted = max(1, int(total))
        with ctx.db.session() as sess:
            self._update(sess, job.id, total=wanted)
            sess.commit()
        job.total = wanted
        return job

    def fetch_missing_chapters(
        self,
        user: User,
        novel_id: str,
        *,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        novel = ctx.novels.get(novel_id)
        data.update(
            {
                "novel_id": novel_id,
                "novel_title": novel.title,
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.FETCH_MISSING,
        )

    def fetch_latest(
        self,
        user: User,
        novel_id: str,
        *,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        novel = ctx.novels.get(novel_id)
        data.update(
            {
                "novel_id": novel_id,
                "novel_title": novel.title,
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.FETCH_LATEST,
        )

    def search_all_sources(
        self,
        user: User,
        query: str,
        *,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        data["search_results"] = []
        data["query"] = str(query).strip().casefold()
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.SEARCH_ALL_SOURCES,
        )

    def search_single_source(
        self,
        user: User,
        query: str,
        domain: str,
        *,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        data["domain"] = domain
        data["search_results"] = []
        data["query"] = str(query).strip().casefold()
        source = ctx.sources.get_source(domain)
        if not source.can_search:
            raise ServerErrors.search_not_supported.with_extra(domain)
        data["url"] = source.url
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            depends_on=depends_on,
            type=JobType.SEARCH_SOURCE,
        )

    def summarize_group(
        self,
        user: User,
        chapter_ids: List[str],
        profile: str,
        language: Optional[Union[LanguageCode, str]] = None,
        *,
        parent_id: Optional[str] = None,
        redo: bool = False,
        chapters_per_request: int = 1,
        model: Optional[str] = None,
        **data: Any,
    ) -> Job:
        """One request group: `chapter_ids` summarized with one profile."""
        ids = list(dict.fromkeys(chapter_ids))
        if not ids:
            raise ServerErrors.no_chapters_to_download
        target = _target_language(language)
        chapter = ctx.chapters.get(ids[0])
        novel = ctx.novels.get(chapter.novel_id)
        data.update(
            {
                "chapter_ids": ids,
                "profile": profile,
                "language": target,
                "target_language": target,
                "redo": bool(redo),
                "chapters_per_request": int(chapters_per_request),
                "chapter_serial": chapter.serial,
                "novel_id": novel.id,
                "novel_title": novel.title,
                "model": model or "",
            }
        )
        return self._create(user=user, data=data, parent_id=parent_id, type=JobType.SUMMARY)

    def summarize_many(
        self,
        user: User,
        chapter_ids: List[str],
        profiles: Optional[List[str]] = None,
        language: Optional[Union[LanguageCode, str]] = None,
        *,
        chapters_per_request: int = 1,
        redo: bool = False,
        parent_id: Optional[str] = None,
        model: Optional[str] = None,
        **data: Any,
    ) -> Job:
        """Summarize chapters per profile, packing up to `chapters_per_request` chapters into
        each request's token budget."""
        ids = list(dict.fromkeys(chapter_ids))
        if not ids:
            raise ServerErrors.no_chapters_to_download
        chosen = [name for name in (profiles or []) if name]
        if not chosen:
            chosen = [profile.name for profile in ctx.summarizer.profiles()]
        if not chosen:
            raise ServerErrors.invalid_request.with_extra("No summary profiles configured")
        per_request = max(1, int(chapters_per_request))
        target = _target_language(language)
        if len(ids) == 1:
            return self.summarize_group(
                user,
                ids,
                chosen[0],
                target,
                parent_id=parent_id,
                redo=redo,
                chapters_per_request=per_request,
                model=model,
            )

        chapter = ctx.chapters.get(ids[0])
        novel = ctx.novels.get(chapter.novel_id)
        data.update(
            {
                "chapter_ids": ids,
                "profiles": chosen,
                "language": target,
                "target_language": target,
                "redo": bool(redo),
                "chapters_per_request": per_request,
                "novel_id": novel.id,
                "novel_title": novel.title,
                "model": model or "",
            }
        )
        # The handler packs by reserved tokens and creates one child per group;
        # each child adds one to the parent's total.
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            type=JobType.SUMMARY_BATCH,
            total=1,
        )

    def narrate_chapter(
        self,
        user: User,
        chapter_id: str,
        *,
        source: str = "full",
        profile: str = "",
        language: Optional[Union[LanguageCode, str]] = None,
        voice: Optional[str] = None,
        system_voice: Optional[str] = None,
        rate: Optional[str] = None,
        pitch: Optional[str] = None,
        parent_id: Optional[str] = None,
        **data: Any,
    ) -> Job:
        chapter = ctx.chapters.get(chapter_id)
        novel = ctx.novels.get(chapter.novel_id)
        target = _target_language(language)
        data.update(
            {
                "chapter_id": chapter_id,
                "chapter_serial": chapter.serial,
                "source": source or "full",
                "profile": profile or "",
                "language": target,
                "target_language": target,
                "voice": voice,
                "system_voice": system_voice,
                "rate": rate,
                "pitch": pitch,
                "novel_id": novel.id,
                "novel_title": novel.title,
            }
        )
        return self._create(user=user, data=data, parent_id=parent_id, type=JobType.NARRATION)

    def narrate_many(
        self,
        user: User,
        chapter_ids: List[str],
        sources: Optional[List[str]] = None,
        profiles: Optional[List[str]] = None,
        language: Optional[Union[LanguageCode, str]] = None,
        *,
        voice: Optional[str] = None,
        system_voice: Optional[str] = None,
        rate: Optional[str] = None,
        pitch: Optional[str] = None,
        parent_id: Optional[str] = None,
        **data: Any,
    ) -> Job:
        """Narrate every (chapter, source) pair; summary sources repeat per profile."""
        ids = list(dict.fromkeys(chapter_ids))
        if not ids:
            raise ServerErrors.no_chapters_to_download
        chosen_sources = list(dict.fromkeys(sources or ["full"]))
        chosen_profiles = [name for name in (profiles or []) if name]
        combos = []
        for chapter_id in ids:
            for source in chosen_sources:
                if source == "summary":
                    combos.extend((chapter_id, "summary", name) for name in chosen_profiles)
                else:
                    combos.append((chapter_id, "full", ""))
        if not combos:
            raise ServerErrors.invalid_request.with_extra("No narration sources selected")
        if len(combos) == 1:
            chapter_id, source, profile = combos[0]
            return self.narrate_chapter(
                user,
                chapter_id,
                source=source,
                profile=profile,
                language=language,
                voice=voice,
                system_voice=system_voice,
                rate=rate,
                pitch=pitch,
                parent_id=parent_id,
            )

        chapter = ctx.chapters.get(ids[0])
        novel = ctx.novels.get(chapter.novel_id)
        target = _target_language(language)
        data.update(
            {
                "chapter_ids": ids,
                "sources": chosen_sources,
                "profiles": chosen_profiles,
                "language": target,
                "target_language": target,
                "voice": voice,
                "system_voice": system_voice,
                "rate": rate,
                "pitch": pitch,
                "novel_id": novel.id,
                "novel_title": novel.title,
            }
        )
        return self._create(
            user=user,
            data=data,
            parent_id=parent_id,
            type=JobType.NARRATION_BATCH,
            total=len(combos),
        )

    def build_glossary(
        self,
        user: User,
        novel_id: str,
        language: Optional[Union[LanguageCode, str]] = None,
        *,
        chapter_limit: int = 0,
        model: Optional[str] = None,
        extractor: str = "jieba",
        ngram_min_freq: int = 2,
        max_candidates: Optional[int] = None,
        min_frequency: int = 1,
        details_only: bool = False,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        **data: Any,
    ) -> Job:
        """Mine a novel's Chinese text and ask the model to resolve its glossary.

        `extractor` selects the candidate generator (`jieba`, `ngram` or
        `hybrid`) and is recorded on the job. `ngram_min_freq` is the occurrence
        floor for n-gram-only candidates. `max_candidates` defaults to 300 for
        jieba and 1000 for ngram/hybrid so the broader extractor is not cut off
        at the jieba limit. With `details_only`, existing terms are validated for
        their detail fields and the flat term map is left untouched. Returns the
        already-unfinished job instead of queueing a second one for the same
        novel and target language; the button uses that job to show progress.
        """
        novel = ctx.novels.get(novel_id)
        target = _target_language(language)
        extractor = str(extractor or "jieba")
        ngram_min_freq = max(1, min(20, int(ngram_min_freq or 2)))
        min_frequency = max(1, min(100, int(min_frequency or 1)))
        if max_candidates is None:
            max_candidates = 1000 if extractor in {"ngram", "hybrid"} else 300
        max_candidates = max(1, min(5000, int(max_candidates)))
        with _GLOSSARY_LOCK:
            active = self.get_active_glossary(novel.id, target)
            if active:
                return active
            data.update(
                {
                    "novel_id": novel.id,
                    "novel_title": novel.title,
                    "language": target,
                    "target_language": target,
                    "chapter_limit": max(0, int(chapter_limit or 0)),
                    "model": model or "",
                    "extractor": extractor,
                    "ngram_min_freq": ngram_min_freq,
                    "max_candidates": max_candidates,
                    "min_frequency": min_frequency,
                    "details_only": bool(details_only),
                }
            )
            return self._create(
                user=user,
                data=data,
                parent_id=parent_id,
                depends_on=depends_on,
                type=JobType.GLOSSARY,
            )

    # -------------------------------------------------------------------------
    #                              DELETE Jobs
    # -------------------------------------------------------------------------
    def delete(self, job_id: str) -> None:
        with ctx.db.session() as sess:
            result = sess.exec(
                sq.select(Job.done, Job.total, Job.failed).where(Job.id == job_id)
            ).first()
            if not result:
                return
            done, total, failed = result

            self._update_up(
                sess,
                job_id=job_id,
                done=Job.done - done,
                total=Job.total - total,
                failed=Job.failed - failed,
            )

            sa_deps = select_descendants(job_id, True)
            # SQLite does not enforce the foreign key, so the paid batches of
            # the deleted jobs go first, by the same id set.
            sess.exec(
                sq.delete(GlossaryBatchCache).where(sq.col(GlossaryBatchCache.job_id).in_(sa_deps))
            )
            sess.exec(sq.delete(Job).where(sq.col(Job.id).in_(sa_deps)))

            sess.commit()

    # -------------------------------------------------------------------------
    #                              CANCEL Jobs
    # -------------------------------------------------------------------------

    def cancel(self, job_id: str, who: str = "admin") -> None:
        # A handler may still be on this job. Set its signal first, so it stops
        # at the next step and cannot write a result after the cancel.
        from ..scheduler.runner import JobRunner

        JobRunner.cancel(job_id)
        with ctx.db.session() as sess:
            self._cancel_down(sess, job_id, True)
            self._fail(
                sess,
                job_id,
                reason=f"Canceled as the parent job was canceled by {who}",
            )
            self._update(
                sess,
                job_id,
                error=f"Canceled by {who}",
                status=JobStatus.CANCELED,
            )
            sess.commit()

    # -------------------------------------------------------------------------
    #                            Internal Methods
    # -------------------------------------------------------------------------
    def _get_active_job_count(
        self,
        sess: Session,
        user_id: str,
        types: Optional[List[JobType]] = None,
    ):
        stmt = sq.select(sq.func.count())
        stmt = stmt.select_from(Job)
        stmt = stmt.where(
            Job.user_id == user_id,
            sq.col(Job.is_done).is_(False),
            sq.col(Job.parent_job_id).is_(None),
        )
        if types:
            stmt = stmt.where(sq.col(Job.type).in_(types))
        return sess.scalar(stmt) or 0

    def _ensure_user_access_limit(self, sess: Session, user: User):
        limit = ctx.tier.max_active_jobs(user)
        if limit is not None:
            active = self._get_active_job_count(sess, user.id)
            if active >= limit:
                raise ServerErrors.job_limit_reached.with_extra(active)

        search_limit = ctx.tier.max_active_search_jobs(user)
        if search_limit is not None:
            active = self._get_active_job_count(
                sess,
                user.id,
                types=[
                    JobType.SEARCH_SOURCE,
                    JobType.SEARCH_ALL_SOURCES,
                ],
            )
            if active >= search_limit:
                raise ServerErrors.search_job_limit_reached.with_extra(active)

    def _ensure_translatable(self, novel: Novel, language: Union[LanguageCode, str]) -> None:
        if not _is_chinese(novel):
            raise ServerErrors.translation_source_not_chinese
        if _lang(language) != "en":
            raise ServerErrors.translation_target_not_english

    def _resolve_domain(self, type: JobType, data: dict) -> Optional[str]:
        """Resolve the single source domain for throttled crawl jobs (else None)."""
        if type not in _DOMAIN_JOB_TYPES:
            return None
        try:
            domain = data.get("domain")
            if domain:
                return domain
            url = data.get("url")
            if url:
                return ctx.sources.get_domain(url)
            novel_id = data.get("novel_id")
            if not novel_id and data.get("chapter_id"):
                novel_id = ctx.chapters.get(data["chapter_id"]).novel_id
            if novel_id:
                return ctx.novels.get(novel_id).domain
        except Exception:
            return None
        return None

    def _create(
        self,
        user: User,
        type: JobType,
        data: dict,
        parent_id: Optional[str] = None,
        depends_on: Optional[str] = None,
        total: int = 1,
    ) -> Job:
        with ctx.db.session() as sess:
            if parent_id is None:
                self._ensure_user_access_limit(sess, user)

            job = Job(
                type=type,
                extra=data,
                user_id=user.id,
                depends_on=depends_on,
                parent_job_id=parent_id,
                priority=ctx.tier.job_priority(user),
                domain=self._resolve_domain(type, data),
            )
            sess.add(job)

            self._update_up(
                sess,
                job.id,
                total=Job.total + total,
            )

            sess.commit()
            sess.refresh(job)

        if parent_id is None:
            ctx.activity.record(user.id, ActivityType.REQUEST, job.id)
        return job

    def _pending(
        self,
        artifact: Optional[bool] = None,
        skip_job_ids: Iterable[str] = [],
        skip_user_ids: Iterable[str] = [],
        skip_domains: Iterable[str] = [],
        skip_types: Iterable[JobType] = [],
        only_types: Iterable[JobType] = [],
    ) -> Optional[Job]:
        with ctx.db.session() as sess:
            stmt = sq.select(Job)

            job_alias = aliased(Job)
            dep_is_done = (
                sq.exists(1)
                .where(sq.col(job_alias.id) == Job.depends_on)
                .where(sq.col(job_alias.is_done).is_(True))
            )
            stmt = stmt.where(sq.or_(sq.col(Job.depends_on).is_(None), dep_is_done))

            job_is_new = sq.and_(
                Job.status == JobStatus.RUNNING,
                Job.done == 0,
            )
            stmt = stmt.where(
                sq.or_(
                    Job.status == JobStatus.PENDING,
                    job_is_new,
                )
            )

            if skip_job_ids:
                stmt = stmt.where(sq.col(Job.id).not_in(skip_job_ids))

            if skip_user_ids:
                stmt = stmt.where(
                    sq.or_(
                        Job.priority != JobPriority.LOW,
                        sq.col(Job.user_id).not_in(skip_user_ids),
                    )
                )

            if skip_domains:
                stmt = stmt.where(
                    sq.or_(
                        sq.col(Job.domain).is_(None),
                        sq.col(Job.domain).not_in(skip_domains),
                    )
                )

            if skip_types:
                stmt = stmt.where(sq.col(Job.type).not_in(skip_types))

            if only_types:
                stmt = stmt.where(sq.col(Job.type).in_(only_types))

            if artifact is not None:
                if artifact:
                    stmt = stmt.where(Job.type == JobType.ARTIFACT)
                else:
                    stmt = stmt.where(Job.type != JobType.ARTIFACT)

            stmt = stmt.order_by(
                sq.desc(Job.priority),
                sq.asc(Job.updated_at),
            )
            return sess.exec(stmt.limit(1)).first()

    def _update(self, sess: Session, job_id: str, **values) -> None:
        sess.exec(
            sq.update(Job)
            .where(
                sq.col(Job.id) == job_id,
            )
            .values(**values)
        )

    def _update_up(
        self,
        sess: Session,
        job_id: str,
        done=Job.done,
        total=Job.total,
        failed=Job.failed,
        inclusive: bool = False,
    ) -> None:
        now = current_timestamp()

        sa_done = done
        sa_total = total
        sa_failed = failed
        sa_is_done = sa_done == sa_total

        sa_status = sq.case(
            (sa_is_done, JobStatus.SUCCESS),
            else_=Job.status,
        )
        sa_started_at = sq.case(
            (sq.and_(sa_is_done, sq.col(Job.started_at).is_(None)), now),
            else_=Job.started_at,
        )
        sa_finished_at = sq.case(
            (sq.and_(sa_is_done, sq.col(Job.finished_at).is_(None)), now),
            else_=Job.finished_at,
        )

        sa_pars = select_ancestors(job_id, inclusive)
        sess.exec(
            sq.update(Job)
            .where(sq.col(Job.id).in_(sa_pars))
            .where(sq.col(Job.is_done).is_(False))
            .values(
                done=sa_done,
                total=sa_total,
                failed=sa_failed,
                status=sa_status,
                is_done=sa_is_done,
                started_at=sa_started_at,
                finished_at=sa_finished_at,
            )
        )

    def _cancel_down(self, sess: Session, job_id: str, inclusive=False) -> None:
        now = current_timestamp()
        sa_deps = select_descendants(job_id, inclusive)
        sess.exec(
            sq.update(Job)
            .where(
                sq.col(Job.id).in_(sa_deps),
                sq.col(Job.is_done).is_(False),
            )
            .values(
                is_done=True,
                status=JobStatus.CANCELED,
                error="Canceled by one of the parent",
                started_at=sq.func.coalesce(Job.started_at, now),
                finished_at=sq.func.coalesce(Job.finished_at, now),
            )
        )

    def _increment_up(self, sess: Session, job_id: str, step: int = 1) -> None:
        self._update_up(
            sess,
            job_id=job_id,
            inclusive=True,
            done=Job.done + step,
        )

    def _count_pending(self, sess: Session, job_id: str) -> int:
        return sess.exec(sq.select(Job.total - Job.done).where(Job.id == job_id)).one()

    def _success(self, sess: Session, job_id: str) -> None:
        pending = self._count_pending(sess, job_id)
        self._increment_up(sess, job_id, pending)

    def _fail(
        self,
        sess: Session,
        job_id: str,
        reason: str,
        extra: Optional[dict] = None,
    ) -> None:
        pending = self._count_pending(sess, job_id)
        self._update_up(
            sess,
            job_id=job_id,
            inclusive=True,
            done=Job.done + pending,
            failed=Job.failed + pending,
        )
        self._update(
            sess,
            job_id,
            error=reason,
            status=JobStatus.FAILED,
            extra=self._get_extra(sess, job_id, extra),
        )

    def fail_interrupted(self, started_before: int) -> int:
        """Fail jobs a previous server process left running.

        A data directory is owned by one server (SQLite plus an in-process
        scheduler), so a RUNNING row older than this process can only be an
        orphan: its worker thread died with the old process, and stopping at
        `started_before` keeps jobs claimed after boot out of the sweep.
        """
        with ctx.db.session() as sess:
            jobs = sess.exec(
                sq.select(Job).where(
                    sq.col(Job.status) == JobStatus.RUNNING,
                    sq.col(Job.is_done).is_(False),
                    sq.col(Job.started_at) < started_before,
                )
            ).all()
            for job in jobs:
                self._fail(
                    sess,
                    job.id,
                    "The server restarted while this job was running. "
                    "Start it again from Requests.",
                    {"interrupted": True},
                )
                # A batch child that never ran still points at this job as its
                # root. Left pending, the runner can neither skip it (the root
                # is not done) nor cancel it as dangling (the root is done), so
                # it waits forever. Cancel the subtree that never started.
                self._cancel_down(sess, job.id, False)
            sess.commit()

        if jobs:
            ctx.logger.warn(f"Marked {len(jobs)} interrupted job(s) as failed")
        return len(jobs)

    def _get_extra(
        self,
        sess: Session,
        job_id: str,
        updates: Union[dict, Callable[[dict], None], None],
    ) -> dict:
        current = sess.scalar(sq.select(Job.extra).where(Job.id == job_id))

        extra = dict(current or {})
        if callable(updates):
            updates(extra)
        elif updates:
            extra.update(updates)

        return extra

    def cancel_if_dangling(self, job: Job) -> bool:
        root = self.get_root(job.id)
        if root and not root.is_done:
            return False

        self.cancel(job.id)
        if root:
            if root.status == JobStatus.CANCELED:
                self.cancel(root.id)
            else:
                with ctx.db.session() as sess:
                    self._cancel_down(sess, root.id, False)
                    sess.commit()

        return True

    def update_extra(
        self,
        job: Union[Job, str],
        updates: Union[dict, Callable[[dict], None]],
    ) -> None:
        with ctx.db.session() as sess:
            job_id = job.id if isinstance(job, Job) else job
            extra = self._get_extra(sess, job_id, updates)
            sess.exec(sq.update(Job).where(sq.col(Job.id) == job_id).values(extra=extra))
            sess.commit()
            if isinstance(job, Job):
                job.extra = extra
