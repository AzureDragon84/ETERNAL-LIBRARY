from ....context import ctx
from ....enums import JobType
from ._base import AbortedException, BatchHandler, HandlerException


class NarrationBatchHandler(BatchHandler):
    @staticmethod
    def can_activate(job) -> bool:
        return job.type == JobType.NARRATION_BATCH

    def run(self) -> None:
        chapter_ids = list(self.job.extra.get("chapter_ids") or [])
        sources = list(self.job.extra.get("sources") or ["full"])
        profiles = list(self.job.extra.get("profiles") or [])
        if not chapter_ids:
            raise HandlerException("No chapters to narrate")

        if "full" in sources:
            try:
                ctx.coverage.require(chapter_ids, self.job.extra.get("language"))
            except RuntimeError as error:
                raise HandlerException(str(error))

        added = set()
        if self.job.is_running:
            added = {
                self._key(
                    job.extra.get("chapter_id"), job.extra.get("source"), job.extra.get("profile")
                )
                for job in self.children
            }
        else:
            self._set_running()

        options = {
            "language": self.job.extra.get("language"),
            "voice": self.job.extra.get("voice"),
            "system_voice": self.job.extra.get("system_voice"),
            "rate": self.job.extra.get("rate"),
            "pitch": self.job.extra.get("pitch"),
        }

        for chapter_id in chapter_ids:
            for source in sources:
                if source == "summary":
                    if not profiles:
                        raise HandlerException("No summary profiles selected")
                    for profile in profiles:
                        if self._key(chapter_id, source, profile) in added:
                            continue
                        if self.signal.is_set():
                            raise AbortedException()
                        ctx.jobs.narrate_chapter(
                            self.user,
                            chapter_id,
                            source=source,
                            profile=profile,
                            parent_id=self.job.id,
                            **options,
                        )
                else:
                    if self._key(chapter_id, "full", "") in added:
                        continue
                    if self.signal.is_set():
                        raise AbortedException()
                    ctx.jobs.narrate_chapter(
                        self.user,
                        chapter_id,
                        source="full",
                        profile="",
                        parent_id=self.job.id,
                        **options,
                    )

    @staticmethod
    def _key(chapter_id, source, profile) -> str:
        return f"{chapter_id}|{source}|{profile or ''}"
