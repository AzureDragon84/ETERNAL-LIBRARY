"""Coverage preflight: what a novel has in a target language (PLAN_LLM.md B9).

Summaries and narration usually read a *target* language, default `en`, never
the novel's own language. A chapter is usable when a translation in that
language exists, or when the raw text may be used: the novel is already in the
target language, or its language is unknown and the text is not CJK. Otherwise
the chapter is missing and a job refuses with `not_translated` instead of
failing halfway through. Summary requests may opt into the original text with
`allow_source`, and `auto` uses it only when no translation exists.

`/api/assist/coverage` and the job handlers call the same functions, so the
counts the dashboard shows are the set a job will accept.
"""

from __future__ import annotations

from hashlib import sha256
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

import sqlmodel as sq

from ..context import ctx
from ..dao import (
    Chapter,
    ChapterSummary,
    ChapterTranslation,
    LanguageCode,
    Narration,
    NovelGlossary,
)
from . import glossary as glossary_service
from .llm.translate import html_to_text

CJK_RE = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
CJK_THRESHOLD = 0.2


class NotTranslated(RuntimeError):
    """No usable text in the target language."""

    def __init__(self, chapter_serial: int, language: str, missing: int = 1) -> None:
        self.chapter_serial = int(chapter_serial)
        self.language = language
        self.missing = int(missing)
        if self.missing > 1:
            message = (
                f"not_translated: {self.missing} chapters are not translated to {language}; "
                "translate them first"
            )
        else:
            message = (
                f"not_translated: chapter {self.chapter_serial} is not translated to "
                f"{language}; translate it first"
            )
        super().__init__(message)


def resolve_language(language: Optional[str] = None) -> str:
    """The requested target language, else the configured default (`en`)."""
    value = str(language or "").strip().lower()
    if value:
        return value
    return str(ctx.config.translator.target_language or "en").strip().lower() or "en"


def language_codes(language: Optional[str] = None) -> List[str]:
    """The target and its base code, so `en-US` finds an `en` row."""
    target = resolve_language(language)
    return list(dict.fromkeys([target, target.split("-")[0]]))


def is_cjk_text(text: str) -> bool:
    sample = (text or "")[:4000]
    if not sample:
        return False
    return len(CJK_RE.findall(sample)) / len(sample) > CJK_THRESHOLD


def summary_source() -> str:
    """The configured summary text choice: translation, source, or auto."""
    value = str(getattr(ctx.config.translator, "summary_source", "translation") or "")
    value = value.strip().lower()
    return value if value in ("translation", "source", "auto") else "translation"


def raw_allowed(
    novel_language: Optional[str],
    language: Optional[str],
    text: str = "",
) -> bool:
    """Whether original text may be used for this target language.

    A known language must match the target. An unknown language is accepted only
    when the text itself is not CJK, which is the case for an English scrape
    whose source never recorded a language.
    """
    target = resolve_language(language)
    novel_lang = str(novel_language or "").strip().lower()
    if not novel_lang:
        return not is_cjk_text(text)
    return novel_lang.split("-")[0] == target.split("-")[0]


def find_translation(chapter: Chapter, language: Optional[str] = None):
    """An available translation row in the target language, if any."""
    for code in language_codes(language):
        # A configured code may not be one this build knows; skip it rather
        # than failing the whole lookup for one stray setting.
        try:
            language_code = LanguageCode(code)
        except ValueError:
            continue
        row = ctx.chapters.get_chapter_translation(chapter, language_code)
        if row and row.is_available:
            return row
    return None


def read_source(
    chapter: Chapter,
    language: Optional[str] = None,
    *,
    allow_source: bool = False,
    prefer_source: bool = False,
) -> Dict[str, Any]:
    """Best text for a summary or narration, or raise `NotTranslated`.

    `allow_source` accepts the original text even when it is not in the target
    language. `prefer_source` skips an existing translation, which is what the
    `source` summary setting asks for. Narration keeps both flags off.

    Returns the title and language of the chosen text alongside the plain text
    and its hash, so a stored summary can be matched to its source later.
    """
    target = resolve_language(language)
    translation = None if prefer_source else find_translation(chapter, target)
    if translation is not None:
        html = ctx.files.load_text(translation.content_file)
        text = html_to_text(html)
        title = translation.chapter_title or chapter.title
        lang = translation.language
        translated = True
    else:
        novel = ctx.novels.get(chapter.novel_id)
        if not chapter.is_available:
            raise RuntimeError(f"Chapter {chapter.serial} has no content")
        html = ctx.files.load_text(chapter.content_file)
        text = html_to_text(html)
        if not allow_source and not raw_allowed(novel.language, target, text):
            raise NotTranslated(chapter.serial, target)
        title = chapter.title
        lang = str(novel.language or target).strip().lower() or target
        translated = False

    if not text.strip():
        raise RuntimeError(f"Chapter {chapter.serial} has no text")
    return {
        "html": html,
        "text": text,
        "title": title,
        "language": lang,
        "hash": sha256(text.encode("utf-8")).hexdigest(),
        "translated": translated,
    }


def chapter_ready(chapter: Chapter, language: Optional[str] = None) -> bool:
    """Whether a chapter can be summarized or narrated without translating it."""
    target = resolve_language(language)
    if find_translation(chapter, target) is not None:
        return True
    if not chapter.is_available:
        return False
    novel = ctx.novels.get(chapter.novel_id)
    novel_lang = str(novel.language or "").strip().lower()
    if novel_lang:
        return raw_allowed(novel_lang, target)
    text = html_to_text(ctx.files.load_text(chapter.content_file))
    return raw_allowed(None, target, text)


def summary_ready(chapter: Chapter, language: Optional[str] = None) -> bool:
    """Whether a summary can read this chapter under the current source setting."""
    mode = summary_source()
    if mode == "source":
        return bool(chapter.is_available)
    ready = chapter_ready(chapter, language)
    if mode == "auto":
        return ready or bool(chapter.is_available)
    return ready


def missing_summary(
    chapter_ids: Sequence[str],
    language: Optional[str] = None,
) -> List[Chapter]:
    """Chapters with no text the current summary source can read."""
    ids = list(dict.fromkeys(chapter_ids))
    if not ids:
        return []
    found = {chapter.id: chapter for chapter in ctx.chapters.get_many(ids)}
    return [
        found[chapter_id]
        for chapter_id in ids
        if chapter_id in found and not summary_ready(found[chapter_id], language)
    ]


def require_summary(
    chapter_ids: Sequence[str],
    language: Optional[str] = None,
) -> str:
    """Raise `NotTranslated` with the missing count for a summary request."""
    target = resolve_language(language)
    missing = missing_summary(chapter_ids, target)
    if missing:
        raise NotTranslated(missing[0].serial, target, missing=len(missing))
    return target


def missing_translation(
    chapter_ids: Sequence[str],
    language: Optional[str] = None,
) -> List[Chapter]:
    """Chapters with no usable text in the target language, in input order."""
    ids = list(dict.fromkeys(chapter_ids))
    if not ids:
        return []
    found = {chapter.id: chapter for chapter in ctx.chapters.get_many(ids)}
    return [
        found[chapter_id]
        for chapter_id in ids
        if chapter_id in found and not chapter_ready(found[chapter_id], language)
    ]


def require_translation(
    chapter_ids: Sequence[str],
    language: Optional[str] = None,
) -> str:
    """Raise `NotTranslated` with the missing count; return the target language."""
    target = resolve_language(language)
    missing = missing_translation(chapter_ids, target)
    if missing:
        raise NotTranslated(missing[0].serial, target, missing=len(missing))
    return target


# --------------------------------------------------------------------------- coverage
def _translation_flags(novel_id: str, language: str) -> tuple[Set[int], Set[int]]:
    """Available translations and the serials that use an old term version."""
    codes = language_codes(language)
    with ctx.db.session() as sess:
        rows = sess.exec(
            sq.select(ChapterTranslation).where(
                ChapterTranslation.novel_id == novel_id,
                sq.col(ChapterTranslation.language).in_(codes),
            )
        ).all()
        glossary_rows = sess.exec(
            sq.select(NovelGlossary).where(
                sq.col(NovelGlossary.novel_id) == novel_id,
                sq.col(NovelGlossary.language).in_(codes),
            )
        ).all()

    version_maps = {
        entry.language: glossary_service.live_versions(
            dict(entry.terms),
            entry.extra,
        )
        for entry in glossary_rows
    }

    available: Set[int] = set()
    stale: Set[int] = set()
    for row in rows:
        if not row.is_available:
            continue
        available.add(row.chapter_serial)
        versions = version_maps.get(row.language)
        if versions is None:
            versions = version_maps.get(row.language.split("-")[0])
        used = glossary_service.used_versions(row.extra)
        if glossary_service.stale_used(used, versions or {}):
            stale.add(row.chapter_serial)
    return available, stale


def _summary_rows(novel_id: str, language: str) -> List[ChapterSummary]:
    codes = language_codes(language)
    with ctx.db.session() as sess:
        return list(
            sess.exec(
                sq.select(ChapterSummary).where(
                    ChapterSummary.novel_id == novel_id,
                    sq.col(ChapterSummary.language).in_(codes),
                )
            ).all()
        )


def _narration_rows(novel_id: str, language: str) -> List[Narration]:
    codes = language_codes(language)
    with ctx.db.session() as sess:
        return list(
            sess.exec(
                sq.select(Narration).where(
                    Narration.novel_id == novel_id,
                    sq.col(Narration.language).in_(codes),
                )
            ).all()
        )


def _narration_available(row: Narration) -> bool:
    if not row.audio_artifact_id:
        return False
    try:
        ctx.artifacts.get(row.audio_artifact_id)
        return True
    except Exception:
        return False


def _narration_label(row: Narration) -> str:
    if row.source == "summary":
        return f"summary:{row.profile}" if row.profile else "summary"
    return "full"


def _blank_counts(profiles: Iterable[str]) -> Dict[str, Any]:
    return {
        "chapters": 0,
        "translated": 0,
        "native": 0,
        "ready": 0,
        "stale": 0,
        "missing": 0,
        "summarized": {name: 0 for name in profiles},
        "narrated": {"full": 0, **{f"summary:{name}": 0 for name in profiles}},
    }


def _add(stats: Dict[str, Any], item: Dict[str, Any]) -> None:
    stats["chapters"] += 1
    stats["translated"] += 1 if item["translated"] else 0
    stats["native"] += 1 if item["native"] else 0
    stats["ready"] += 1 if item["ready"] else 0
    stats["stale"] += 1 if item.get("stale") else 0
    stats["missing"] += 0 if item["ready"] else 1
    for profile in item["summaries"]:
        stats["summarized"][profile] = stats["summarized"].get(profile, 0) + 1
    for label in item["narrations"]:
        stats["narrated"][label] = stats["narrated"].get(label, 0) + 1


def novel_coverage(
    novel_id: str,
    language: Optional[str] = None,
    profiles: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Per-chapter flags and totals for a novel in a target language."""
    novel = ctx.novels.get(novel_id)
    target = resolve_language(language)
    requested = [str(name) for name in (profiles or []) if str(name).strip()]
    if not requested:
        requested = [profile.name for profile in ctx.summarizer.profiles()]

    with ctx.db.session() as sess:
        rows = sess.exec(
            sq.select(Chapter.id, Chapter.serial, Chapter.title, Chapter.volume_id)
            .where(Chapter.novel_id == novel.id)
            .order_by(sq.col(Chapter.serial).asc())
        ).all()

    translated, stale_translations = _translation_flags(novel.id, target)
    summary_rows = [row for row in _summary_rows(novel.id, target) if row.is_available]
    narration_rows = [row for row in _narration_rows(novel.id, target) if _narration_available(row)]

    summary_map: Dict[int, Set[str]] = {}
    for row in summary_rows:
        summary_map.setdefault(row.chapter_serial, set()).add(row.profile)
    narration_map: Dict[int, Set[str]] = {}
    for row in narration_rows:
        narration_map.setdefault(row.chapter_serial, set()).add(_narration_label(row))

    all_profiles = list(dict.fromkeys(requested + sorted({row.profile for row in summary_rows})))

    # A novel of unknown language is sampled once: if its text is not CJK the raw
    # path applies to every chapter, instead of reading 2,000+ content files.
    novel_lang = str(novel.language or "").strip().lower()
    native_all = raw_allowed(novel_lang, target)
    if not novel_lang:
        for chapter_id, _serial, _title, _volume_id in rows:
            chapter = ctx.chapters.get(chapter_id)
            if chapter.is_available:
                sample = html_to_text(ctx.files.load_text(chapter.content_file))
                native_all = raw_allowed(None, target, sample)
                break

    chapters: List[Dict[str, Any]] = []
    mode = summary_source()
    for chapter_id, serial, title, volume_id in rows:
        translated_flag = serial in translated
        native_flag = False
        if not translated_flag and native_all:
            native_flag = ctx.files.exists(Chapter.content_path(novel.id, serial))
        ready = translated_flag or native_flag
        can_summarize = ready
        if mode in ("source", "auto"):
            has_raw = ctx.files.exists(Chapter.content_path(novel.id, serial))
            can_summarize = has_raw if mode == "source" else (ready or has_raw)
        chapters.append(
            {
                "id": chapter_id,
                "serial": serial,
                "title": title,
                "volume_id": volume_id,
                "translated": translated_flag,
                "native": native_flag,
                "stale": translated_flag and serial in stale_translations,
                "ready": ready,
                "summary_ready": can_summarize,
                "summaries": sorted(summary_map.get(serial, set())),
                "narrations": sorted(narration_map.get(serial, set())),
            }
        )

    totals = _blank_counts(all_profiles)
    for item in chapters:
        _add(totals, item)

    volumes = ctx.volumes.list(novel.id)
    volume_stats = {volume.id: _blank_counts(all_profiles) for volume in volumes}
    unassigned = _blank_counts(all_profiles)
    for item in chapters:
        stats = volume_stats.get(item["volume_id"] or "")
        _add(stats if stats is not None else unassigned, item)

    volume_rows = [
        {
            "volume_id": volume.id,
            "serial": volume.serial,
            "title": volume.title,
            **volume_stats[volume.id],
        }
        for volume in volumes
    ]
    if unassigned["chapters"]:
        volume_rows.append({"volume_id": None, "serial": 0, "title": "", **unassigned})

    return {
        "novel_id": novel.id,
        "novel_title": novel.title,
        "language": target,
        "novel_language": novel.language,
        "summary_source": mode,
        "profiles": all_profiles,
        "totals": totals,
        "volumes": volume_rows,
        "chapters": chapters,
        "missing_translation": [
            {"id": item["id"], "serial": item["serial"], "title": item["title"]}
            for item in chapters
            if not item["ready"]
        ],
    }


class CoverageService:
    def language(self, language: Optional[str] = None) -> str:
        return resolve_language(language)

    def novel(
        self,
        novel_id: str,
        language: Optional[str] = None,
        profiles: Optional[Sequence[str]] = None,
    ) -> Dict[str, Any]:
        return novel_coverage(novel_id, language, profiles)

    def read_source(
        self,
        chapter: Chapter,
        language: Optional[str] = None,
        *,
        allow_source: bool = False,
        prefer_source: bool = False,
    ) -> Dict[str, Any]:
        return read_source(
            chapter,
            language,
            allow_source=allow_source,
            prefer_source=prefer_source,
        )

    def missing(self, chapter_ids: Sequence[str], language: Optional[str] = None) -> List[Chapter]:
        return missing_translation(chapter_ids, language)

    def missing_summary(
        self, chapter_ids: Sequence[str], language: Optional[str] = None
    ) -> List[Chapter]:
        return missing_summary(chapter_ids, language)

    def require(self, chapter_ids: Sequence[str], language: Optional[str] = None) -> str:
        return require_translation(chapter_ids, language)

    def require_summary(
        self, chapter_ids: Sequence[str], language: Optional[str] = None
    ) -> str:
        return require_summary(chapter_ids, language)
