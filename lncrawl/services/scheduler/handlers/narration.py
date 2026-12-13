import re

import sqlmodel as sq

from ....context import ctx
from ....dao import Artifact, Narration, OutputFormat
from ....enums import JobType
from ._base import BaseHandler, HandlerException

_SAFE = re.compile(r"[^A-Za-z0-9 ._-]+")


class NarrationHandler(BaseHandler):
    @staticmethod
    def can_activate(job) -> bool:
        return job.type == JobType.NARRATION

    def run(self) -> None:
        chapter_id = self.job.extra.get("chapter_id")
        if not chapter_id:
            raise HandlerException("No chapter id")

        chapter = ctx.chapters.get(chapter_id)
        source = self.job.extra.get("source") or "full"
        profile = self.job.extra.get("profile") or ""
        language = self.job.extra.get("language")

        if not self.job.is_running:
            self._set_running()

        if source != "summary":
            try:
                ctx.coverage.require([chapter_id], language)
            except RuntimeError as error:
                raise HandlerException(str(error))

        payload = ctx.narrator.text_for(chapter, source=source, profile=profile, language=language)
        result = ctx.narrator.render(
            payload["text"],
            voice=self.job.extra.get("voice") or None,
            system_voice=self.job.extra.get("system_voice"),
            rate=self.job.extra.get("rate") or None,
            pitch=self.job.extra.get("pitch") or None,
            signal=self.signal,
        )

        base = self._base_name(chapter, source, profile, self.job.extra.get("voice"))
        mp3 = self._artifact(
            chapter, OutputFormat.mp3, f"{base}.mp3", result.mp3, payload["language"]
        )
        srt = self._artifact(
            chapter,
            OutputFormat.srt,
            f"{base}.srt",
            result.srt.encode("utf-8"),
            payload["language"],
        )
        narration = self._persist(
            chapter,
            source=source,
            profile=profile,
            language=payload["language"],
            result=result,
            mp3=mp3,
            srt=srt,
            word_count=len(payload["text"].split()),
        )
        self._set_extra(
            artifact_id=mp3.id,
            srt_artifact_id=srt.id,
            narration_id=narration.id,
            duration=int(round(result.duration)),
            cues=result.cues,
            source=source,
            profile=profile,
        )

    # ------------------------------------------------------------------ #
    def _artifact(self, chapter, fmt, file_name, data: bytes, language: str) -> Artifact:
        artifact = Artifact(
            novel_id=chapter.novel_id,
            job_id=self.job.id,
            user_id=self.user.id,
            language=language or None,
            format=fmt,
            file_name=file_name,
            file_size=len(data),
        )
        ctx.files.save(artifact.output_file, data)
        with ctx.db.session() as sess:
            sess.add(artifact)
            sess.commit()
            sess.refresh(artifact)
        return artifact

    def _persist(
        self, chapter, *, source, profile, language, result, mp3, srt, word_count=0
    ) -> Narration:
        voice = self.job.extra.get("voice") or ctx.config.translator.narration_voice
        system_voice = (
            self.job.extra.get("system_voice")
            if self.job.extra.get("system_voice") is not None
            else ctx.config.translator.narration_system_voice
        )
        with ctx.db.session() as sess:
            row = sess.exec(
                sq.select(Narration)
                .where(Narration.chapter_id == chapter.id)
                .where(Narration.source == source)
                .where(Narration.profile == profile)
                .where(Narration.language == (language or ""))
                .where(Narration.voice == voice)
                .limit(1)
            ).first()
            old_artifacts = []
            if row is None:
                row = Narration(
                    novel_id=chapter.novel_id,
                    chapter_id=chapter.id,
                    chapter_serial=chapter.serial,
                    source=source,
                    profile=profile,
                    language=language or "",
                    voice=voice,
                )
                sess.add(row)
            else:
                old_artifacts = [
                    item for item in (row.audio_artifact_id, row.srt_artifact_id) if item
                ]
            row.system_voice = system_voice or ""
            row.rate = self.job.extra.get("rate") or ctx.config.translator.narration_rate
            row.pitch = self.job.extra.get("pitch") or ctx.config.translator.narration_pitch
            row.duration = int(round(result.duration))
            row.audio_artifact_id = mp3.id
            row.srt_artifact_id = srt.id
            row.extra = {
                "cues": result.cues,
                "requests": result.requests,
                "word_count": word_count,
            }
            sess.commit()
            sess.refresh(row)

            # Re-narrating the same source/voice reuses the file name. The new
            # artifact has already been written, so deleting the old path would
            # delete the file that was just saved; only remove paths the new
            # render does not own.
            new_paths = {ctx.files.resolve(item.output_file) for item in (mp3, srt)}
            for artifact_id in set(old_artifacts) - {mp3.id, srt.id}:
                old = sess.get(Artifact, artifact_id)
                if old is None:
                    continue
                path = ctx.files.resolve(old.output_file)
                if path not in new_paths:
                    path.unlink(True)
                sess.delete(old)
            sess.commit()
        return row

    @staticmethod
    def _base_name(chapter, source: str, profile: str, voice) -> str:
        label = "full" if source == "full" else f"summary {profile}".strip()
        voice = voice or ctx.config.translator.narration_voice
        raw = f"Chapter {chapter.serial:04d} - {label} ({voice})"
        return _SAFE.sub("_", raw).strip()[:120]
