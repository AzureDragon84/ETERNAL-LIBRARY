from ....context import ctx
from ....enums import JobType
from ....services.llm import LLMError
from ....services.llm.translate import ChapterTooLarge
from ._base import BaseHandler, HandlerException, refresh_stale_scan


class ChapterTranslationHandler(BaseHandler):
    @staticmethod
    def can_activate(job) -> bool:
        return job.type == JobType.CHAPTER_TRANSLATION

    def run(self) -> None:
        chapter_id = self.job.extra.get("chapter_id")
        if not chapter_id:
            raise HandlerException("No chapter id")

        language = self.job.extra.get("language")
        if not language:
            raise HandlerException("No target language")

        chapter = ctx.chapters.get(chapter_id)
        if not chapter.is_available:
            raise HandlerException("No chapter content")

        if not self.job.is_running:
            self._set_running()

        try:
            result = ctx.translator.translate_chapter(
                chapter=chapter,
                target=language,
                signal=self.signal,
                allow_oversize_split=bool(self.job.extra.get("allow_oversize_split")),
                model=self.job.extra.get("model") or None,
                job_id=self.job.id,
            )
        except ChapterTooLarge as error:
            raise HandlerException(str(error)) from error
        except LLMError as error:
            # Quota, rate limits and provider outages are the reader's to react
            # to; a stack trace labelled "fault in the app" only hides why.
            raise HandlerException(str(error)) from error
        self._set_extra(parts=int(result.get("parts") or 0))
        # A batch parent rescans once, after its last child. A single chapter
        # job is its own translation job, so it rescans here.
        if not self.job.parent_job_id:
            refresh_stale_scan(self.job, [])
