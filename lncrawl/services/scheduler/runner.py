from dataclasses import dataclass
import logging
from threading import Event
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ...context import ctx
from ...dao import Job
from ...enums import JobType
from ...utils.event_lock import EventLock
from ...utils.time_utils import current_timestamp
from .handlers import run_job

logger = logging.getLogger(__name__)


@dataclass
class _Claim:
    signal: Event
    user_id: str
    domain: Optional[str]
    started_at: int
    # Only for the read-only thread report; claiming behaviour ignores it.
    type: Optional[JobType] = None


_lock = EventLock()
_queue: Dict[str, _Claim] = {}

# One `crawler` setting per group of job types, as (key, types, hard). A ceiling
# of 0 means no limit. A soft group may go over its ceiling when a worker is free
# and no other type waits; a hard group never does.
_JOB_LIMIT_GROUPS: Tuple[Tuple[str, Tuple[JobType, ...], bool], ...] = (
    ("translation_jobs", (JobType.CHAPTER_TRANSLATION,), False),
    ("summary_jobs", (JobType.SUMMARY,), False),
    ("glossary_jobs", (JobType.GLOSSARY,), False),
    ("narration_jobs", (JobType.NARRATION,), False),
    (
        "crawl_jobs",
        (
            JobType.NOVEL,
            JobType.FULL_NOVEL,
            JobType.CHAPTER,
            JobType.FETCH_MISSING,
            JobType.FETCH_LATEST,
            JobType.SEARCH_SOURCE,
            JobType.SEARCH_ALL_SOURCES,
        ),
        False,
    ),
    # One writer: an export and an artifact build must not overlap.
    ("artifact_jobs", (JobType.ARTIFACT, JobType.EXPORT), True),
)

# A free worker serves another type before these give up their elastic share.
# Translation is steady work with a long backlog; summaries and crawls are
# short and are the reason a chapter wait is worth holding back.
_YIELDING_TYPES: Tuple[JobType, ...] = (JobType.CHAPTER_TRANSLATION,)


def _release(job_id: str) -> None:
    """Release a claimed job from the queue. Caller must hold _lock."""
    claim = _queue.pop(job_id, None)
    if claim:
        claim.signal.set()


def _next_other_type_job(
    job_type: JobType,
    artifact: bool,
    claimed: Iterable[str],
    saturated_domains: Iterable[str],
    hard: Iterable[JobType],
) -> Optional[Job]:
    """The next waiting job of a type other than `job_type`, or None.

    Read-only. Used when `job_type` is at its ceiling and must yield: the free
    worker serves the next type in line instead of staying idle. Hard types
    stay out, so an export and an artifact build still never overlap. The
    caller passes the claimed ids and the saturated domains because it holds
    the queue lock.
    """
    others = [job for job in JobType if job is not job_type and job not in hard]
    return ctx.jobs._pending(
        artifact,
        skip_job_ids=claimed,
        skip_domains=saturated_domains,
        only_types=others,
    )


class JobRunner:
    @staticmethod
    def run(signal: Event, artifact: bool):
        while not signal.is_set():
            claimed = JobRunner._claim_next(signal, artifact)
            if not claimed:
                return  # no pending job

            job, job_signal = claimed
            try:
                run_job(job, job_signal)
            except Exception:
                # handlers normally mark their own failures; this is a safety
                # net for errors escaping run_job
                logger.error(f"Unhandled error running job {job.id}", exc_info=True)
                JobRunner._fail_safe(job.id)
            finally:
                # release from queue
                with _lock:
                    _release(job.id)

            # take a rest before continuing
            signal.wait(ctx.config.crawler.runner_cooldown)

    @staticmethod
    def _claim_next(signal: Event, artifact: bool) -> Optional[Tuple[Job, Event]]:
        with _lock.using(signal):
            while not signal.is_set():
                saturated_domains = JobRunner._saturated_domains()
                active_users = {c.user_id for c in _queue.values()}
                soft, hard = JobRunner._capped_types()
                capped = [*soft, *hard]
                # get next pending job for a user that doesn't have any running job
                job = ctx.jobs._pending(
                    artifact,
                    skip_job_ids=_queue.keys(),
                    skip_user_ids=active_users,
                    skip_domains=saturated_domains,
                    skip_types=capped,
                )
                # if no job for unique users, get pending job for active users.
                # The domain cap stays hard at the source's derived concurrency:
                # one more same-domain job would only block on that source's
                # shared request limiter, wasting a worker.
                if not job:
                    job = ctx.jobs._pending(
                        artifact,
                        skip_job_ids=_queue.keys(),
                        skip_domains=saturated_domains,
                        skip_types=capped,
                    )
                if not job:
                    # Elastic: no job of an uncapped type is waiting, so a type
                    # over its ceiling may use the free worker. The hard types
                    # (export) still wait, because two writers must not overlap.
                    # A soft ceiling still holds while another type has work
                    # waiting: translation must not grow back while summaries
                    # or crawls sit at their own ceiling.
                    job = ctx.jobs._pending(
                        artifact,
                        skip_job_ids=_queue.keys(),
                        skip_domains=saturated_domains,
                        skip_types=hard,
                    )
                    if job and job.type in _YIELDING_TYPES:
                        # A yielding type holds its ceiling while another type
                        # waits, but the free worker must not idle: it serves the
                        # next type in line, even over that type's ceiling.
                        other = _next_other_type_job(
                            job.type,
                            artifact,
                            list(_queue.keys()),
                            saturated_domains,
                            hard,
                        )
                        if other is not None:
                            job = other
                if not job:
                    return None  # no pending job

                # if it is an internal job, cancel it if it is part of a finished job
                if job.parent_job_id and ctx.jobs.cancel_if_dangling(job):
                    logger.debug(f"Dangling job [b]{job.id}[/b] | {job.job_title}")
                    signal.wait(ctx.config.crawler.runner_cooldown)  # take a rest
                    continue  # dangling job is cancelled; try the next one

                # add the job to queue
                job_signal = Event()
                _queue[job.id] = _Claim(
                    job_signal,
                    job.user_id,
                    job.domain,
                    current_timestamp(),
                    job.type,
                )
                return job, job_signal
        return None

    @staticmethod
    def _job_caps() -> Dict[JobType, int]:
        """Ceiling per job type, from the `crawler` settings."""
        cfg = ctx.config.crawler
        caps: Dict[JobType, int] = {}
        for key, types, _hard in _JOB_LIMIT_GROUPS:
            try:
                cap = max(0, int(getattr(cfg, key)))
            except Exception:
                continue
            for job_type in types:
                caps[job_type] = cap
        return caps

    @staticmethod
    def _capped_types() -> Tuple[List[JobType], List[JobType]]:
        """Types already at their ceiling, as (soft, hard). Caller holds _lock."""
        counts: Dict[JobType, int] = {}
        for claim in _queue.values():
            if claim.type is not None:
                counts[claim.type] = counts.get(claim.type, 0) + 1
        caps = JobRunner._job_caps()
        soft: List[JobType] = []
        hard: List[JobType] = []
        for _key, types, is_hard in _JOB_LIMIT_GROUPS:
            cap = caps.get(types[0], 0)
            if cap <= 0 or sum(counts.get(t, 0) for t in types) < cap:
                continue
            # A group is capped only when the whole group reaches the ceiling,
            # so one export and one artifact build cannot run side by side.
            (hard if is_hard else soft).extend(types)
        return soft, hard

    @staticmethod
    def snapshot() -> Dict[str, Any]:
        """Read-only view of the claimed jobs, grouped by type and domain.

        This does not change any claim. It shows which job type holds each
        running thread, so the thread use can be seen before and after caps.
        """
        with _lock:
            by_type: Dict[str, int] = {}
            domains: Dict[str, int] = {}
            for claim in _queue.values():
                name = claim.type.name if claim.type is not None else "UNKNOWN"
                by_type[name] = by_type.get(name, 0) + 1
                if claim.domain:
                    domains[claim.domain] = domains.get(claim.domain, 0) + 1
        return {
            "running": len(_queue),
            "by_type": dict(sorted(by_type.items())),
            "domains": dict(sorted(domains.items())),
            "caps": {job_type.name: cap for job_type, cap in JobRunner._job_caps().items()},
        }

    @staticmethod
    def _saturated_domains() -> set:
        """Domains already running as many jobs as their source allows.
        Caller must hold _lock."""
        counts: Dict[str, int] = {}
        for claim in _queue.values():
            if claim.domain:
                counts[claim.domain] = counts.get(claim.domain, 0) + 1
        saturated = set()
        for domain, count in counts.items():
            try:
                limit = ctx.sources.max_jobs(domain)
            except Exception:
                limit = 1
            if count >= max(1, limit):
                saturated.add(domain)
        return saturated

    @staticmethod
    def _fail_safe(job_id: str) -> None:
        """Best-effort mark a job failed when run_job raised unexpectedly."""
        try:
            with ctx.db.session() as sess:
                ctx.jobs._fail(sess, job_id, "Unexpected runner error")
                sess.commit()
        except Exception:
            logger.error(f"Failed to mark job {job_id} as failed", exc_info=True)

    @staticmethod
    def log_usage() -> None:
        """Write one log line with the live thread use. Read-only."""
        try:
            jobs = JobRunner.snapshot()
            requests = ctx.llm.in_flight()
        except Exception:
            logger.debug("Could not read the thread use", exc_info=True)
            return
        caps = jobs["caps"]
        by_type = " ".join(
            f"{name}={count}/{caps[name]}" if caps.get(name) else f"{name}={count}"
            for name, count in jobs["by_type"].items()
        )
        by_task = " ".join(
            f"{name}={count}" for name, count in requests["by_task"].items()
        )
        logger.info(
            "thread use: %d/%d jobs (%s) | requests %d peak %d (%s)",
            jobs["running"],
            max(1, ctx.config.crawler.runner_concurrency, ctx.llm.workers()),
            by_type or "none",
            requests["in_flight"],
            requests["peak"],
            by_task or "none",
        )

    @staticmethod
    def cancel(job_id: str, cancel_children: bool = True):
        # release from queue and set the signal
        with _lock:
            _release(job_id)

        # recursively cancel all children as well
        if cancel_children:
            for child_id in ctx.jobs.get_children_ids(job_id):
                JobRunner.cancel(child_id)

    @staticmethod
    def cancel_all():
        # release everything from the queue and set all signals
        with _lock:
            for claim in _queue.values():
                claim.signal.set()
            _queue.clear()

    @staticmethod
    def reset_stale(max_age: int) -> None:
        """Cancel only jobs whose claim has been held longer than max_age seconds.

        Recovers genuinely stuck jobs without aborting healthy in-flight ones.
        """
        cutoff = current_timestamp() - max_age * 1000
        with _lock:
            stale = [job_id for job_id, c in _queue.items() if c.started_at < cutoff]
        for job_id in stale:
            logger.warning(f"Resetting stale job [b]{job_id}[/b]")
            JobRunner.cancel(job_id)
