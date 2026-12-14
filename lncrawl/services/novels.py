from collections import Counter
import logging
import shutil
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple, Union, cast

import sqlmodel as sq

from ..context import ctx
from ..dao import (
    Artifact,
    Chapter,
    ChapterGlossaryStale,
    ChapterSummary,
    ChapterTranslation,
    LanguageCode,
    Library,
    LibraryNovel,
    Narration,
    Novel,
    NovelGlossary,
    NovelSort,
    NovelTag,
    NovelTranslation,
    ReadHistory,
    Volume,
    VolumeTranslation,
)
from ..exceptions import ServerErrors
from ..server.models import Paginated
from ..utils.id_tools import normalize as normalize_id
from . import glossary as glossary_service
from .coverage import language_codes
from .llm.translate import html_to_text

logger = logging.getLogger(__name__)

# A whole novel can need more than 10k terms. Translation sends only the
# terms that occur in a chapter, so the cap is a guard against a bad merge or
# a runaway build, not a prompt-size limit.
MAX_GLOSSARY_TERMS = 20_000
MAX_GLOSSARY_SOURCE = 100
MAX_GLOSSARY_TARGET = 200

# A general word that arrived later rarely spoils a chapter. A name, a place or
# an item does, because the reader sees the old rendering beside the new one.
GENERIC_TERM_TYPES = frozenset({"concept", "other"})


def _language_value(language: Optional[Union[LanguageCode, str]]) -> str:
    """A target language as a plain code, from an enum, a string or the config."""
    if isinstance(language, LanguageCode):
        return language.value
    return str(language or ctx.config.translator.target_language or "en")


def _language_entry(maps: Dict[str, Any], language: str, default: Any) -> Any:
    """A language's map, or its base code's map when only that one exists."""
    if language in maps:
        return maps[language]
    return maps.get(language.split("-")[0], default)


def _chapter_text(novel_id: str, serial: int) -> Optional[str]:
    """The stored source text of one chapter, or None when it is not readable."""
    path = Chapter.content_path(novel_id, serial)
    try:
        if not ctx.files.exists(path):
            return None
        return html_to_text(ctx.files.load_text(path))
    except Exception:
        return None


def _translated_text(translation: ChapterTranslation) -> Optional[str]:
    """The stored translation of one chapter, or None when it is not readable."""
    try:
        path = translation.content_file
        if not ctx.files.exists(path):
            return None
        return html_to_text(ctx.files.load_text(path))
    except Exception:
        return None


def _display_novel(novel: Novel, translation: Optional[NovelTranslation]) -> Novel:
    """A response-only copy with a stored translation's metadata."""
    if not translation:
        return novel
    translated_tags = (translation.extra or {}).get("tags")
    tags = (
        [str(tag).strip() for tag in translated_tags if str(tag).strip()]
        if isinstance(translated_tags, list)
        else []
    )
    return novel.model_copy(
        update={
            "title": translation.title or novel.title,
            "authors": translation.authors or novel.authors,
            # Older rows wrapped paragraphs in <p> tags. The page shows this
            # value as text, so always return readable plain text.
            "synopsis": html_to_text(translation.synopsis or "") or novel.synopsis,
            "tags": tags or novel.tags,
        }
    )


def new_terms_in_text(
    text: str,
    versions: Dict[str, int],
    used: Dict[str, int],
    types: Optional[Dict[str, str]] = None,
) -> List[str]:
    """Named terms this chapter holds that its translation never recorded.

    A term added after a chapter was translated has no version on that
    translation, so the version check cannot see it. The text can. General
    words are dropped, because almost every chapter holds many of them.
    """
    known = types or {}
    return [
        term
        for term in versions
        if term not in used and term in text and known.get(term) not in GENERIC_TERM_TYPES
    ]


def missing_renderings(
    terms: List[str],
    renderings: Dict[str, str],
    translated: str,
) -> List[str]:
    """The terms whose saved rendering the translation does not use yet.

    When the translation already says the word, a re-run changes nothing.
    """
    text = translated.casefold()
    kept: List[str] = []
    for term in terms:
        rendering = (renderings.get(term) or "").strip()
        if rendering and rendering.casefold() in text:
            continue
        kept.append(term)
    return kept


class NovelService:
    def list(
        self,
        search: str = "",
        offset: int = 0,
        limit: int = 20,
        domain: str = "",
        language: Optional[str] = None,
        display_language: Optional[str] = None,
        tags: Optional[List[str]] = None,
        manga: Optional[bool] = None,
        mtl: Optional[bool] = None,
        min_chapters: int = 0,
        sort: NovelSort = NovelSort.updated,
    ) -> Paginated[Novel]:
        with ctx.db.session() as sess:
            # The displayed title lives in a joined translation row, so the
            # search and the A-Z sort see the same text the catalogue shows.
            if display_language:
                on_translation = sq.and_(
                    sq.col(NovelTranslation.novel_id) == Novel.id,
                    sq.col(NovelTranslation.language) == display_language,
                )
                stmt = (
                    sq.select(Novel, NovelTranslation)
                    .select_from(Novel)
                    .join(NovelTranslation, on_translation, isouter=True)
                )
                cnt = (
                    sq.select(sq.func.count())
                    .select_from(Novel)
                    .join(NovelTranslation, on_translation, isouter=True)
                )
            else:
                stmt = sq.select(Novel)
                cnt = sq.select(sq.func.count()).select_from(Novel)

            # Apply filters
            conditions: List[Any] = []

            if domain:
                conditions.append(sq.col(Novel.url).ilike(f"%{domain}%"))

            if search:
                text = f"%{search}%"
                matches = [
                    sq.col(Novel.title).ilike(text),
                    sq.col(Novel.authors).ilike(text),
                    sq.col(Novel.synopsis).ilike(text),
                ]
                if display_language:
                    matches.extend(
                        (
                            sq.col(NovelTranslation.title).ilike(text),
                            sq.col(NovelTranslation.authors).ilike(text),
                            sq.col(NovelTranslation.synopsis).ilike(text),
                        )
                    )
                conditions.append(sq.or_(*matches))

            if language:
                conditions.append(sq.col(Novel.language) == language)

            if manga is not None:
                conditions.append(sq.col(Novel.manga).is_(manga))
            if mtl is not None:
                conditions.append(sq.col(Novel.mtl).is_(mtl))

            if min_chapters > 0:
                conditions.append(sq.col(Novel.chapter_count) >= min_chapters)

            if tags:
                # A translated tag is a display alias, not a stored tag. Map
                # it back to the source tag so tag links keep working.
                wanted = sorted(set(tags))
                aliases: Dict[str, str] = {}
                for extra in sess.exec(sq.select(NovelTranslation.extra)).all():
                    tag_map = (extra or {}).get("tag_map") if isinstance(extra, dict) else None
                    if not isinstance(tag_map, dict):
                        continue
                    for source_tag, translated_tag in tag_map.items():
                        if str(translated_tag).strip():
                            aliases[str(translated_tag).casefold()] = str(source_tag)
                if aliases:
                    wanted = sorted({aliases.get(tag.casefold(), tag) for tag in wanted})
                # Match all selected tags via the indexed association table.
                tag_match = (
                    sq.select(NovelTag.novel_id)
                    .where(sq.col(NovelTag.tag_name).in_(wanted))
                    .group_by(NovelTag.novel_id)
                    .having(sq.func.count(sq.col(NovelTag.tag_name)) == len(wanted))
                )
                conditions.append(sq.col(Novel.id).in_(tag_match))

            if conditions:
                cnd = sq.and_(*conditions)
                stmt = stmt.where(cnd)
                cnt = cnt.where(cnd)

            # A-Z follows the title the catalogue shows, not the stored one.
            title = sq.func.lower(
                sq.func.coalesce(NovelTranslation.title, Novel.title)
                if display_language
                else Novel.title
            )
            if sort == NovelSort.popular:
                stmt = stmt.order_by(
                    sq.desc(Novel.popularity),
                    sq.desc(Novel.updated_at),
                )
            elif sort == NovelSort.created:
                stmt = stmt.order_by(sq.desc(Novel.created_at))
            elif sort == NovelSort.chapters:
                stmt = stmt.order_by(sq.desc(Novel.chapter_count))
            elif sort == NovelSort.title_asc:
                stmt = stmt.order_by(sq.asc(title))
            elif sort == NovelSort.title_desc:
                stmt = stmt.order_by(sq.desc(title))
            else:
                stmt = stmt.order_by(sq.desc(Novel.updated_at))

            # Apply pagination
            stmt = stmt.offset(offset).limit(limit)

            total = sess.exec(cnt).one()
            rows = sess.exec(stmt).all()
            # A translated title replaces the original in the response only;
            # the stored row is not changed.
            items = (
                [
                    _display_novel(
                        cast(Novel, novel),
                        cast(Optional[NovelTranslation], translation),
                    )
                    for novel, translation in rows
                ]
                if display_language
                else cast(List[Novel], list(rows))
            )

            return cast(
                Paginated[Novel],
                Paginated(
                    total=total,
                    offset=offset,
                    limit=limit,
                    items=items,
                ),
            )

    def list_tags(self) -> Dict[str, int]:
        with ctx.db.session() as sess:
            rows = sess.exec(
                sq.select(NovelTag.tag_name, sq.func.count())
                .group_by(NovelTag.tag_name)
                .order_by(
                    sq.desc(sq.func.count()),
                    sq.asc(NovelTag.tag_name),
                )
            ).all()
        return {name: count for name, count in rows}

    def list_domains(self) -> Dict[str, int]:
        with ctx.db.session() as sess:
            domains = sess.exec(
                sq.select(
                    Novel.domain,
                    sq.func.count(sq.col(Novel.id)).label("total_novels"),
                ).group_by(Novel.domain)
            ).all()
        return {domain: total_novels for domain, total_novels in domains}

    def get(self, novel_id: str, language: Optional[LanguageCode] = None) -> Novel:
        """Resolve a novel by id or by slug."""
        with ctx.db.session() as sess:
            novel = self._lookup(sess, novel_id)
            if not novel:
                raise ServerErrors.no_such_novel
        if language:
            translation = self.get_novel_translation(novel, language)
            if not translation:
                raise ServerErrors.no_such_novel.with_extra(language)
            novel = _display_novel(novel, translation)
        return novel

    def _lookup(self, sess: sq.Session, novel_id: str) -> Optional[Novel]:
        """The novel behind an id or a slug: the key first, the alias second.

        Ids read case-insensitively, so a lower-case one typed by hand still
        resolves. A slug may itself look like an id (`abc123`); the key wins,
        because the id is the identity and the slug is only a readable alias.
        """
        for candidate in (novel_id, normalize_id(novel_id)):
            if candidate:
                novel = sess.get(Novel, candidate)
                if novel:
                    return novel
        return sess.exec(sq.select(Novel).where(sq.col(Novel.slug) == novel_id)).first()

    def resolve_id(self, novel_id: str) -> str:
        """The primary key behind a novel id or slug.

        Sub-resource tables are keyed by the id, so a route that accepts both
        has to normalize before it queries. Unknown ids are returned unchanged,
        leaving the not-found answer to the query that follows.
        """
        with ctx.db.session() as sess:
            novel = self._lookup(sess, novel_id)
        return novel.id if novel else novel_id

    def list_translation_languages(self, novel_id: str) -> List[LanguageCode]:
        with ctx.db.session() as sess:
            translations = sess.exec(
                sq.select(NovelTranslation.language).where(
                    NovelTranslation.novel_id == novel_id,
                )
            ).all()
            return [LanguageCode(lang) for lang in translations]

    def get_novel_translation(self, novel: Novel, language: LanguageCode):
        with ctx.db.session() as sess:
            return sess.exec(
                sq.select(NovelTranslation)
                .where(
                    NovelTranslation.novel_id == novel.id,
                    NovelTranslation.language == language,
                )
                .limit(1)
            ).first()

    @staticmethod
    def _glossary_entry(row: NovelGlossary) -> Dict[str, Any]:
        terms = dict(row.terms or {})
        extra = row.extra or {}
        rejected = [str(term) for term in (extra.get("rejected") or []) if term]
        return {
            "terms": terms,
            "details": dict(extra.get("details") or {}),
            "rejected": rejected,
            "rejections": glossary_service.rejection_reasons(extra, rejected),
            "versions": glossary_service.live_versions(terms, extra),
            "locked": glossary_service.live_locks(terms, extra),
            "review": dict(extra.get("review") or {}),
            "revision": int(row.updated_at or 0),
        }

    def list_glossaries(
        self,
        novel_id: str,
        language: Optional[LanguageCode] = None,
        include_details: bool = False,
    ) -> Dict[str, Any]:
        """Map of glossary terms for a novel, keyed by language.

        With `include_details`, each language maps to the full entry instead of the
        flat prompt-facing map. The flat shape stays the default so existing clients
        (and the flat PUT contract) are untouched.
        """
        with ctx.db.session() as sess:
            stmt = sq.select(NovelGlossary).where(sq.col(NovelGlossary.novel_id) == novel_id)
            if language:
                stmt = stmt.where(sq.col(NovelGlossary.language) == language.value)
            rows = sess.exec(stmt).all()
            if include_details:
                return {row.language: self._glossary_entry(row) for row in rows}
            return {row.language: dict(row.terms) for row in rows}

    def preview_glossary(
        self,
        novel_id: str,
        language: Optional[LanguageCode] = None,
        *,
        chapter_limit: int = 0,
        extractor: str = "jieba",
        ngram_min_freq: int = 2,
        max_candidates: Optional[int] = None,
        min_frequency: int = 1,
    ) -> Dict[str, Any]:
        """Mine candidate terms without calling the model or writing anything.

        The build handler and this preview share the same miner, marks, and
        rejected-term store. A preview therefore shows the work a paid build
        would do, but it never creates a job or changes a glossary.
        """
        novel = self.get(novel_id)
        source = (novel.language or "").strip().lower()
        if source and not source.startswith(("zh", "en")):
            raise ServerErrors.invalid_request.with_extra(
                "Glossary mining supports Chinese and English source novels "
                f"(novel language: {source})"
            )

        target = language or LanguageCode(ctx.config.translator.target_language or "en")
        chapter_limit = max(0, min(20_000, int(chapter_limit or 0)))
        extractor = str(extractor or "jieba")
        ngram_min_freq = max(1, min(20, int(ngram_min_freq or 2)))
        min_frequency = max(1, min(100, int(min_frequency or 1)))
        if max_candidates is None:
            max_candidates = 1000 if extractor != "jieba" else 300
        max_candidates = max(1, min(5000, int(max_candidates)))

        chapters = self._load_glossary_chapters(novel.id, chapter_limit)
        corpus = "\n\n".join(text for _, text in chapters)
        stored = self.list_glossaries(
            novel.id,
            target,
            include_details=True,
        ).get(target.value, {})
        rejected = [str(term) for term in stored.get("rejected") or [] if term]
        saved = [str(term) for term in (stored.get("terms") or {}) if term]

        try:
            candidates = glossary_service.mine(
                chapters,
                min_freq=min_frequency,
                extractor=extractor,
                ngram_min_freq=ngram_min_freq,
                source=source or "zh",
                exclude=[*rejected, *saved],
            )
            if corpus:
                glossary_service.mark(candidates, corpus, pinyin=False)
        except RuntimeError as error:
            raise ServerErrors.invalid_request.with_extra(str(error)) from error

        ready = [row for row in candidates if row.status == "candidate"]
        selected = ready[:max_candidates]
        gates: Counter[str] = Counter()
        for row in candidates:
            gates.update(row.gates)

        notes: List[str] = []
        if not chapters:
            notes.append("No stored chapter content is available to mine.")
        elif not selected:
            notes.append("No candidates survived the miner with these settings.")
        if len(selected) < len(ready):
            notes.append(
                f"The candidate cap keeps {len(selected)} of {len(ready)} ready candidates."
            )

        terms = [
            {
                "zh": row.zh,
                "freq": row.freq,
                "first_serial": row.first_serial,
                "last_serial": row.last_serial,
                "contexts": row.contexts[:2],
            }
            for row in selected[:20]
        ]
        return {
            "extractor": extractor,
            "chapter_count": len(chapters),
            "mined": len(candidates),
            "selected": len(selected),
            "rejected": sum(1 for row in candidates if row.status == "rejected"),
            "max_candidates": max_candidates,
            "batches": (len(selected) + 29) // 30,
            "gates": dict(gates),
            "terms": terms,
            "notes": notes,
        }

    def _load_glossary_chapters(
        self,
        novel_id: str,
        limit: int = 0,
    ) -> List[Any]:
        with ctx.db.session() as sess:
            rows = sess.exec(
                sq.select(Chapter)
                .where(sq.col(Chapter.novel_id) == novel_id)
                .order_by(sq.col(Chapter.serial))
            ).all()

        chapters: List[Any] = []
        for row in rows:
            try:
                if not row.is_available:
                    continue
                text = ctx.files.load_text(row.content_file)
            except Exception:
                continue
            plain = html_to_text(text)
            if not plain.strip():
                continue
            chapters.append((row.serial, plain))
            if limit and len(chapters) >= limit:
                break
        return chapters

    def update_glossary(
        self,
        novel_id: str,
        language: LanguageCode,
        terms: Dict[str, str],
        details: Optional[Dict[str, Any]] = None,
        expected_revision: Optional[int] = None,
        rejected_terms: Optional[List[str]] = None,
        rejected_reasons: Optional[Dict[str, str]] = None,
    ) -> Dict[str, str]:
        """Replace the glossary terms of a novel for one target language.

        `details` is the validator's rich per-term record. It is merged into the
        glossary row's `extra` so a manual save of `terms` does not erase it.
        `expected_revision` makes a save conditional: the row's `updated_at`
        must match, so a stale editor cannot overwrite a newer map. Rejected
        candidate terms are kept in `extra` so later builds can skip them.
        """
        if len(terms) > MAX_GLOSSARY_TERMS:
            raise ServerErrors.glossary_too_large
        if any(
            len(str(zh or "")) > MAX_GLOSSARY_SOURCE or len(str(en or "")) > MAX_GLOSSARY_TARGET
            for zh, en in terms.items()
        ):
            raise ServerErrors.glossary_too_large

        cleaned, rejected = glossary_service.gate(terms)
        if rejected:
            logger.warning(
                f"Glossary for {novel_id} ({language.value}) dropped "
                f"{len(rejected)} entr{'y' if len(rejected) == 1 else 'ies'}: "
                + "; ".join(rejected)
            )
        with ctx.db.session() as sess:
            if not sess.get(Novel, novel_id):
                raise ServerErrors.no_such_novel
            row = sess.exec(
                sq.select(NovelGlossary)
                .where(
                    sq.col(NovelGlossary.novel_id) == novel_id,
                    sq.col(NovelGlossary.language) == language.value,
                )
                .limit(1)
            ).first()
            if expected_revision is not None:
                current = int(row.updated_at or 0) if row else 0
                if current != int(expected_revision):
                    raise ServerErrors.glossary_conflict

            extra: Dict[str, Any] = {**(row.extra or {})} if row else {}
            rejected_set = {str(term) for term in (rejected_terms or []) if term}
            rejected_set.update(str(term) for term in extra.get("rejected") or [] if term)
            rejected_set.difference_update(cleaned)
            if rejected_set:
                extra["rejected"] = sorted(rejected_set)
            else:
                extra.pop("rejected", None)

            reasons = glossary_service.rejection_reasons(extra, rejected_set, rejected_reasons)
            if reasons:
                extra["rejections"] = reasons
            else:
                extra.pop("rejections", None)

            old_terms = dict(row.terms or {}) if row else {}
            versions = glossary_service.next_versions(
                old_terms,
                cleaned,
                extra.get("versions"),
            )
            if versions:
                extra["versions"] = versions
            else:
                extra.pop("versions", None)

            locks = glossary_service.live_locks(cleaned, extra)
            if locks:
                extra["locked"] = locks
            else:
                extra.pop("locked", None)

            if row:
                row.terms = cleaned
                merged_details = glossary_service.merge_details(
                    cleaned,
                    extra.get("details") or {},
                    details,
                )
                if merged_details:
                    extra["details"] = merged_details
                else:
                    extra.pop("details", None)
                row.extra = extra
                sess.add(row)
            elif cleaned or rejected_terms:
                merged_details = glossary_service.merge_details(cleaned, details)
                if merged_details:
                    extra["details"] = merged_details
                sess.add(
                    NovelGlossary(
                        novel_id=novel_id,
                        language=language.value,
                        terms=cleaned,
                        extra=extra,
                    )
                )
            sess.commit()
        # The page reads the stored scan, so keep it in step with the terms.
        self.refresh_glossary_stale(novel_id, language)
        return cleaned

    def export_glossary(
        self,
        novel_id: str,
        language: Optional[LanguageCode] = None,
    ) -> Tuple[str, str]:
        """One language's glossary as a CSV download and its file name."""
        target = language or LanguageCode(ctx.config.translator.target_language or "en")
        with ctx.db.session() as sess:
            row = sess.exec(
                sq.select(NovelGlossary)
                .where(
                    sq.col(NovelGlossary.novel_id) == novel_id,
                    sq.col(NovelGlossary.language) == target.value,
                )
                .limit(1)
            ).first()
        entry = (
            self._glossary_entry(row)
            if row
            else {
                "terms": {},
                "details": {},
                "rejected": [],
                "rejections": {},
                "versions": {},
                "locked": [],
                "revision": 0,
            }
        )
        content = glossary_service.export_glossary_csv(
            entry["terms"],
            entry["details"],
            entry["locked"],
            entry["rejected"],
            entry["rejections"],
            entry.get("review") or {},
        )
        return content, f"glossary-{novel_id}-{target.value}.csv"

    def import_glossary(
        self,
        novel_id: str,
        language: LanguageCode,
        text: Any,
        expected_revision: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Merge a glossary CSV into one language and report what changed.

        A locked term is never touched: its row is skipped and reported. The
        CSV `locked` column is informational, so an import never sets or clears
        a lock; locks stay a decision made in the app. The revision is checked
        before any row is read into the store. An unchanged row keeps its
        version, so an export/import round trip moves nothing.
        """
        try:
            table = glossary_service.parse_glossary_csv(text)
        except ValueError as error:
            raise ServerErrors.invalid_request.with_extra(str(error)) from error

        with ctx.db.session() as sess:
            if not sess.get(Novel, novel_id):
                raise ServerErrors.no_such_novel
            row = sess.exec(
                sq.select(NovelGlossary)
                .where(
                    sq.col(NovelGlossary.novel_id) == novel_id,
                    sq.col(NovelGlossary.language) == language.value,
                )
                .limit(1)
            ).first()
            if expected_revision is not None:
                current = int(row.updated_at or 0) if row else 0
                if current != int(expected_revision):
                    raise ServerErrors.glossary_conflict

            old_terms = dict(row.terms or {}) if row else {}
            extra: Dict[str, Any] = {**(row.extra or {})} if row else {}
            old_details = {
                str(key): value
                for key, value in (extra.get("details") or {}).items()
                if isinstance(value, dict)
            }
            new_terms = dict(old_terms)
            new_details = {key: dict(value) for key, value in old_details.items()}
            locks = set(glossary_service.live_locks(old_terms, extra))
            rejected = {str(term) for term in extra.get("rejected") or [] if term}
            rejected_reasons: Dict[str, str] = {}

            added = updated = unchanged = skipped_locked = rejected_rows = 0
            warnings = list(table.warnings)
            aliases: List[str] = []
            review_updates: Dict[str, Dict[str, str]] = {}
            has_review_columns = (
                "freebuff_verdict" in table.columns or "freebuff_reason" in table.columns
            )

            for values in table.rows:
                zh = values.get("zh", "")
                if zh in locks:
                    skipped_locked += 1
                    warnings.append(f"{zh}: skipped because the term is locked")
                    continue

                en = values.get("en", "")
                verdict = values.get("freebuff_verdict", "").strip().lower()
                reason = values.get("freebuff_reason", "").strip()
                if verdict and verdict not in glossary_service.REVIEW_CALLS:
                    warnings.append(
                        f"{zh}: verdict {verdict!r} is not known, the review row is skipped"
                    )
                    verdict = ""
                if has_review_columns:
                    # A blank verdict clears the review of that term, like the app save.
                    review_updates[zh] = {"call": verdict, "reason": reason}
                status = values.get("status", "").lower()
                if (
                    status
                    and status != "approved"
                    and status not in (glossary_service.CSV_REJECTED_STATUSES)
                ):
                    warnings.append(f"{zh}: status {status!r} is not known, stored as approved")
                    status = "approved"
                if status in glossary_service.CSV_REJECTED_STATUSES or (not status and not en):
                    if zh in new_terms:
                        warnings.append(f"{zh}: a dropped row does not remove a live term")
                    else:
                        rejected.add(zh)
                        rejected_rows += 1
                        note = values.get("notes", "").strip()
                        if note:
                            rejected_reasons[zh] = note
                    if status == "merged":
                        warnings.append(
                            f"{zh}: stored as rejected; use the merge action to join two live terms"
                        )
                    continue
                if not en:
                    warnings.append(f"{zh}: skipped because en is empty")
                    continue

                existing = new_details.get(zh) or {}
                # Keep report-only keys (freq, first_serial, last_serial) that a
                # CSV does not carry; normalized_detail fills the editable shape.
                detail = {**existing, **glossary_service.normalized_detail(existing)}
                detail["confidence"] = str(existing.get("confidence") or "")
                detail["en"] = en
                for key in ("type", "subtype", "render", "gender", "notes", "merged_into"):
                    if key in table.columns:
                        detail[key] = values.get(key, "")
                if "pinyin_override" in table.columns:
                    detail["pinyin_override"] = values.get("pinyin_override", "")
                elif "pinyin" in table.columns:
                    detail["pinyin_override"] = values.get("pinyin", "")
                if not detail.get("pinyin") and detail.get("pinyin_override"):
                    detail["pinyin"] = detail["pinyin_override"]
                if "aliases" in table.columns:
                    seen_aliases: List[str] = []
                    for alias in values.get("aliases", "").split(
                        glossary_service.CSV_ALIAS_SEPARATOR
                    ):
                        alias = alias.strip()
                        if alias and alias != zh and alias not in seen_aliases:
                            seen_aliases.append(alias)
                    detail["aliases"] = seen_aliases
                detail["status"] = "approved"

                if detail.get("type") and detail["type"] not in glossary_service.TYPES:
                    warnings.append(f"{zh}: type {detail['type']!r} is not known, stored as other")
                    detail["type"] = "other"
                if detail.get("render") and detail["render"] not in glossary_service.RENDERS:
                    warnings.append(
                        f"{zh}: render {detail['render']!r} is not known, stored as translate"
                    )
                    detail["render"] = "translate"
                if detail.get("gender") and detail["gender"] not in glossary_service.GENDERS:
                    warnings.append(f"{zh}: gender {detail['gender']!r} is not known, cleared")
                    detail["gender"] = ""

                if zh not in old_terms:
                    added += 1
                elif glossary_service.csv_row(
                    zh, old_terms[zh], old_details.get(zh)
                ) != glossary_service.csv_row(zh, en, detail):
                    updated += 1
                else:
                    # Nothing visible changed, so keep the stored record as it is.
                    unchanged += 1
                    rejected.discard(zh)
                    continue

                new_details[zh] = detail
                new_terms[zh] = en
                rejected.discard(zh)
                aliases.extend(detail["aliases"])

            if len(new_terms) > MAX_GLOSSARY_TERMS or any(
                len(str(zh)) > MAX_GLOSSARY_SOURCE or len(str(en)) > MAX_GLOSSARY_TARGET
                for zh, en in new_terms.items()
            ):
                raise ServerErrors.glossary_too_large

            for alias in self._missing_aliases(novel_id, aliases):
                warnings.append(f"{alias}: alias is not in the stored chapter text")

            versions = glossary_service.next_versions(
                old_terms,
                new_terms,
                extra.get("versions"),
            )
            if versions:
                extra["versions"] = versions
            else:
                extra.pop("versions", None)

            merged_details = glossary_service.merge_details(new_terms, new_details)
            if merged_details:
                extra["details"] = merged_details
            else:
                extra.pop("details", None)

            if rejected:
                extra["rejected"] = sorted(rejected)
            else:
                extra.pop("rejected", None)

            old_review = extra.get("review")
            if not isinstance(old_review, dict):
                old_review = {}
            # A CSV without review columns leaves `review_updates` empty, so the
            # stored review stays as it is.
            new_review = glossary_service.merge_review(old_review, review_updates, set(new_terms))
            review_updated = sum(
                1
                for zh in set(old_review) | set(new_review)
                if glossary_service.normalized_review(old_review.get(zh))
                != glossary_service.normalized_review(new_review.get(zh))
            )
            if new_review:
                extra["review"] = new_review
            else:
                extra.pop("review", None)

            reasons = glossary_service.rejection_reasons(extra, rejected, rejected_reasons)
            if reasons:
                extra["rejections"] = reasons
            else:
                extra.pop("rejections", None)

            live_locks = glossary_service.live_locks(new_terms, extra)
            if live_locks:
                extra["locked"] = live_locks
            else:
                extra.pop("locked", None)

            if row:
                if new_terms != old_terms or extra != (row.extra or {}):
                    row.terms = new_terms
                    row.extra = extra
                    sess.add(row)
                    sess.commit()
            elif new_terms or rejected or new_review:
                row = NovelGlossary(
                    novel_id=novel_id,
                    language=language.value,
                    terms=new_terms,
                    extra=extra,
                )
                sess.add(row)
                sess.commit()
            revision = int(row.updated_at or 0) if row else 0

        return {
            "added": added,
            "updated": updated,
            "unchanged": unchanged,
            "skipped_locked": skipped_locked,
            "rejected": rejected_rows,
            "review_updated": review_updated,
            "revision": revision,
            "warnings": warnings,
        }

    def _missing_aliases(self, novel_id: str, aliases: Iterable[str]) -> List[str]:
        """Aliases that do not occur in the stored chapter text.

        Loading stops as soon as every alias is found, so a clean import reads
        no more text than a build already does.
        """
        missing = {str(alias) for alias in aliases if alias}
        if not missing:
            return []
        with ctx.db.session() as sess:
            rows = sess.exec(
                sq.select(Chapter)
                .where(sq.col(Chapter.novel_id) == novel_id)
                .order_by(sq.col(Chapter.serial))
            ).all()
        for row in rows:
            try:
                if not row.is_available:
                    continue
                text = html_to_text(ctx.files.load_text(row.content_file))
            except Exception:
                continue
            missing = {alias for alias in missing if alias not in text}
            if not missing:
                break
        return sorted(missing)

    def set_glossary_lock(
        self,
        novel_id: str,
        language: LanguageCode,
        source: str,
        locked: bool,
        expected_revision: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Lock or unlock one live term and return the updated glossary entry."""
        source = " ".join(str(source or "").split())
        if not source:
            raise ServerErrors.invalid_request.with_extra("A source term is required")

        with ctx.db.session() as sess:
            row = sess.exec(
                sq.select(NovelGlossary)
                .where(
                    sq.col(NovelGlossary.novel_id) == novel_id,
                    sq.col(NovelGlossary.language) == language.value,
                )
                .limit(1)
            ).first()
            if not row:
                if expected_revision not in (None, 0):
                    raise ServerErrors.glossary_conflict
                raise ServerErrors.no_such_term.with_extra(source)
            if expected_revision is not None and int(row.updated_at or 0) != int(expected_revision):
                raise ServerErrors.glossary_conflict

            terms = dict(row.terms or {})
            if source not in terms:
                raise ServerErrors.no_such_term.with_extra(source)

            locks = set(glossary_service.live_locks(terms, row.extra))
            if locked:
                locks.add(source)
            else:
                locks.discard(source)

            extra = {**(row.extra or {})}
            if locks:
                extra["locked"] = sorted(locks)
            else:
                extra.pop("locked", None)
            if extra != (row.extra or {}):
                row.extra = extra
                sess.add(row)
                sess.commit()
                sess.refresh(row)
            return self._glossary_entry(row)

    def set_glossary_review(
        self,
        novel_id: str,
        language: LanguageCode,
        review: Dict[str, Dict[str, str]],
        expected_revision: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Save the review call and reason of live terms and return the entry.

        A term with a blank call loses its review record, so the table can clear
        one. The write goes into `extra.review`, next to the terms, so a later
        build keeps it.
        """
        with ctx.db.session() as sess:
            row = sess.exec(
                sq.select(NovelGlossary)
                .where(
                    sq.col(NovelGlossary.novel_id) == novel_id,
                    sq.col(NovelGlossary.language) == language.value,
                )
                .limit(1)
            ).first()
            if not row:
                if expected_revision not in (None, 0):
                    raise ServerErrors.glossary_conflict
                raise ServerErrors.invalid_request.with_extra(
                    "This glossary has no saved terms yet"
                )
            if expected_revision is not None and int(row.updated_at or 0) != int(expected_revision):
                raise ServerErrors.glossary_conflict

            terms = dict(row.terms or {})
            unknown = sorted(str(zh) for zh in review if str(zh) not in terms)
            if unknown:
                raise ServerErrors.no_such_term.with_extra(
                    ", ".join(unknown[:5]) + (" …" if len(unknown) > 5 else "")
                )

            extra = {**(row.extra or {})}
            stored_review = extra.get("review")
            if not isinstance(stored_review, dict):
                stored_review = {}
            merged = glossary_service.merge_review(stored_review, review, terms)
            if merged:
                extra["review"] = merged
            else:
                extra.pop("review", None)
            if extra != (row.extra or {}):
                row.extra = extra
                sess.add(row)
                sess.commit()
                sess.refresh(row)
            return self._glossary_entry(row)

    def allow_rejected(
        self,
        novel_id: str,
        language: LanguageCode,
        term: str,
        expected_revision: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Allow one rejected term back into later builds and return the entry."""
        term = " ".join(str(term or "").split())
        if not term:
            raise ServerErrors.invalid_request.with_extra("A term is required")

        with ctx.db.session() as sess:
            row = sess.exec(
                sq.select(NovelGlossary)
                .where(
                    sq.col(NovelGlossary.novel_id) == novel_id,
                    sq.col(NovelGlossary.language) == language.value,
                )
                .limit(1)
            ).first()
            if not row:
                if expected_revision not in (None, 0):
                    raise ServerErrors.glossary_conflict
                raise ServerErrors.no_such_term.with_extra(term)
            if expected_revision is not None and int(row.updated_at or 0) != int(expected_revision):
                raise ServerErrors.glossary_conflict

            extra = {**(row.extra or {})}
            rejected = [str(item) for item in (extra.get("rejected") or [])]
            if term not in rejected:
                raise ServerErrors.no_such_term.with_extra(term)

            remaining = [item for item in rejected if item != term]
            if remaining:
                extra["rejected"] = remaining
            else:
                extra.pop("rejected", None)
            reasons = glossary_service.rejection_reasons(extra, remaining)
            if reasons:
                extra["rejections"] = reasons
            else:
                extra.pop("rejections", None)
            row.extra = extra
            sess.add(row)
            sess.commit()
            sess.refresh(row)
            return self._glossary_entry(row)

    def merge_glossary_terms(
        self,
        novel_id: str,
        language: LanguageCode,
        source: str,
        target: str,
        expected_revision: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Join one live term into another and record the dropped term.

        This is a manual action, so a lock does not block it. The survivor keeps
        its rendering and version. The dropped term becomes an alias of the
        survivor, the survivor takes any detail it lacks, and no other term keeps
        the dropped term as an alias. The dropped term is stored in `rejected`
        and in `extra.merges` so it is not proposed again.

        A saved translation moves its used term to the survivor only when both
        terms had the same current rendering and the translation used that
        rendering. Otherwise the dropped term stays in the used map, so stale
        detection still asks for a retranslation.
        """
        source = " ".join(str(source or "").split())
        target = " ".join(str(target or "").split())
        if not source or not target:
            raise ServerErrors.invalid_request.with_extra(
                "A term to drop and a surviving term are required"
            )
        if source == target:
            raise ServerErrors.invalid_request.with_extra("A term cannot merge into itself")

        usage_moved = 0
        with ctx.db.session() as sess:
            if not sess.get(Novel, novel_id):
                raise ServerErrors.no_such_novel
            row = sess.exec(
                sq.select(NovelGlossary)
                .where(
                    sq.col(NovelGlossary.novel_id) == novel_id,
                    sq.col(NovelGlossary.language) == language.value,
                )
                .limit(1)
            ).first()
            if not row:
                if expected_revision not in (None, 0):
                    raise ServerErrors.glossary_conflict
                raise ServerErrors.no_such_term.with_extra(source)
            if expected_revision is not None and int(row.updated_at or 0) != int(expected_revision):
                raise ServerErrors.glossary_conflict

            old_terms = dict(row.terms or {})
            for term in (source, target):
                if term not in old_terms:
                    raise ServerErrors.no_such_term.with_extra(term)

            extra = {**(row.extra or {})}
            details = {
                str(key): dict(value)
                for key, value in (extra.get("details") or {}).items()
                if isinstance(value, dict)
            }
            survivor = details.get(target) or {}
            dropped = details.get(source) or {}
            aliases = [str(alias) for alias in survivor.get("aliases") or [] if alias]
            for alias in [source, *(dropped.get("aliases") or [])]:
                alias = str(alias or "").strip()
                if alias and alias != target and alias not in aliases:
                    aliases.append(alias)
            survivor["aliases"] = aliases
            for key in (
                "type",
                "subtype",
                "render",
                "gender",
                "notes",
                "confidence",
                "pinyin",
                "pinyin_override",
            ):
                if not survivor.get(key) and dropped.get(key):
                    survivor[key] = dropped[key]
            survivor["en"] = old_terms[target]
            survivor["status"] = "approved"
            survivor.pop("merged_into", None)

            new_terms = dict(old_terms)
            new_terms.pop(source)
            new_details = dict(details)
            new_details.pop(source, None)
            # The dropped term belongs to the survivor only, so no other term
            # may still list it as an alias.
            for term, record in new_details.items():
                if term == target:
                    continue
                aliases = record.get("aliases")
                if isinstance(aliases, (list, tuple)) and source in aliases:
                    record["aliases"] = [alias for alias in aliases if alias != source]
            new_details[target] = survivor
            new_details = glossary_service.merge_details(new_terms, new_details)

            versions = glossary_service.next_versions(
                old_terms,
                new_terms,
                extra.get("versions"),
            )
            locks = set(glossary_service.live_locks(old_terms, extra))
            locks.discard(source)
            rejected = {str(term) for term in extra.get("rejected") or [] if term}
            rejected.discard(target)
            rejected.add(source)
            extra["rejections"] = glossary_service.rejection_reasons(
                extra, rejected, {source: f"merged into {target}"}
            )
            merges = {str(key): str(value) for key, value in (extra.get("merges") or {}).items()}
            merges[source] = target

            extra["versions"] = versions
            extra["details"] = new_details
            extra["rejected"] = sorted(rejected)
            extra["merges"] = merges
            if locks:
                extra["locked"] = sorted(locks)
            else:
                extra.pop("locked", None)
            row.terms = new_terms
            row.extra = extra
            sess.add(row)

            same_rendering = old_terms[source].strip() == old_terms[target].strip()
            source_version = versions.get(source, 1)
            target_version = versions[target]
            codes = language_codes(language.value)
            translations = sess.exec(
                sq.select(ChapterTranslation).where(
                    sq.col(ChapterTranslation.novel_id) == novel_id,
                    sq.col(ChapterTranslation.language).in_(codes),
                )
            ).all()
            for translation in translations:
                translated_extra = translation.extra or {}
                used = translated_extra.get("glossary_used")
                if not isinstance(used, dict) or source not in used:
                    continue
                if not same_rendering or used[source] != source_version:
                    continue
                moved = {str(term): value for term, value in used.items()}
                moved.pop(source)
                moved.setdefault(target, target_version)
                translation.extra = {**translated_extra, "glossary_used": moved}
                sess.add(translation)
                usage_moved += 1

            sess.commit()
            entry = self._glossary_entry(row)

        return {**entry, "usage_moved": usage_moved}

    def glossary_impact(
        self,
        novel_id: str,
        language: Optional[LanguageCode] = None,
    ) -> Dict[str, Any]:
        """Translated chapters that need a new translation, from stored rows.

        The scan runs when a translation job or a glossary save ends. This
        read touches the database only, and skips the clean chapters.
        """
        target = language or LanguageCode(ctx.config.translator.target_language or "en")
        codes = language_codes(target.value)
        with ctx.db.session() as sess:
            rows = sess.exec(
                sq.select(ChapterGlossaryStale)
                .where(
                    sq.col(ChapterGlossaryStale.novel_id) == novel_id,
                    sq.col(ChapterGlossaryStale.language).in_(codes),
                )
                .order_by(sq.col(ChapterGlossaryStale.chapter_serial))
            ).all()

        chapters: List[Dict[str, Any]] = []
        seen: Set[int] = set()
        for row in rows:
            terms = [item for item in (row.terms or []) if isinstance(item, dict)]
            if not terms or row.chapter_serial in seen:
                continue
            seen.add(row.chapter_serial)
            chapters.append(
                {
                    "id": row.chapter_id,
                    "serial": row.chapter_serial,
                    "title": row.title,
                    "terms": terms,
                }
            )
        return {
            "language": target.value,
            "total": len(chapters),
            "terms": sorted(
                {item.get("source") for chapter in chapters for item in chapter["terms"]}
            ),
            "chapters": chapters,
        }

    def _impact_maps(self, sess, novel_id: str, codes: List[str]) -> Tuple[Dict, Dict, Dict, Dict]:
        """The term maps and chapter titles a scan of this novel needs."""
        glossary_rows = sess.exec(
            sq.select(NovelGlossary).where(
                sq.col(NovelGlossary.novel_id) == novel_id,
                sq.col(NovelGlossary.language).in_(codes),
            )
        ).all()
        chapter_rows = sess.exec(
            sq.select(Chapter.id, Chapter.serial, Chapter.title).where(
                sq.col(Chapter.novel_id) == novel_id
            )
        ).all()
        version_maps = {
            entry.language: glossary_service.live_versions(dict(entry.terms), entry.extra)
            for entry in glossary_rows
        }
        type_maps = {
            entry.language: {
                str(term): str(detail.get("type") or "")
                for term, detail in ((entry.extra or {}).get("details") or {}).items()
                if isinstance(detail, dict)
            }
            for entry in glossary_rows
        }
        render_maps = {
            entry.language: {str(term): str(en) for term, en in (entry.terms or {}).items()}
            for entry in glossary_rows
        }
        chapters_by_serial = {
            serial: (chapter_id, title) for chapter_id, serial, title in chapter_rows
        }
        return version_maps, type_maps, render_maps, chapters_by_serial

    def _stale_entry(
        self,
        translation: ChapterTranslation,
        found: Tuple[str, str],
        versions: Dict[str, int],
        types: Dict[str, str],
        used: Dict[str, int],
        present: Iterable[str],
        covered: Dict[str, int],
    ) -> Dict[str, Any]:
        """One chapter's row, from the source terms already stored for it.

        No file is read here, so a glossary save answers from the database.
        """
        terms: List[Dict[str, Any]] = list(glossary_service.stale_used(used, versions))
        seen: Set[str] = {item["source"] for item in terms}
        for term in present:
            if term in used or term in seen or term not in versions:
                continue
            if types.get(term) in GENERIC_TERM_TYPES:
                continue
            # The translation already says this rendering, and the rendering
            # has not changed since: a re-run would write the same words.
            if covered.get(term) == versions[term]:
                continue
            seen.add(term)
            terms.append({"source": term, "used": 0, "current": versions[term]})
        chapter_id, title = found
        return {
            "id": chapter_id,
            "serial": translation.chapter_serial,
            "title": translation.chapter_title or title,
            "terms": terms,
            "source_terms": [str(term) for term in present],
            "covered": covered,
        }

    def _scan_chapter(
        self,
        novel_id: str,
        translation: ChapterTranslation,
        maps: Tuple[Dict, Dict, Dict, Dict],
    ) -> Optional[Dict[str, Any]]:
        """Read one chapter's files and keep the terms its source holds.

        The source terms stay valid until the chapter is fetched again, so a
        later save does not need the file.
        """
        version_maps, type_maps, render_maps, chapters_by_serial = maps
        found = chapters_by_serial.get(translation.chapter_serial)
        if not found:
            return None
        # A chapter with no readable file still reports the terms its
        # translation used; the source terms stay empty until it is read.
        text = _chapter_text(novel_id, translation.chapter_serial) or ""
        versions = _language_entry(version_maps, translation.language, {})
        types = _language_entry(type_maps, translation.language, {})
        renderings = _language_entry(render_maps, translation.language, {})
        used = glossary_service.used_versions(translation.extra)
        present = [term for term in versions if term in text] if text else []
        candidates = new_terms_in_text(text, versions, used, types) if text else []
        covered: Dict[str, int] = {}
        if candidates:
            # Read the translation only when a named term is a candidate.
            translated = _translated_text(translation)
            if translated:
                missing = set(missing_renderings(candidates, renderings, translated))
                covered = {term: versions[term] for term in candidates if term not in missing}
        return self._stale_entry(translation, found, versions, types, used, present, covered)

    def _recompute_chapter(
        self,
        row: ChapterGlossaryStale,
        translation: ChapterTranslation,
        maps: Tuple[Dict, Dict, Dict, Dict],
    ) -> Dict[str, Any]:
        """One stored row again, after the glossary changed. No file is read."""
        version_maps, type_maps, _, chapters_by_serial = maps
        versions = _language_entry(version_maps, translation.language, {})
        types = _language_entry(type_maps, translation.language, {})
        used = glossary_service.used_versions(translation.extra)
        found = chapters_by_serial.get(translation.chapter_serial) or (
            row.chapter_id,
            row.title,
        )
        present = [str(term) for term in (row.source_terms or []) if str(term) in versions]
        covered = {str(term): int(version) for term, version in (row.covered or {}).items()}
        return self._stale_entry(translation, found, versions, types, used, present, covered)

    def _store_stale(
        self,
        novel_id: str,
        target: str,
        codes: List[str],
        chapters: List[Dict[str, Any]],
    ) -> None:
        """Replace the stored scan of one novel and language."""
        with ctx.db.session() as sess:
            sess.exec(
                sq.delete(ChapterGlossaryStale).where(
                    sq.col(ChapterGlossaryStale.novel_id) == novel_id,
                    sq.col(ChapterGlossaryStale.language).in_(codes),
                )
            )
            for chapter in chapters:
                sess.add(
                    ChapterGlossaryStale(
                        novel_id=novel_id,
                        chapter_serial=chapter["serial"],
                        language=target,
                        chapter_id=chapter["id"],
                        title=chapter["title"] or "",
                        terms=chapter["terms"],
                        source_terms=chapter["source_terms"],
                        covered=chapter["covered"],
                        content_hash=chapter["content_hash"],
                    )
                )
            sess.commit()

    def clear_stale_chapter(self, novel_id: str, serial: int) -> None:
        """Drop one chapter's stored scan after its source changed."""
        with ctx.db.session() as sess:
            sess.exec(
                sq.delete(ChapterGlossaryStale).where(
                    sq.col(ChapterGlossaryStale.novel_id) == novel_id,
                    sq.col(ChapterGlossaryStale.chapter_serial) == serial,
                )
            )
            sess.commit()

    def refresh_glossary_stale(
        self,
        novel_id: str,
        language: Optional[Union[LanguageCode, str]] = None,
    ) -> int:
        """Rescan every translated chapter and store its stale terms.

        A finished translation job or a glossary save changes which terms are
        new, so the scan runs there, once. Only a chapter whose translation
        changed is read from disk; the other rows answer from the database.
        Returns the number of chapters that need a new translation.
        """
        target = language_codes(_language_value(language))[0]
        codes = language_codes(target)
        with ctx.db.session() as sess:
            maps = self._impact_maps(sess, novel_id, codes)
            translations = sess.exec(
                sq.select(ChapterTranslation).where(
                    sq.col(ChapterTranslation.novel_id) == novel_id,
                    sq.col(ChapterTranslation.language).in_(codes),
                )
            ).all()
            rows = sess.exec(
                sq.select(ChapterGlossaryStale).where(
                    sq.col(ChapterGlossaryStale.novel_id) == novel_id,
                    sq.col(ChapterGlossaryStale.language) == target,
                )
            ).all()
        stored = {row.chapter_serial: row for row in rows}
        # One row per chapter. A chapter may hold a base-language translation
        # and a region one; the exact target wins, as it did in the old scan.
        best: Dict[int, ChapterTranslation] = {}
        for translation in sorted(
            translations, key=lambda item: (item.language != target, item.chapter_serial)
        ):
            if translation.is_available:
                best.setdefault(translation.chapter_serial, translation)
        entries: List[Dict[str, Any]] = []
        for serial in sorted(best):
            translation = best[serial]
            content_hash = translation.content_hash or ""
            row = stored.get(translation.chapter_serial)
            if row and row.content_hash and row.content_hash == content_hash:
                entry = self._recompute_chapter(row, translation, maps)
            else:
                entry = self._scan_chapter(novel_id, translation, maps)
            if not entry:
                continue
            entry["content_hash"] = content_hash
            entries.append(entry)
        self._store_stale(novel_id, target, codes, entries)
        return sum(1 for entry in entries if entry["terms"])

    def backfill_glossary_stale(self) -> int:
        """Store a scan for every translated chapter that has none.

        A glossary from before this table cannot be trusted to an empty row
        set, because the page reads rows only. A chapter already stored for its
        current translation is skipped, so this is cheap after the first run.
        """
        filled = 0
        with ctx.db.session() as sess:
            glossaries = sess.exec(sq.select(NovelGlossary.novel_id, NovelGlossary.language)).all()
        for novel_id, language in glossaries:
            target = language_codes(str(language))[0]
            codes = language_codes(target)
            with ctx.db.session() as sess:
                scanned = {
                    (row.chapter_serial, row.content_hash)
                    for row in sess.exec(
                        sq.select(ChapterGlossaryStale).where(
                            sq.col(ChapterGlossaryStale.novel_id) == novel_id,
                            sq.col(ChapterGlossaryStale.language) == target,
                        )
                    ).all()
                }
                translations = sess.exec(
                    sq.select(ChapterTranslation).where(
                        sq.col(ChapterTranslation.novel_id) == novel_id,
                        sq.col(ChapterTranslation.language).in_(codes),
                    )
                ).all()
            if all(
                (item.chapter_serial, item.content_hash or "") in scanned
                for item in translations
                if item.is_available
            ):
                continue
            self.refresh_glossary_stale(novel_id, language)
            filled += 1
        return filled

    def update_glossary_details(
        self,
        novel_id: str,
        language: LanguageCode,
        details: Dict[str, Any],
        expected_revision: Optional[int] = None,
    ) -> int:
        """Merge validator records into a glossary without touching its terms.

        Used by the details-only backfill. Only keys already present in the flat
        term map are kept, so a record cannot outlive its term. A backfill that
        took minutes must not overwrite details from a manual save made while it
        ran, so `expected_revision` is checked before the merge.
        """
        with ctx.db.session() as sess:
            row = sess.exec(
                sq.select(NovelGlossary)
                .where(
                    sq.col(NovelGlossary.novel_id) == novel_id,
                    sq.col(NovelGlossary.language) == language.value,
                )
                .limit(1)
            ).first()
            if not row:
                if expected_revision not in (None, 0):
                    raise ServerErrors.glossary_conflict
                return 0
            if expected_revision is not None:
                current = int(row.updated_at or 0)
                if current != int(expected_revision):
                    raise ServerErrors.glossary_conflict

            terms = dict(row.terms or {})
            applied = {key: value for key, value in details.items() if key in terms}
            extra = {**(row.extra or {})}
            merged = glossary_service.merge_details(
                terms,
                extra.get("details") or {},
                applied,
            )
            if merged:
                extra["details"] = merged
            else:
                extra.pop("details", None)
            row.extra = extra
            sess.add(row)
            sess.commit()
        # A type or a rendering can change which chapters are stale.
        self.refresh_glossary_stale(novel_id, language)
        return len(applied)

    def delete(self, novel_id: str, language: Optional[LanguageCode] = None) -> bool:
        if language:
            return self.delete_translation(novel_id, language)
        novel_dir = ctx.files.resolve(f"novels/{novel_id}")
        shutil.rmtree(novel_dir, True)
        with ctx.db.session() as sess:
            novel = sess.get(Novel, novel_id)
            if not novel:
                return True

            # Capture the libraries before their membership rows are removed:
            # their cached count must be refreshed once the novel is gone, or the
            # libraries list keeps showing a stale count.
            library_ids = list(
                sess.exec(
                    sq.select(LibraryNovel.library_id).where(
                        sq.col(LibraryNovel.novel_id) == novel_id
                    )
                ).all()
            )

            # SQLite does not enforce the declared foreign keys, so every
            # novel-scoped row has to go explicitly. Children come before the
            # rows they reference; this order is also valid on Postgres.
            for model in (
                Narration,
                ChapterTranslation,
                ChapterGlossaryStale,
                ChapterSummary,
                Chapter,
                VolumeTranslation,
                Volume,
                NovelTranslation,
                NovelGlossary,
                NovelTag,
                LibraryNovel,
                ReadHistory,
                Artifact,
            ):
                sess.exec(sq.delete(model).where(sq.col(model.novel_id) == novel_id))

            for library_id in library_ids:
                library = sess.get(Library, library_id)
                if not library:
                    continue
                extra = library.extra.copy()
                extra["novel_count"] = sess.exec(
                    sq.select(sq.func.count())
                    .select_from(LibraryNovel)
                    .where(LibraryNovel.library_id == library_id)
                ).one()
                library.extra = extra

            sess.delete(novel)
            sess.commit()
        ctx.recommendations.invalidate(novel_id)
        ctx.recommendations.index_remove(novel_id)
        return True

    def delete_translation(self, novel_id: str, language: LanguageCode) -> bool:
        """Remove one target language of a novel: translation rows, glossary,
        translated chapter files, and artifacts in that language."""
        lang = language.value
        with ctx.db.session() as sess:
            chapters = sess.exec(
                sq.select(ChapterTranslation).where(
                    sq.col(ChapterTranslation.novel_id) == novel_id,
                    sq.col(ChapterTranslation.language) == lang,
                )
            ).all()
            for chapter in chapters:
                ctx.files.resolve(chapter.content_file).unlink(True)

            summaries = sess.exec(
                sq.select(ChapterSummary).where(
                    sq.col(ChapterSummary.novel_id) == novel_id,
                    sq.col(ChapterSummary.language) == lang,
                )
            ).all()
            for summary in summaries:
                ctx.files.resolve(summary.content_file).unlink(True)

            artifacts = sess.exec(
                sq.select(Artifact).where(
                    sq.col(Artifact.novel_id) == novel_id,
                    sq.col(Artifact.language) == lang,
                )
            ).all()

            # Derived rows go first: a narration references its summary and
            # audio artifacts, and those artifacts are removed with the
            # translation. The glossary is language-scoped too.
            for model in (
                Narration,
                ChapterSummary,
                ChapterTranslation,
                ChapterGlossaryStale,
                VolumeTranslation,
                NovelTranslation,
                NovelGlossary,
            ):
                sess.exec(
                    sq.delete(model).where(
                        sq.col(model.novel_id) == novel_id,
                        sq.col(model.language) == lang,
                    )
                )

            for artifact in artifacts:
                ctx.files.resolve(artifact.output_file).unlink(True)
                sess.delete(artifact)
            sess.commit()
        return True

    def find_by_url(self, novel_url: str) -> Optional[Novel]:
        with ctx.db.session() as sess:
            return sess.exec(sq.select(Novel).where(Novel.url == novel_url)).first()

    def find_by_slug(self, slug: str) -> Optional[Novel]:
        with ctx.db.session() as sess:
            return sess.exec(sq.select(Novel).where(sq.col(Novel.slug) == slug)).first()
