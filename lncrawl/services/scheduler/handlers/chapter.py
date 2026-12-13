from ....context import ctx
from ....enums import JobType
from ._base import BatchHandler, HandlerException


class ChapterHandler(BatchHandler):
    @staticmethod
    def can_activate(job) -> bool:
        return job.type == JobType.CHAPTER

    def run(self) -> None:
        chapter_id = self.job.extra.get("chapter_id")
        if not chapter_id:
            raise HandlerException("No chapter id")

        if not self.job.is_running:
            self._set_running()

        chapter = ctx.crawler.fetch_chapter(
            self.user.id,
            chapter_id,
            self.signal,
            refresh=(not self.job.parent_job_id),
        )
        if not chapter.is_available:
            raise HandlerException("Failed to fetch contents")
