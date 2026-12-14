"""Novel translation through the built-in Gemini pool.

The public surface is unchanged (`translate_novel`, `translate_volume`,
`translate_chapter`), so jobs and the reader keep working. A chapter is one
request: no chunking, whole result accepted or retried as a unit, and the
content hash makes a re-run skip work that is already stored. The opt-in
`allow_oversize_split` handles a malformed scrape by paragraph boundaries.
Keys, quotas and failover live in `services/llm`; nothing here knows about a key.
"""

from __future__ import annotations

from hashlib import sha256
import logging
import re
from threading import Event
from typing import Dict, List, Optional, Tuple

import sqlmodel as sq

from ..context import ctx
from ..dao import (
    Chapter,
    ChapterTranslation,
    Novel,
    NovelGlossary,
    NovelTranslation,
    Volume,
    VolumeTranslation,
)
from ..enums import LanguageCode
from ..exceptions import AbortedException
from . import glossary as glossary_service
from .llm.estimate import DEFAULT_REQUEST_TOKENS
from .llm.gemini import AuthError, LLMError, ModelError, RateLimitedError, RequestError
from .llm.retry import retry_call
from .llm.translate import (
    ChapterTooLarge,
    html_to_text,
    translate_chapter_html,
    translate_plain,
)

logger = logging.getLogger(__name__)

_PREV_TAIL_CHARS = 500
_CJK_RE = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")

# A malformed scrape is retried; a blocked or rejected prompt is not.
# Retrying cannot fix a rejected request, a bad key or a model that every
# project refuses; those are reported to the reader on the first answer.
_NON_RETRYABLE = (
    ChapterTooLarge,
    RequestError,
    ModelError,
    AuthError,
    RateLimitedError,
    LLMError,
)


def should_translate(
    translation,
    content_hash: str,
    versions: Optional[Dict[str, int]] = None,
) -> bool:
    """Resume predicate: retranslate a changed source or a stale term use.

    `versions` is the live term version map. Omit it for a hash-only check.
    A legacy translation with no `glossary_used` map is not stale until it is
    translated again.
    """
    if not (
        translation is not None
        and translation.content_hash == content_hash
        and translation.is_available
    ):
        return True
    if versions is None:
        return False
    return glossary_service.translation_is_stale(translation.extra, versions)


def _code(lang) -> str:
    if isinstance(lang, LanguageCode):
        return lang.value
    value = getattr(lang, "value", None)
    return str(value if value is not None else lang)


def _source_code(novel: Novel) -> Optional[str]:
    lang = getattr(novel, "language", None)
    if not lang:
        return None
    try:
        return LanguageCode(lang).value
    except ValueError:
        return None


def _metadata_hash(novel: Novel) -> str:
    """The source metadata a translation was made from."""
    tags = [str(tag).strip() for tag in (novel.tags or []) if str(tag).strip()]
    raw = "\x00".join((novel.title or "", novel.authors or "", novel.synopsis or "", *tags))
    return sha256(raw.encode("utf-8")).hexdigest()


def _clean_short(value: str) -> str:
    """One-line translated metadata: no HTML, quotes or stray whitespace."""
    text = html_to_text(value or "").strip()
    return " ".join(text.strip("\"“”'‘’").split())


class TranslationService:
    # ------------------------------------------------------------------ #
    def close(self) -> None:
        pass

    def detect_language(self, text: str) -> Optional[str]:
        """Local CJK detection: enough to decide whether a crawl needs translation."""
        sample = (text or "")[:4000]
        if not sample:
            return None
        cjk = len(_CJK_RE.findall(sample))
        return "zh" if cjk / max(1, len(sample)) > 0.05 else None

    # ------------------------------------------------------------------ #
    def _glossary(self, novel_id: str, target) -> Tuple[Dict[str, str], Dict[str, int]]:
        with ctx.db.session() as sess:
            row = sess.exec(
                sq.select(NovelGlossary).where(
                    sq.col(NovelGlossary.novel_id) == novel_id,
                    sq.col(NovelGlossary.language) == _code(target),
                )
            ).first()
        if not row:
            return {}, {}
        terms = dict(row.terms or {})
        return terms, glossary_service.live_versions(terms, row.extra)

    def _previous_chapter_tail(self, chapter: Chapter, target) -> Optional[str]:
        if chapter.serial <= 1:
            return None
        with ctx.db.session() as sess:
            prev = sess.exec(
                sq.select(ChapterTranslation).where(
                    sq.col(ChapterTranslation.novel_id) == chapter.novel_id,
                    sq.col(ChapterTranslation.chapter_serial) == chapter.serial - 1,
                    sq.col(ChapterTranslation.language) == _code(target),
                )
            ).first()
        if not prev or not prev.is_available:
            return None
        try:
            text = html_to_text(ctx.files.load_text(prev.content_file))
        except Exception:
            return None
        return text[-_PREV_TAIL_CHARS:] if text else None

    def _text(self, value: str, signal, source: Optional[str], target: str) -> str:
        return translate_plain(
            ctx.llm,
            value,
            censor=ctx.config.translator.censor,
            signal=signal,
            source=source,
            target=target,
        )

    # ------------------------------------------------------------------ #
    def translate_novel(
        self, novel: Novel, target: LanguageCode, signal: Optional[Event] = None
    ) -> None:
        existing = ctx.novels.get_novel_translation(novel, target)
        source_hash = _metadata_hash(novel)
        if existing and (existing.extra or {}).get("source_hash") == source_hash:
            return
        if signal is not None and signal.is_set():
            raise AbortedException()

        source = _source_code(novel)
        target_code = _code(target)
        title = _clean_short(self._text(novel.title, signal, source, target_code)) or novel.title
        authors = (
            _clean_short(self._text(novel.authors or "", signal, source, target_code))
            if novel.authors
            else ""
        )
        synopsis = ""
        if novel.synopsis:
            plain = html_to_text(novel.synopsis)
            if plain:
                translated = self._text(plain, signal, source, target_code)
                # Store plain paragraphs. The UI shows this text directly, so
                # model-added <p> tags would appear as literal markup.
                synopsis = html_to_text(translated or "").strip()

        translated_tags: List[str] = []
        tag_map: Dict[str, str] = {}
        for raw_tag in novel.tags or []:
            tag = str(raw_tag).strip()
            if not tag or tag in tag_map:
                continue
            translated_tag = _clean_short(self._text(tag, signal, source, target_code)) or tag
            tag_map[tag] = translated_tag
            if translated_tag.casefold() not in {item.casefold() for item in translated_tags}:
                translated_tags.append(translated_tag)

        extra = {
            "engine": ctx.config.translator.model,
            "source_hash": source_hash,
            "tags": translated_tags,
            "tag_map": tag_map,
        }
        with ctx.db.session() as sess:
            row = sess.get(NovelTranslation, existing.id) if existing else None
            if row:
                # A crawl changed the title, author or synopsis: refresh in place.
                row.title = title
                row.authors = authors or None
                row.synopsis = synopsis or None
                row.extra = extra
                sess.add(row)
            else:
                sess.add(
                    NovelTranslation(
                        novel_id=novel.id,
                        language=_code(target),
                        title=title,
                        authors=authors or None,
                        synopsis=synopsis or None,
                        extra=extra,
                    )
                )
            sess.commit()

    def translate_volume(
        self, volume: Volume, target: LanguageCode, signal: Optional[Event] = None
    ) -> None:
        if ctx.volumes.get_volume_translation(volume, target):
            return
        if signal is not None and signal.is_set():
            raise AbortedException()
        novel = ctx.novels.get(volume.novel_id)
        source = _source_code(novel) if novel else None
        title = self._text(volume.title, signal, source, _code(target)) or volume.title
        with ctx.db.session() as sess:
            sess.add(
                VolumeTranslation(
                    novel_id=volume.novel_id,
                    volume_serial=volume.serial,
                    language=_code(target),
                    volume_title=title,
                    extra={"engine": ctx.config.translator.model},
                )
            )
            sess.commit()

    def translate_chapter(
        self,
        chapter: Chapter,
        target: LanguageCode,
        signal: Optional[Event] = None,
        *,
        allow_oversize_split: bool = False,
        model: Optional[str] = None,
    ) -> Dict:
        """Translate one chapter atomically. Returns `{parts, skipped}`."""
        content = ctx.files.load_text(chapter.content_file)
        content_hash = sha256(content.encode()).hexdigest()
        translation = ctx.chapters.get_chapter_translation(chapter, target)
        glossary, glossary_versions = self._glossary(chapter.novel_id, target)
        if not should_translate(
            translation,
            content_hash,
            glossary_versions,
        ):
            return {"parts": 0, "skipped": True}
        if signal is not None and signal.is_set():
            raise AbortedException()

        cfg = ctx.config.translator
        engine = (model or "").strip() or cfg.model
        novel = ctx.novels.get(chapter.novel_id)
        source = _source_code(novel) if novel else None
        target_code = _code(target)
        meta = {"novel_id": chapter.novel_id, "chapter_serial": chapter.serial}

        def request() -> Dict:
            return translate_chapter_html(
                ctx.llm,
                content,
                chapter.title,
                censor=ctx.config.translator.censor,
                min_len_ratio=cfg.min_len_ratio,
                glossary=glossary,
                signal=signal,
                meta=meta,
                allow_oversize_split=bool(allow_oversize_split),
                budget=int(cfg.request_token_budget or DEFAULT_REQUEST_TOKENS),
                max_output=cfg.max_output_tokens,
                serial=chapter.serial,
                model=model,
                source=source,
                target=target_code,
            )

        result = retry_call(
            request,
            signal=signal,
            label=f"chapter {chapter.serial}",
            non_retryable=_NON_RETRYABLE,
        )
        title = result.get("title_en") or chapter.title
        translated = result["html"] or ""
        parts = int(result.get("parts") or 0)
        used_terms = result.get("glossary_used") or {}
        used = {term: glossary_versions.get(term, 1) for term in used_terms if term in glossary}

        with ctx.db.session() as sess:
            # A retry or a second worker can create the row between the read
            # above and this write. Re-read inside the transaction and update
            # instead of inserting a duplicate.
            if not translation:
                translation = sess.exec(
                    sq.select(ChapterTranslation)
                    .where(
                        ChapterTranslation.novel_id == chapter.novel_id,
                        ChapterTranslation.chapter_serial == chapter.serial,
                        ChapterTranslation.language == _code(target),
                    )
                    .limit(1)
                ).first()
            if not translation:
                extra = {"engine": engine, "parts": parts}
                if used:
                    extra["glossary_used"] = used
                translation = ChapterTranslation(
                    novel_id=chapter.novel_id,
                    chapter_serial=chapter.serial,
                    language=_code(target),
                    chapter_title=title,
                    content_hash=content_hash,
                    extra=extra,
                )
                sess.add(translation)
            else:
                extra = dict(translation.extra)
                extra["engine"] = engine
                extra["parts"] = parts
                if used:
                    extra["glossary_used"] = used
                else:
                    extra.pop("glossary_used", None)
                sess.exec(
                    sq.update(ChapterTranslation)
                    .where(sq.col(ChapterTranslation.id) == translation.id)
                    .values(chapter_title=title, content_hash=content_hash, extra=extra)
                )
            content_file = translation.content_file
            sess.commit()

        ctx.files.save_text(content_file, translated)
        # The stale scan runs once when the translation job ends, not here:
        # one rescan per chapter would reload every map for every chapter.
        return {"parts": parts, "skipped": False}
