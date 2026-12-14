from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from hashlib import sha256
import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

import sqlmodel as sq

from ...._server_errors import ServerError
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
from ...jobs import batch_cache
from ...llm.translate import html_to_text
from ._base import AbortedException, BaseHandler, HandlerException

logger = logging.getLogger(__name__)

# A model can return a valid answer with one broken JSON character. Retry the
# same batch instead of failing the whole build; the successful reply is cached.
DECISION_ATTEMPTS = 3

# A build runs for many minutes, and the write carries the glossary revision it
# read. A save, an import or another job in that window moves the revision and
# the write is refused. Read again, merge, and write once more instead of
# throwing away every paid batch. A second conflict means the glossary is being
# changed faster than a retry can win, so the run stops with a clear message.
SAVE_ATTEMPTS = 2


def _approved_terms(parsed: Dict[str, Any]) -> Dict[str, str]:
    """Renderings a batch approved, for the next batch's KNOWN list."""
    return {
        str(zh): str(row.get("en") or "")
        for zh, row in parsed.items()
        if isinstance(row, dict)
        and row.get("status", "approved") == "approved"
        and row.get("en")
        and row.get("type") in TYPES
        and row.get("render", "translate") != "drop"
    }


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
        self._save_needed = False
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
        # A details pass computes these for its own terms, so this one-time fill
        # is for a normal build only.
        pending_stats = (
            []
            if details_only
            else [zh for zh in stored_terms if not (stored_details.get(zh) or {}).get("freq")]
        )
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
                candidates = existing_candidates(pending_terms[:max_candidates], corpus, chapters)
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
        # A job from before the cache table kept its paid batches in its extra.
        # Move them out on first use, so the row stays small from now on.
        legacy = self.job.extra.get("glossary_resume")
        if isinstance(legacy, dict) and legacy:
            batch_cache.import_batches(self.job.id, legacy)
            ctx.jobs.update_extra(self.job, lambda extra: extra.pop("glossary_resume", None))
        resume = batch_cache.load(self.job.id)
        # A replay names the job it repeats. Copying inside the handler keeps
        # the batches in place before the first prompt is built, so the run
        # cannot start with an empty cache.
        source = self.job.extra.get("glossary_cache_from")
        if not resume and isinstance(source, str) and source:
            batch_cache.copy(source, self.job.id)
            resume = batch_cache.load(self.job.id)
        # Send several batches at once. Each wave builds its prompts from the
        # decisions known when the wave starts, so a later wave still sees the
        # earlier renderings.
        workers = ctx.llm.workers(limit=len(batches))
        executor = ThreadPoolExecutor(max_workers=workers)
        # Batches that failed every attempt, as readable text for the job error.
        failed_batches: List[str] = []
        # Batches answered so far, cached or fresh, for the live progress counts.
        answered = 0

        def _keep(index: int, cache_key: str, parsed: Dict[str, Any]) -> None:
            """Record one answered batch and publish the running counts."""
            nonlocal answered
            decisions.update(parsed)
            known.update(_approved_terms(parsed))
            resume[cache_key] = parsed
            batch_cache.save(self.job.id, cache_key, parsed)
            answered += 1
            self._set_extra(
                glossary_progress_batches=answered,
                glossary_progress_terms=len(decisions),
            )
            # A full step count marks the job done, so leave the last batch
            # pending: the job must not report success before the terms are
            # written.
            if index < len(batches):
                self._increment()

        try:
            for start in range(0, len(batches), workers):
                wave = list(enumerate(batches[start : start + workers], start=start + 1))
                pending: List[Tuple[int, str, str]] = []
                for index, batch in wave:
                    if self.signal.is_set():
                        raise AbortedException()
                    prompt = decision_prompt(batch, language, known=known, source=source or "zh")
                    cache_key = sha256(
                        f"{DECISION_SYSTEM}\x00{model or ''}\x00{prompt}".encode()
                    ).hexdigest()
                    cached = resume.get(cache_key)
                    if isinstance(cached, dict):
                        # No model call for this batch; it was paid for already.
                        logger.warning(
                            f"glossary batch {index}/{len(batches)} reused from the cache"
                        )
                        _keep(index, cache_key, cached)
                    else:
                        pending.append((index, cache_key, prompt))

                futures = {
                    executor.submit(
                        self._decide,
                        index,
                        len(batches),
                        prompt,
                        model,
                        novel.id,
                    ): (index, cache_key, prompt)
                    for index, cache_key, prompt in pending
                }
                # Take each batch as it lands, so the job row moves forward on
                # every batch and not only when the whole wave is done. A batch
                # that fails is reported; its reply is retried once more by a
                # re-run, which reads it from the cache for free.
                waiting = set(futures)
                while waiting:
                    finished, waiting = wait(waiting, return_when=FIRST_COMPLETED)
                    for future in finished:
                        index, cache_key, prompt = futures[future]
                        try:
                            parsed = future.result()
                        except AbortedException:
                            raise
                        except Exception as error:
                            logger.warning(f"glossary batch {index}/{len(batches)}: {error}")
                            failed_batches.append(f"batch {index}/{len(batches)}: {error}")
                            continue
                        _keep(index, cache_key, parsed)
        finally:
            executor.shutdown(wait=False)

        # A cancel that landed during the last wave must not write the terms.
        self._ensure_active()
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
                self._fail_on_batches(failed_batches, len(batches))
                reason = "No validator details were produced"
                if errors:
                    reason += ": " + "; ".join(errors[:3])
                raise HandlerException(reason)
            self._save_needed = True
            filled = self._fill_details(novel, target, details)
            if not filled:
                raise HandlerException(
                    "No details were stored; the glossary changed during the backfill"
                )
            if not failed_batches:
                batch_cache.clear(self.job.id)
            self._set_extra(
                glossary_complete=not failed_batches,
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
                glossary_failed=failed_batches[:20],
                glossary_failed_count=len(failed_batches),
            )
            self._fail_on_batches(failed_batches, len(batches))
            return

        if not terms and not (stored_terms or newly_rejected):
            reason = "No glossary terms were approved"
            if errors:
                reason += ": " + "; ".join(errors[:3])
            if failed_batches:
                reason += f"; {len(failed_batches)} of {len(batches)} batches failed: " + "; ".join(
                    failed_batches[:3]
                )
            raise HandlerException(reason)

        # Existing terms are authoritative. A build adds new terms and their
        # details; it cannot rename a saved rendering. Only the details-only
        # backfill may fill an existing record.
        # A saved term keeps its stored detail record, so a later build cannot
        # overwrite it. Only the local report columns are refreshed.
        details_all = {
            **{key: value for key, value in details.items() if key not in stored_terms},
            **stored_stats,
        }
        details_all = with_merged_aliases(details_all, result.merged_aliases, stored_details)
        self._save_needed = bool(terms or newly_rejected or details_all)
        total_terms = len({**terms, **stored_terms})
        # A complete build needs no replay, so it drops the batch cache too.
        # A partial one keeps it: a re-run pays only for the failed batches.
        if not failed_batches:
            batch_cache.clear(self.job.id)
        if self._save_needed:
            total_terms = self._save_build(novel, target, terms, details_all, newly_rejected)

        self._set_extra(
            glossary_complete=not failed_batches,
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
            glossary_total=total_terms,
            glossary_errors=errors[:20],
            glossary_error_count=len(errors),
            glossary_notes=notes[:50],
            glossary_note_count=len(notes),
            glossary_skipped=skipped,
            glossary_failed=failed_batches[:20],
            glossary_failed_count=len(failed_batches),
        )
        self._fail_on_batches(failed_batches, len(batches))

    def _decide(
        self,
        index: int,
        total: int,
        prompt: str,
        model: Optional[str],
        novel_id: str,
    ) -> Dict[str, Dict[str, Any]]:
        """One glossary batch, retried while the reply is not valid JSON."""
        parsed: Dict[str, Dict[str, Any]] = {}
        for attempt in range(1, DECISION_ATTEMPTS + 1):
            if self.signal.is_set():
                raise AbortedException()
            result = ctx.llm.generate(
                "glossary",
                DECISION_SYSTEM,
                prompt,
                signal=self.signal,
                novel_id=novel_id,
                job_id=self.job.id,
                model=model,
            )
            try:
                return parse_decisions(result.text)
            except ValueError as error:
                if attempt >= DECISION_ATTEMPTS:
                    raise ValueError(
                        f"invalid JSON after {DECISION_ATTEMPTS} attempts: {error}"
                    ) from error
                logger.warning(
                    f"glossary batch {index}/{total}: invalid JSON "
                    f"(attempt {attempt}/{DECISION_ATTEMPTS}): {error}"
                )
        return parsed

    def _save_build(
        self,
        novel,
        target: LanguageCode,
        terms: Dict[str, str],
        details: Dict[str, Any],
        rejected: Dict[str, str],
    ) -> int:
        """Write a finished build, re-reading the glossary when it changed.

        A build only adds terms; a saved rendering stays. The glossary can move
        while the model works (a manual save, an import, another job), and the
        write carries the revision it read. So each attempt reads the rows
        again, merges the new terms into them, and saves with the fresh
        revision. Returns the saved term count.
        """
        self._ensure_active()
        last_error: Optional[Exception] = None
        for attempt in range(1, SAVE_ATTEMPTS + 1):
            stored = ctx.novels.list_glossaries(novel.id, include_details=True).get(
                target.value, {}
            )
            revision = int(stored.get("revision") or 0)
            stored_terms = {str(zh): str(en) for zh, en in (stored.get("terms") or {}).items()}
            merged = {**terms, **stored_terms}
            try:
                ctx.novels.update_glossary(
                    novel.id,
                    target,
                    merged,
                    details=details,
                    rejected_terms=list(rejected),
                    rejected_reasons=rejected,
                    expected_revision=revision,
                )
                return len(merged)
            except ServerError as error:
                if getattr(error, "status_code", None) != 409:
                    raise
                last_error = error
                logger.warning(
                    f"glossary {self.job.id}: the glossary changed before the save "
                    f"(attempt {attempt}/{SAVE_ATTEMPTS}); merging and retrying"
                )
        raise HandlerException(
            "The glossary kept changing while this build saved. "
            "Run it again; the finished batches stay cached."
        ) from last_error

    def _fill_details(self, novel, target: LanguageCode, details: Dict[str, Any]) -> int:
        """Write validator details, re-reading the revision on a conflict."""
        self._ensure_active()
        last_error: Optional[Exception] = None
        for _ in range(SAVE_ATTEMPTS):
            stored = ctx.novels.list_glossaries(novel.id, include_details=True).get(
                target.value, {}
            )
            revision = int(stored.get("revision") or 0)
            try:
                return ctx.novels.update_glossary_details(
                    novel.id, target, details, expected_revision=revision
                )
            except ServerError as error:
                if getattr(error, "status_code", None) != 409:
                    raise
                last_error = error
        raise HandlerException(
            "The glossary kept changing while the details were saved. "
            "Run it again; the finished batches stay cached."
        ) from last_error

    def _ensure_active(self) -> None:
        """Stop before a write when a cancel arrived while the model worked."""
        if self.signal.is_set():
            raise AbortedException()

    @staticmethod
    def _fail_on_batches(failures: List[str], total: int) -> None:
        """Report a partial build after the finished batches were saved.

        The terms of the failed batches are not stored and not marked rejected,
        so the next build proposes them again. The resume cache is kept, so a
        re-run pays only for the missing ones.
        """
        if not failures:
            return
        raise HandlerException(
            f"{len(failures)} of {total} glossary batches failed: "
            f"{'; '.join(failures[:3])}. The other batches are saved; "
            "run the build again to finish the rest."
        )

    def success_blocker(self) -> Optional[str]:
        if self._save_needed and not (self.job.extra or {}).get("glossary_complete"):
            return (
                "The model work finished but the glossary was not saved. "
                "Run the build again; the finished batches stay cached."
            )
        return None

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
