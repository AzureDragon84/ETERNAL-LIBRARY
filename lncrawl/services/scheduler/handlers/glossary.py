from hashlib import sha256
import logging
from typing import Any, Dict, List, Sequence, Tuple

import sqlmodel as sq

from ....context import ctx
from ....dao import Chapter, LanguageCode
from ....enums import JobType
from ...glossary import (
    DECISION_SYSTEM,
    GLOSSARY_EXTRACTORS,
    TYPES,
    Candidate,
    decision_prompt,
    existing_candidates,
    mark,
    mine,
    order_for_batches,
    parse_decisions,
    term_stats,
    validate,
    with_merged_aliases,
)
from ...llm.translate import html_to_text
from ._base import AbortedException, BaseHandler, HandlerException

# A failed job keeps parsed batches so a retry does not pay for them twice.
# The cache is cleared on success; this bound only protects a long failing run.
RESUME_LIMIT = 100

logger = logging.getLogger(__name__)

# A model can return a valid answer with one broken JSON character. Retry the
# same batch instead of failing the whole build; the successful reply is cached.
DECISION_ATTEMPTS = 3


def _trim_resume(resume: Dict[str, Any]) -> None:
    while len(resume) > RESUME_LIMIT:
        resume.pop(next(iter(resume)))


def _remember_resume(resume: Dict[str, Any], key: str, parsed: Dict[str, Any]) -> None:
    resume[key] = parsed
    _trim_resume(resume)


MINER_REASONS = {
    "contained": "contained in a longer term",
    "fragment": "fragment of a longer term",
}


def rejected_candidates(candidates: Sequence[Candidate]) -> Dict[str, str]:
    """Terms a build dropped, mapped to the reason when one is known.

    The miner and the model both record a reason. A merged term is dropped
    too, so it must enter the rejected store or the next build proposes it
    again.
    """
    return {
        row.zh: MINER_REASONS.get(row.dropped_reason, row.dropped_reason)
        for row in candidates
        if row.status in {"rejected", "merged"}
    }


class GlossaryHandler(BaseHandler):
    @staticmethod
    def can_activate(job) -> bool:
        return job.type == JobType.GLOSSARY

    def run(self) -> None:
        novel_id = self.job.extra.get("novel_id")
        if not novel_id:
            raise HandlerException("No novel id")
        novel = ctx.novels.get(str(novel_id))

        source = (novel.language or "").lower()
        if source and not source.startswith(("zh", "en")):
            raise HandlerException(
                "Glossary mining supports Chinese and English source novels "
                f"(novel language: {source})"
            )

        language = str(
            self.job.extra.get("language") or ctx.config.translator.target_language or "en"
        )
        try:
            target = LanguageCode(language)
        except ValueError as error:
            raise HandlerException(f"Unknown target language: {language}") from error

        chapter_limit = max(0, int(self.job.extra.get("chapter_limit") or 0))
        min_freq = max(1, int(self.job.extra.get("min_frequency") or 1))
        batch_size = max(1, int(self.job.extra.get("batch_size") or 30))
        model = self.job.extra.get("model") or None
        details_only = bool(self.job.extra.get("details_only"))
        extractor = str(self.job.extra.get("extractor") or "jieba")
        if not details_only and extractor not in GLOSSARY_EXTRACTORS:
            raise HandlerException(
                f"Unknown glossary extractor: {extractor!r}; "
                f"expected one of {', '.join(GLOSSARY_EXTRACTORS)}"
            )
        ngram_min_freq = max(1, int(self.job.extra.get("ngram_min_freq") or 2))
        max_candidates = int(self.job.extra.get("max_candidates") or 0)
        if max_candidates <= 0:
            max_candidates = 1000 if extractor != "jieba" else 300

        stored = ctx.novels.list_glossaries(novel.id, include_details=True).get(language, {})
        stored_revision = int(stored.get("revision") or 0)
        stored_terms: Dict[str, str] = {}
        stored_details: Dict[str, Any] = {}
        stored_rejected: List[str] = []
        raw_terms = stored.get("terms") or {}
        if isinstance(raw_terms, dict):
            stored_terms = {str(key): str(value) for key, value in raw_terms.items()}
        raw_details = stored.get("details") or {}
        if isinstance(raw_details, dict):
            stored_details = raw_details
        raw_rejected = stored.get("rejected") or []
        if isinstance(raw_rejected, (list, tuple, set)):
            stored_rejected = [str(term) for term in raw_rejected if term]

        pending_terms: List[str] = []
        if details_only:
            if not stored_terms:
                raise HandlerException("No glossary terms are available to backfill")
            pending_terms = [term for term in stored_terms if term not in stored_details]
            if not pending_terms:
                raise HandlerException("Every glossary term already has validator details")

        if not self.job.is_running:
            self._set_running()

        # A backfill validates existing terms, so it needs the whole corpus for
        # aliases and contexts; a chapter_limit would drop terms that first appear
        # later. A normal build still honours its limit.
        chapters = self._load_chapters(novel.id, 0 if details_only else chapter_limit)
        if not chapters:
            raise HandlerException(
                "No chapter content is available to validate"
                if details_only
                else "No chapter content is available to mine"
            )
        corpus = "\n\n".join(text for _, text in chapters)

        # A term saved before the build stored the report columns has no
        # frequency or chapter range. Fill them here; this is a local scan, not
        # a model call, and it runs once per glossary.
        stored_stats: Dict[str, Dict[str, Any]] = {}
        pending_stats = [
            zh for zh in stored_terms if not (stored_details.get(zh) or {}).get("freq")
        ]
        if pending_stats:
            stats = term_stats(pending_stats, chapters)
            stored_stats = {
                zh: {**(stored_details.get(zh) or {}), **value}
                for zh, value in stats.items()
                if value["freq"]
            }

        skipped: List[str] = []
        try:
            if details_only:
                # Cap before scanning the corpus: each candidate costs a full pass
                # for its frequency, serials and contexts.
                candidates = existing_candidates(
                    pending_terms[:max_candidates], corpus, chapters
                )
            else:
                # Saved and rejected terms must not spend candidate slots, so
                # each build reviews the next highest-ranked new terms. Saved
                # terms still go into the prompt as KNOWN renderings.
                candidates = mine(
                    chapters,
                    min_freq=min_freq,
                    extractor=extractor,
                    ngram_min_freq=ngram_min_freq,
                    source=source or "zh",
                    exclude=[*stored_terms, *stored_rejected],
                )
                skipped = mark(candidates, corpus)
        except RuntimeError as error:
            raise HandlerException(str(error)) from error

        remaining = 0
        if details_only:
            selected = candidates[:max_candidates]
            if not selected:
                raise HandlerException("No glossary terms without details are available")
        else:
            ready = [row for row in candidates if row.status == "candidate"]
            selected = order_for_batches(ready[:max_candidates])
            remaining = max(0, len(ready) - len(selected))
            if not selected:
                raise HandlerException("No glossary candidates survived the miner")

        batches = [
            selected[start : start + batch_size] for start in range(0, len(selected), batch_size)
        ]
        if self.job.total != len(batches):
            with ctx.db.session() as sess:
                ctx.jobs._update(sess, self.job.id, total=len(batches))
                sess.commit()
            self.job.total = len(batches)

        decisions: Dict[str, Dict[str, Any]] = {}
        known: Dict[str, str] = dict(stored_terms)
        resume = self.job.extra.get("glossary_resume") or {}
        if not isinstance(resume, dict):
            resume = {}
        _trim_resume(resume)
        for index, batch in enumerate(batches, start=1):
            if self.signal.is_set():
                raise AbortedException()
            prompt = decision_prompt(batch, language, known=known, source=source or "zh")
            cache_key = sha256(
                f"{DECISION_SYSTEM}\x00{model or ''}\x00{prompt}".encode()
            ).hexdigest()
            cached = resume.get(cache_key)
            try:
                if isinstance(cached, dict):
                    parsed = cached
                else:
                    parsed: Dict[str, Dict[str, Any]] = {}
                    for attempt in range(1, DECISION_ATTEMPTS + 1):
                        if self.signal.is_set():
                            raise AbortedException()
                        result = ctx.llm.generate(
                            "glossary",
                            DECISION_SYSTEM,
                            prompt,
                            signal=self.signal,
                            novel_id=novel.id,
                            job_id=self.job.id,
                            model=model,
                        )
                        try:
                            parsed = parse_decisions(result.text)
                            break
                        except ValueError as error:
                            if attempt >= DECISION_ATTEMPTS:
                                raise ValueError(
                                    f"invalid JSON after {DECISION_ATTEMPTS} attempts: {error}"
                                ) from error
                            logger.warning(
                                f"glossary batch {index}/{len(batches)}: invalid JSON "
                                f"(attempt {attempt}/{DECISION_ATTEMPTS}): {error}"
                            )
                    _remember_resume(resume, cache_key, parsed)
                    self._set_extra(glossary_resume=resume)
                decisions.update(parsed)
                known.update(
                    {
                        str(zh): str(row.get("en") or "")
                        for zh, row in parsed.items()
                        if isinstance(row, dict)
                        and row.get("status", "approved") == "approved"
                        and row.get("en")
                        and row.get("type") in TYPES
                        and row.get("render", "translate") != "drop"
                    }
                )
            except AbortedException:
                raise
            except Exception as error:
                raise HandlerException(
                    f"Glossary batch {index}/{len(batches)} failed: {error}"
                ) from error
            # Leave the last item pending so the job cannot report success before
            # the validated terms are written.
            if index < len(batches):
                self._increment()

        result = validate(
            decisions,
            selected,
            corpus,
            novel.id,
            details_for_all=details_only,
            stored_terms=stored_terms,
            stored_details=stored_details,
        )
        terms, details = result.terms, result.details
        errors, notes = result.errors, result.notes
        newly_rejected = rejected_candidates(candidates)
        rejected = len(newly_rejected)
        if details_only:
            # The flat map is authoritative: the validator may propose a different
            # rendering, but it must not make the stored detail disagree with it.
            details = {**stored_stats, **details}
            details = {
                key: {**value, "en": stored_terms[key]}
                for key, value in details.items()
                if key in stored_terms
            }
            details = with_merged_aliases(details, result.merged_aliases, stored_details)
            if not details:
                reason = "No validator details were produced"
                if errors:
                    reason += ": " + "; ".join(errors[:3])
                raise HandlerException(reason)
            filled = ctx.novels.update_glossary_details(
                novel.id,
                target,
                details,
                expected_revision=stored_revision,
            )
            if not filled:
                raise HandlerException(
                    "No details were stored; the glossary changed during the backfill"
                )
            self._set_extra(
                glossary_details_only=True,
                glossary_chapters=len(chapters),
                glossary_batches=len(batches),
                glossary_mined=len(candidates),
                glossary_selected=len(selected),
                glossary_undecided=sum(1 for row in selected if row.zh not in decisions),
                glossary_rejected=rejected,
                glossary_details_filled=filled,
                glossary_total=len(stored_terms),
                glossary_errors=errors[:20],
                glossary_error_count=len(errors),
                glossary_notes=notes[:50],
                glossary_note_count=len(notes),
                glossary_resume={},
            )
            return

        if not terms and not (stored_terms or newly_rejected):
            reason = "No glossary terms were approved"
            if errors:
                reason += ": " + "; ".join(errors[:3])
            raise HandlerException(reason)

        # Existing terms are authoritative. A build adds new terms and their
        # details; it cannot rename a saved rendering. Only the details-only
        # backfill may fill an existing record.
        merged = {**terms, **stored_terms}
        new_details = {key: value for key, value in details.items() if key not in stored_terms}
        new_details.update(stored_stats)
        new_details = with_merged_aliases(new_details, result.merged_aliases, stored_details)
        if terms or newly_rejected or new_details:
            ctx.novels.update_glossary(
                novel.id,
                target,
                merged,
                details=new_details,
                rejected_terms=list(newly_rejected),
                rejected_reasons=newly_rejected,
                expected_revision=stored_revision,
            )

        self._set_extra(
            glossary_extractor=extractor,
            glossary_chapters=len(chapters),
            glossary_batches=len(batches),
            glossary_mined=len(candidates),
            glossary_selected=len(selected),
            glossary_undecided=sum(1 for row in selected if row.zh not in decisions),
            glossary_rejected=rejected,
            glossary_added=len([term for term in terms if term not in stored_terms]),
            glossary_remaining=remaining,
            glossary_terms=len(terms),
            glossary_total=len(merged),
            glossary_errors=errors[:20],
            glossary_error_count=len(errors),
            glossary_notes=notes[:50],
            glossary_note_count=len(notes),
            glossary_skipped=skipped,
            glossary_resume={},
        )

    def _load_chapters(self, novel_id: str, limit: int) -> List[Tuple[int, str]]:
        with ctx.db.session() as sess:
            rows = sess.exec(
                sq.select(Chapter)
                .where(sq.col(Chapter.novel_id) == novel_id)
                .order_by(sq.col(Chapter.serial))
            ).all()

        chapters: List[Tuple[int, str]] = []
        for row in rows:
            if self.signal.is_set():
                raise AbortedException()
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
