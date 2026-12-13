from ....context import ctx
from ....enums import JobType
from ._base import AbortedException, BatchHandler, HandlerException


class SummaryBatchHandler(BatchHandler):
    @staticmethod
    def can_activate(job) -> bool:
        return job.type == JobType.SUMMARY_BATCH

    def run(self) -> None:
        chapter_ids = list(self.job.extra.get("chapter_ids") or [])
        profiles = list(self.job.extra.get("profiles") or [])
        if not chapter_ids or not profiles:
            raise HandlerException("No chapters or profiles")

        language = self.job.extra.get("language")
        per_request = max(1, int(self.job.extra.get("chapters_per_request") or 1))
        redo = bool(self.job.extra.get("redo"))

        # Refuse once, at the parent, instead of failing every child on the same
        # missing translation.
        try:
            ctx.coverage.require(chapter_ids, language)
        except RuntimeError as error:
            raise HandlerException(str(error))

        added = set()
        if self.job.is_running:
            added = {
                self._key(job.extra.get("profile"), job.extra.get("chapter_ids") or [])
                for job in self.children
            }
        else:
            self._set_running()

        # Pack by reserved tokens, never splitting a chapter. The parent's
        # total is maintained by _create/_increment_up as children are added.
        budget = ctx.config.translator.request_token_budget
        planned = []
        for profile in profiles:
            for group in ctx.summarizer.plan_groups(
                chapter_ids,
                profile,
                language,
                max_per_group=per_request,
                budget=budget,
            ):
                planned.append((profile, group))

        for profile, group in planned:
            if self._key(profile, group) in added:
                continue
            if self.signal.is_set():
                raise AbortedException()
            ctx.jobs.summarize_group(
                self.user,
                group,
                profile,
                language,
                parent_id=self.job.id,
                redo=redo,
                chapters_per_request=len(group),
                model=self.job.extra.get("model") or None,
            )

    @staticmethod
    def _key(profile, chapter_ids) -> str:
        return f"{profile}|" + ",".join(sorted(chapter_ids))
