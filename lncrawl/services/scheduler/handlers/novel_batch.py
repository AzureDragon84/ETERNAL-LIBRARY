from ....context import ctx
from ....enums import JobType
from ._base import AbortedException, BatchHandler


class NovelBatchHandler(BatchHandler):
    @staticmethod
    def can_activate(job) -> bool:
        return job.type == JobType.NOVEL_BATCH or job.type == JobType.FULL_NOVEL_BATCH

    def run(self) -> None:
        urls = self.job.extra.get("urls")
        if not urls:
            return

        added_urls = set()
        if self.job.is_running:
            added_urls = set([job.extra.get("url") for job in self.children])
        else:
            self._set_running()

        skipped = dict(self.job.extra.get("skipped_urls") or {})

        for url in urls:
            if url in added_urls or url in skipped:
                continue

            if self.signal.is_set():
                raise AbortedException()

            try:
                ctx.jobs.fetch_novel(
                    self.user,
                    url,
                    parent_id=self.job.id,
                    full=self.job.type == JobType.FULL_NOVEL_BATCH,
                )
            except AbortedException:
                raise
            except Exception as error:
                # One unsupported or malformed link must not fail the whole batch:
                # record it and keep creating the other children.
                reason = getattr(error, "detail", None) or str(error)
                extra = getattr(error, "extra", None)
                if extra:
                    reason = f"{reason}: {extra}"
                skipped[url] = reason or error.__class__.__name__
                ctx.logger.warn(
                    f"[yellow]Skipping {url}[/yellow] [b]{self.job.id}[/b] | {skipped[url]}"
                )

        if skipped != dict(self.job.extra.get("skipped_urls") or {}):
            self._set_extra(skipped_urls=skipped)
