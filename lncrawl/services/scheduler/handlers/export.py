from ....context import ctx
from ....enums import JobType
from ._base import BaseHandler, HandlerException


class ExportHandler(BaseHandler):
    """Build the range zip in a worker and register it as an artifact."""

    @staticmethod
    def can_activate(job) -> bool:
        return job.type == JobType.EXPORT

    def run(self) -> None:
        serials = list(self.job.extra.get("chapter_serials") or [])
        contents = list(self.job.extra.get("contents") or [])
        if not serials:
            raise HandlerException("No chapters selected for export")
        if not contents:
            raise HandlerException("No file types selected for export")

        # A replayed job is a new row; total is restored by the replay route.
        self._set_running()

        def _progress() -> None:
            self._increment()

        try:
            artifact = ctx.exports.build(
                user=self.user,
                job=self.job,
                novel_id=self.job.extra["novel_id"],
                serials=serials,
                contents=contents,
                summary_profiles=list(self.job.extra.get("summary_profiles") or []),
                language=self.job.extra.get("language"),
                ranges=self.job.extra.get("ranges") or "",
                signal=self.signal,
                on_progress=_progress,
            )
        except Exception as error:
            # The service's size/empty errors are meant for the reader, not as
            # an unexpected traceback. Everything else keeps the normal path.
            from ....services.exporter import ExportEmpty, ExportTooLarge

            if isinstance(error, (ExportEmpty, ExportTooLarge)):
                raise HandlerException(str(error)) from error
            raise

        self._set_extra(
            artifact_id=artifact.id,
            file_name=artifact.file_name,
            file_size=artifact.file_size,
        )
        # The last unit is the zip itself; publishing it before this increment
        # keeps a reader from seeing 100% with no download yet.
        self._increment()
