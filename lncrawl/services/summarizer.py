"""Chapter summaries (summarizer notebook).

A summary is a percent band of the source chapter's word count, produced either
one chapter per request or several chapters in one request. Multi-chapter
answers are split on `### FILE:` markers; a chapter the model skipped is retried
on its own before the job reports it as missing.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import io
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import zipfile

import sqlmodel as sq

from ..context import ctx
from ..dao import Chapter, ChapterSummary
from ..exceptions import AbortedException, ServerErrors
from .coverage import (
    NotTranslated,
    language_codes,
    read_source,
    resolve_language,
    summary_source,
)
from .glossary import summary_is_stale
from .llm.estimate import (
    DEFAULT_REQUEST_TOKENS,
    estimate_words,
    group_cost,
    pack_groups,
    summary_tokens,
)
from .llm.gemini import AuthError, LLMError, ModelError, RateLimitedError, RequestError
from .llm.prompts import summary_prompt
from .llm.retry import retry_call

logger = logging.getLogger(__name__)

FILE_MARKER = re.compile(r"^\s*###\s*FILE:\s*(.+?)\s*$", re.MULTILINE)
_RULE = set("-—*_ =")

SUMMARY_SYSTEM = (
    "You are a careful summarizer of web novel chapters. Follow the output format exactly."
)

# A blocked prompt, a rejected key or a capped pool cannot improve by retrying
# the same request a few seconds later.
_NON_RETRYABLE = (RequestError, ModelError, AuthError, RateLimitedError, LLMError)
# A summary waits out a short cap the same way a chapter does: the minute
# window is about 60s, so the budget covers one window plus the send. A cap that
# is longer than that is reported at once.
SUMMARY_MAX_WAIT = 75.0
# A summary generally takes longer than a chapter, but a stalled connection must
# still fail with a clear message instead of holding the job for the full
# background timeout. The budget also covers one short cap wait.
SUMMARY_TIMEOUT = 180.0
# A full glossary can hold thousands of terms; a request prompt must stay small.
MAX_GLOSSARY_TERMS = 120


@dataclass(frozen=True)
class SummaryProfile:
    name: str
    min_pct: int
    max_pct: int
    min_words: int = 120
    max_words: int = 4000


def profiles() -> List[SummaryProfile]:
    out: List[SummaryProfile] = []
    for item in ctx.config.translator.summary_profiles or []:
        try:
            out.append(
                SummaryProfile(
                    name=str(item["name"]),
                    min_pct=int(item.get("min_pct", 40)),
                    max_pct=int(item.get("max_pct", 45)),
                    min_words=int(item.get("min_words", 120)),
                    max_words=int(item.get("max_words", 4000)),
                )
            )
        except Exception:
            logger.warning("Ignoring invalid summary profile: %r", item)
    return out


def find_profile(name: str) -> Optional[SummaryProfile]:
    for profile in profiles():
        if profile.name == name:
            return profile
    return None


def words_for(word_count: int, profile: SummaryProfile) -> Tuple[int, int]:
    low_pct, high_pct = sorted((profile.min_pct / 100.0, profile.max_pct / 100.0))
    if high_pct - low_pct < 0.01:
        high_pct = min(0.95, low_pct + 0.05)
    low = max(profile.min_words, int(round(word_count * low_pct)))
    high = max(int(round(word_count * high_pct)), low + 40)
    if profile.max_words:
        high = min(high, max(profile.max_words, low))
    return low, high


def filename_for(chapter: Chapter) -> str:
    return f"chapter_{chapter.serial:04d}.txt"


def chapter_cost(chapter: Chapter, source: Dict[str, Any], profile: SummaryProfile) -> int:
    """Reserved tokens for this chapter's share of a summary request."""
    low, high = words_for(estimate_words(source["text"]), profile)
    return summary_tokens(
        source["text"],
        low,
        high,
        SUMMARY_SYSTEM,
        max_output=ctx.config.translator.summary_max_output_tokens,
    ).reserve


def _clean_name(raw: str) -> str:
    return Path(raw.strip().strip("`*_ \"'")).name.strip()


def _tidy(text: str) -> str:
    lines = [line.rstrip() for line in (text or "").strip().splitlines()]
    while lines and (not lines[0].strip() or set(lines[0].strip()) <= _RULE):
        lines.pop(0)
    while lines and (not lines[-1].strip() or set(lines[-1].strip()) <= _RULE):
        lines.pop()
    return "\n".join(lines).strip()


def split_summaries(raw: str, expected: Sequence[str]) -> Dict[str, str]:
    raw = (raw or "").strip()
    if not raw:
        return {}
    marks = list(FILE_MARKER.finditer(raw))
    pieces: List[Tuple[str, str]] = []
    if marks:
        for index, mark in enumerate(marks):
            end = marks[index + 1].start() if index + 1 < len(marks) else len(raw)
            pieces.append((_clean_name(mark.group(1)), raw[mark.end() : end]))
    elif len(expected) == 1:
        pieces.append((expected[0], raw))

    leftovers = [(name, body) for name, body in pieces if body.strip()]
    found: Dict[str, str] = {}
    for want in expected:
        want_stem = Path(want).stem.lower()
        hit = next(
            (
                index
                for index, (name, _) in enumerate(leftovers)
                if name == want or Path(name).stem.lower() == want_stem
            ),
            None,
        )
        if hit is not None:
            name, body = leftovers.pop(hit)
            found[want] = _tidy(body)
    return {name: body for name, body in found.items() if body}


# --------------------------------------------------------------------------- source text
def source_text(chapter: Chapter, language: Optional[str] = None) -> Dict[str, Any]:
    """The text a summary reads, following the `summary_source` setting.

    `translation` is strict: an untranslated Chinese chapter raises
    `NotTranslated`. `auto` falls back to the original text in that case, and
    `source` always reads the original. Narration never calls this function.
    """
    mode = summary_source()
    if mode == "source":
        return read_source(chapter, language, allow_source=True, prefer_source=True)
    if mode == "auto":
        try:
            return read_source(chapter, language)
        except NotTranslated:
            return read_source(chapter, language, allow_source=True)
    return read_source(chapter, language)


def _term_position(text: str, term: str) -> Optional[int]:
    """First position of a term, with ASCII word boundaries like translation."""
    if term.isascii():
        match = re.search(
            rf"(?<![A-Za-z0-9_]){re.escape(term)}(?![A-Za-z0-9_])",
            text,
            re.IGNORECASE,
        )
        return match.start() if match else None
    found = text.find(term)
    return found if found >= 0 else None


def select_glossary(
    texts: Sequence[Tuple[str, bool]],
    glossary: Optional[Dict[str, str]],
    limit: int = MAX_GLOSSARY_TERMS,
) -> Dict[str, str]:
    """Terms used by these chapters, ordered by first appearance and capped.

    `texts` holds `(text, translated)` pairs. A translated chapter is matched on
    the target term (the glossary value); an original chapter is matched on the
    source term (the key). Values are deduplicated; ties at the same position
    prefer the longer term, so a short name cannot hide its longer form.
    """
    if not glossary:
        return {}
    hits: List[Tuple[int, int, int, int, str, str]] = []
    for text_order, (text, translated) in enumerate(texts):
        for pair_order, (key, value) in enumerate(glossary.items()):
            key = str(key)
            value = str(value)
            if not value.strip():
                continue
            term = value if translated else key
            if not term.strip():
                continue
            position = _term_position(text, term)
            if position is None:
                continue
            hits.append((text_order, position, -len(term), pair_order, key, value))

    selected: Dict[str, str] = {}
    seen_values = set()
    for _text_order, _position, _length, _pair_order, key, value in sorted(hits):
        if value in seen_values:
            continue
        selected[key] = value
        seen_values.add(value)
        if len(selected) >= max(1, int(limit)):
            break
    return selected


def load_glossary(novel_id: str, language: Optional[str] = None) -> Dict[str, str]:
    """The target-language glossary for a novel, keyed by source term."""
    try:
        glossaries = ctx.novels.list_glossaries(novel_id)
    except Exception as error:
        logger.warning("Could not load glossary for %s: %s", novel_id, error)
        return {}
    for code in language_codes(language):
        terms = glossaries.get(code)
        if isinstance(terms, dict) and terms:
            return {str(key): str(value) for key, value in terms.items()}
    return {}


def glossary_versions(
    novel_id: str,
    language: Optional[str] = None,
    cache: Optional[Dict[Tuple[str, str], Dict[str, int]]] = None,
) -> Dict[str, int]:
    """The live version of every term a summary may have used."""
    key = (novel_id, str(language or ""))
    if cache is not None and key in cache:
        return cache[key]
    versions: Dict[str, int] = {}
    try:
        entries = ctx.novels.list_glossaries(novel_id, include_details=True)
    except Exception as error:
        logger.warning("Could not load glossary versions for %s: %s", novel_id, error)
        entries = {}
    if isinstance(entries, dict):
        for code in language_codes(language):
            entry = entries.get(code)
            if isinstance(entry, dict) and isinstance(entry.get("terms"), dict):
                raw = entry.get("versions") or {}
                terms = entry.get("terms") or {}
                versions = {str(term): max(1, int(raw.get(term, 1))) for term in terms if str(term)}
                break
    if cache is not None:
        cache[key] = versions
    return versions


# --------------------------------------------------------------------------- storage
def get_summary(
    novel_id: str, chapter_serial: int, language: str, profile: str
) -> Optional[ChapterSummary]:
    with ctx.db.session() as sess:
        return sess.exec(
            sq.select(ChapterSummary)
            .where(ChapterSummary.novel_id == novel_id)
            .where(ChapterSummary.chapter_serial == chapter_serial)
            .where(ChapterSummary.language == language)
            .where(ChapterSummary.profile == profile)
            .limit(1)
        ).first()


def content(summary: ChapterSummary) -> str:
    if not summary.is_available:
        return ""
    return ctx.files.load_text(summary.content_file)


def _used_terms(
    source: Dict[str, Any],
    glossary: Dict[str, str],
    versions: Dict[str, int],
) -> Dict[str, int]:
    """Terms from the prompt that occur in this chapter, with their versions."""
    selected = select_glossary([(source["text"], bool(source["translated"]))], glossary)
    return {term: versions.get(term, 1) for term in selected}


def _store(
    chapter: Chapter,
    profile: SummaryProfile,
    source: Dict[str, Any],
    body: str,
    *,
    target: str,
    job_id: Optional[str],
    model: str,
    glossary_used: Optional[Dict[str, int]] = None,
) -> ChapterSummary:
    language = target
    low, high = words_for(estimate_words(source["text"]), profile)
    with ctx.db.session() as sess:
        # Re-read inside this session: `get_summary` returns a detached row, and
        # updating a detached object then refreshing it raises InvalidRequestError.
        row = sess.exec(
            sq.select(ChapterSummary)
            .where(ChapterSummary.novel_id == chapter.novel_id)
            .where(ChapterSummary.chapter_serial == chapter.serial)
            .where(ChapterSummary.language == language)
            .where(ChapterSummary.profile == profile.name)
            .limit(1)
        ).first()
        if row is None:
            row = ChapterSummary(
                novel_id=chapter.novel_id,
                chapter_serial=chapter.serial,
                language=language,
                profile=profile.name,
            )
            sess.add(row)
        row.chapter_title = source["title"]
        row.word_count = estimate_words(source["text"])
        row.summary_words = estimate_words(body)
        row.min_pct = profile.min_pct
        row.max_pct = profile.max_pct
        row.content_hash = source["hash"]
        row.model = model
        row.job_id = job_id
        extra = dict(row.extra or {})
        extra.update(
            {
                "target_words": [low, high],
                "source_language": str(source["language"]),
                "translated": bool(source["translated"]),
            }
        )
        if glossary_used:
            extra["glossary_used"] = dict(glossary_used)
        else:
            extra.pop("glossary_used", None)
        row.extra = extra
        sess.commit()
        sess.refresh(row)
    ctx.files.save_text(row.content_file, body)
    return row


# --------------------------------------------------------------------------- running
def plan_chapter_groups(
    chapter_ids: Sequence[str],
    profile_name: str,
    language: Optional[str],
    *,
    max_per_group: int = 1,
    budget: Optional[int] = None,
) -> List[List[str]]:
    """Pack chapters into requests by reserved tokens, never splitting a chapter."""
    profile = find_profile(profile_name)
    if profile is None:
        raise RuntimeError(f"Unknown summary profile: {profile_name!r}")
    ids = list(dict.fromkeys(chapter_ids))
    cap = max(1, int(max_per_group or 1))
    if cap == 1 or len(ids) <= 1:
        return [[chapter_id] for chapter_id in ids]

    limit = int(budget or ctx.config.translator.request_token_budget or DEFAULT_REQUEST_TOKENS)
    prices: Dict[str, int] = {}
    for chapter_id in ids:
        try:
            chapter = ctx.chapters.get(chapter_id)
            source = source_text(chapter, language)
            prices[chapter_id] = chapter_cost(chapter, source, profile)
        except Exception:
            # Let the per-chapter request surface the real error later.
            prices[chapter_id] = 1
    return pack_groups(ids, limit, lambda chapter_id: prices[chapter_id], cap)


def summarize_group(
    chapter_ids: Sequence[str],
    profile_name: str,
    language: Optional[str],
    *,
    job_id: Optional[str] = None,
    redo: bool = False,
    signal=None,
    progress=None,
    max_per_group: Optional[int] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Summarize one request group.

    Returns `{stored, skipped, missing, failed, reason}`; `reason` is the last
    error that kept a chapter out, so the job can say why instead of only how
    many failed.
    """
    profile = find_profile(profile_name)
    if profile is None:
        raise RuntimeError(f"Unknown summary profile: {profile_name!r}")
    target = resolve_language(language)

    chapters: List[Chapter] = []
    sources: Dict[int, Dict[str, Any]] = {}
    for chapter_id in chapter_ids:
        chapter = ctx.chapters.get(chapter_id)
        source = source_text(chapter, target)
        if not redo:
            existing = get_summary(chapter.novel_id, chapter.serial, target, profile.name)
            if existing and existing.is_available:
                continue
        chapters.append(chapter)
        sources[chapter.serial] = source

    if not chapters:
        return {
            "stored": 0,
            "skipped": len(chapter_ids),
            "missing": 0,
            "failed": [],
        }

    prices = {
        chapter.serial: chapter_cost(chapter, sources[chapter.serial], profile)
        for chapter in chapters
    }
    budget = int(ctx.config.translator.request_token_budget or DEFAULT_REQUEST_TOKENS)
    groups = pack_groups(
        chapters,
        budget,
        lambda chapter: prices[chapter.serial],
        max_per_group,
    )

    glossary_cache: Dict[str, Dict[str, str]] = {}
    version_cache: Dict[Tuple[str, str], Dict[str, int]] = {}

    def glossary_for(novel_id: str) -> Dict[str, str]:
        if novel_id not in glossary_cache:
            glossary_cache[novel_id] = load_glossary(novel_id, target)
        return glossary_cache[novel_id]

    def versions_for(novel_id: str) -> Dict[str, int]:
        return glossary_versions(novel_id, target, version_cache)

    def request(items: List[Chapter]) -> Tuple[Dict[str, str], Dict[int, Dict[str, int]]]:
        payload = []
        texts: List[Tuple[str, bool]] = []
        for chapter in items:
            source = sources[chapter.serial]
            low, high = words_for(estimate_words(source["text"]), profile)
            payload.append(
                (
                    filename_for(chapter),
                    source["title"],
                    source["text"],
                    low,
                    high,
                    str(source["language"]),
                )
            )
            texts.append((source["text"], bool(source["translated"])))
        glossary = glossary_for(items[0].novel_id) if items else {}
        terms = select_glossary(texts, glossary)
        versions = versions_for(items[0].novel_id) if items else {}
        prompt = summary_prompt(payload, glossary=terms, language=target)
        result = ctx.llm.generate(
            "summary",
            SUMMARY_SYSTEM,
            prompt,
            signal=signal,
            novel_id=items[0].novel_id if items else "",
            chapter_serial=items[0].serial if len(items) == 1 else 0,
            job_id=job_id or "",
            reserve_tokens=group_cost(items, lambda chapter: prices[chapter.serial]),
            model=model,
            max_wait=SUMMARY_MAX_WAIT,
            timeout=SUMMARY_TIMEOUT,
        )
        used = {
            chapter.serial: _used_terms(sources[chapter.serial], terms, versions)
            for chapter in items
        }
        return split_summaries(result.text, [filename_for(c) for c in items]), used

    # Dispatch the groups in parallel, consume them in serial order. Only the
    # requests run in threads; every database write happens below on this one.
    answers: Dict[str, str] = {}
    used_by_serial: Dict[int, Dict[str, int]] = {}
    last_error: Optional[Exception] = None
    if groups:
        workers = max(1, min(len(groups), ctx.llm.workers()))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(request, group) for group in groups]
            for group, future in zip(groups, futures):
                if signal is not None and signal.is_set():
                    raise AbortedException("Stopped while summarizing")
                try:
                    texts, used = future.result()
                    answers.update(texts)
                    used_by_serial.update(used)
                except AbortedException:
                    raise
                except Exception as error:
                    last_error = error
                    logger.warning(
                        "Summary request failed for %s chapter(s): %s", len(group), error
                    )

    stored = 0
    for chapter in chapters:
        body = answers.get(filename_for(chapter))
        if not body:
            continue
        _store(
            chapter,
            profile,
            sources[chapter.serial],
            body,
            target=target,
            job_id=job_id,
            model=model or ctx.config.translator.summary_model,
            glossary_used=used_by_serial.get(chapter.serial),
        )
        stored += 1
        if progress:
            progress(stored, len(chapters))

    missing_total = 0
    failed: List[int] = []
    for chapter in chapters:
        if filename_for(chapter) in answers:
            continue
        if signal is not None and signal.is_set():
            raise AbortedException("Stopped while summarizing")
        try:
            single = retry_call(
                lambda chapter=chapter: request([chapter]),
                signal=signal,
                label=f"summary chapter {chapter.serial}",
                non_retryable=_NON_RETRYABLE,
            )
            texts, used = single
            body = texts.get(filename_for(chapter))
            if not body:
                raise RuntimeError("No summary returned")
            used_by_serial.update(used)
            _store(
                chapter,
                profile,
                sources[chapter.serial],
                body,
                target=target,
                job_id=job_id,
                model=model or ctx.config.translator.summary_model,
                glossary_used=used_by_serial.get(chapter.serial),
            )
            stored += 1
            if progress:
                progress(stored, len(chapters))
        except AbortedException:
            raise
        except Exception as error:
            last_error = error
            missing_total += 1
            failed.append(chapter.serial)
            logger.warning("Summary failed for chapter %s: %s", chapter.serial, error)

    return {
        "stored": stored,
        "skipped": len(chapter_ids) - len(chapters),
        "missing": missing_total,
        "failed": failed,
        "reason": str(last_error) if last_error else "",
    }


def serialize_summary(
    row: ChapterSummary,
    current: Dict[str, int],
) -> Dict[str, Any]:
    return {
        "id": row.id,
        "novel_id": row.novel_id,
        "chapter_serial": row.chapter_serial,
        "chapter_title": row.chapter_title,
        "language": row.language,
        "profile": row.profile,
        "word_count": row.word_count,
        "summary_words": row.summary_words,
        "min_pct": row.min_pct,
        "max_pct": row.max_pct,
        "model": row.model,
        "job_id": row.job_id,
        "content_hash": row.content_hash,
        "content_file": row.content_file,
        "is_available": row.is_available,
        "available": row.is_available,
        "stale": summary_is_stale(row.extra, current),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "extra": dict(row.extra or {}),
    }


def list_summaries(
    novel_id: Optional[str] = None,
    profile: Optional[str] = None,
    language: Optional[str] = None,
    offset: int = 0,
    limit: int = 50,
) -> Dict[str, Any]:
    """One page of stored summaries, optionally filtered by novel/profile/language."""
    conditions: List[Any] = []
    if novel_id:
        conditions.append(ChapterSummary.novel_id == ctx.novels.resolve_id(novel_id))
    if profile:
        conditions.append(ChapterSummary.profile == profile)
    if language:
        conditions.append(sq.col(ChapterSummary.language).in_(language_codes(language)))

    start = max(0, int(offset))
    size = max(1, min(200, int(limit)))
    with ctx.db.session() as sess:
        stmt = sq.select(ChapterSummary)
        cnt = sq.select(sq.func.count()).select_from(ChapterSummary)
        if conditions:
            stmt = stmt.where(*conditions)
            cnt = cnt.where(*conditions)
        total = sess.exec(cnt).one()
        rows = sess.exec(
            stmt.order_by(
                sq.col(ChapterSummary.chapter_serial).asc(),
                sq.col(ChapterSummary.profile).asc(),
            )
            .offset(start)
            .limit(size)
        ).all()
    cache: Dict[Tuple[str, str], Dict[str, int]] = {}
    return {
        "total": total,
        "offset": start,
        "limit": size,
        "items": [
            serialize_summary(row, glossary_versions(row.novel_id, row.language, cache))
            for row in rows
        ],
    }


def _safe_name(value: str, fallback: str = "export") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value or "").strip(".-")
    return cleaned[:60] or fallback


def summary_entries(
    novel_id: str,
    profile: str,
    language: Optional[str] = None,
    serials: Optional[Sequence[int]] = None,
) -> List[Tuple[int, str, str]]:
    """Stored summaries as `(serial, title, markdown body)`, oldest first.

    `serials` narrows the list for the range export. Rows whose content file
    is gone are left out instead of failing the whole export.
    """
    target = resolve_language(language)
    codes = language_codes(target)
    stmt = (
        sq.select(ChapterSummary)
        .where(
            ChapterSummary.novel_id == novel_id,
            ChapterSummary.profile == profile,
            sq.col(ChapterSummary.language).in_(codes),
        )
        .order_by(sq.col(ChapterSummary.chapter_serial).asc())
    )
    if serials is not None:
        wanted = sorted({int(serial) for serial in serials})
        if not wanted:
            return []
        stmt = stmt.where(sq.col(ChapterSummary.chapter_serial).in_(wanted))

    with ctx.db.session() as sess:
        rows = list(sess.exec(stmt).all())

    entries: List[Tuple[int, str, str]] = []
    for row in rows:
        if not row.is_available:
            continue
        body = ctx.files.load_text(row.content_file).strip()
        title = f"Chapter {row.chapter_serial}"
        if row.chapter_title:
            title = f"{title}: {row.chapter_title}"
        entries.append((row.chapter_serial, title, body))
    return entries


def export_summaries(
    novel_id: str,
    profile: str,
    language: Optional[str] = None,
    serials: Optional[Sequence[int]] = None,
) -> Tuple[bytes, str, int]:
    """A zip of Markdown files for one novel/profile/language.

    Returns `(zip bytes, download name, file count)`. Rows whose content file is
    gone are left out instead of failing the whole export.
    """
    novel = ctx.novels.get(novel_id)
    target = resolve_language(language)
    entries = summary_entries(novel.id, profile, target, serials)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for serial, title, body in entries:
            archive.writestr(
                f"chapter_{serial:04d}.md",
                f"# {title}\n\n{body}\n",
            )

    name = (
        f"{_safe_name(str(novel.slug or novel.title), 'novel')}-"
        f"{_safe_name(profile, 'summary')}-{_safe_name(target, 'en')}.zip"
    )
    return buffer.getvalue(), name, len(entries)


class SummarizerService:
    def profiles(self) -> List[SummaryProfile]:
        return profiles()

    def summary_text(self, summary: ChapterSummary) -> str:
        return content(summary)

    def plan_groups(self, chapter_ids, profile, language, **kwargs) -> List[List[str]]:
        return plan_chapter_groups(chapter_ids, profile, language, **kwargs)

    def summarize_group(self, chapter_ids, profile, language, **kwargs):
        return summarize_group(chapter_ids, profile, language, **kwargs)

    def list_page(self, **kwargs) -> Dict[str, Any]:
        return list_summaries(**kwargs)

    def export_archive(self, novel_id, profile, language=None):
        return export_summaries(novel_id, profile, language)

    def export_entries(self, novel_id, profile, language=None, serials=None):
        return summary_entries(novel_id, profile, language, serials)

    def list_for_chapter(self, chapter, language: Optional[str] = None) -> List[Dict[str, Any]]:
        with ctx.db.session() as sess:
            stmt = sq.select(ChapterSummary).where(
                ChapterSummary.novel_id == chapter.novel_id,
                ChapterSummary.chapter_serial == chapter.serial,
            )
            if language:
                stmt = stmt.where(ChapterSummary.language == language)
            rows = list(sess.exec(stmt).all())
        cache: Dict[Tuple[str, str], Dict[str, int]] = {}
        return [
            serialize_summary(row, glossary_versions(row.novel_id, row.language, cache))
            for row in rows
        ]

    def serialize(self, row: ChapterSummary) -> Dict[str, Any]:
        return serialize_summary(row, glossary_versions(row.novel_id, row.language))

    def get(self, summary_id: str) -> ChapterSummary:
        with ctx.db.session() as sess:
            row = sess.get(ChapterSummary, summary_id)
        if row is None:
            raise ServerErrors.no_such_summary
        return row
