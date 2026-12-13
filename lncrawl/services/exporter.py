"""Range-based multi-file export.

The export builder reuses the stored chapter/translation text and the
summarizer's Markdown entries. It writes one zip to a temporary directory, then
registers the finished file as an `Artifact`, so the existing job cards and
token-gated `/static` downloads work unchanged.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import shutil
from threading import Event
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple
import zipfile

import sqlmodel as sq

from ..context import ctx
from ..dao import Artifact, Chapter, Narration, OutputFormat, User, UserRole
from ..exceptions import AbortedException, ServerErrors
from ..utils.file_tools import safe_filename
from ..utils.html_tools import extract_text
from .coverage import find_translation, language_codes, resolve_language

# A range may name any serial, so cap the expansion before allocating it.
MAX_CHAPTERS = 5000
MAX_EXPORT_BYTES = 2 * 1024**3
MAX_BUILT_ARTIFACTS = 50

CONTENTS = (
    "original",
    "translation",
    "summaries",
    "audio",
    "captions",
    "artifacts",
)
_LANGUAGE_CONTENTS = {"translation", "summaries", "audio", "captions"}
_RANGE_PART = re.compile(r"^\s*(\d+)\s*(?:[-\u2013\u2014]\s*(\d+)\s*)?$")


class ExportTooLarge(RuntimeError):
    """The requested files exceed the export size cap."""


class ExportEmpty(RuntimeError):
    """Nothing selected had a stored file to export."""


def _invalid(message: str):
    return ServerErrors.invalid_request.with_extra(message)


def _component(value: Any, fallback: str) -> str:
    """One safe archive path segment: no separators, dots-only or controls."""
    text = re.sub(r"[^A-Za-z0-9._ -]+", "-", str(value or "")).strip(" .-_")
    returned = text[:80].strip(" .-_")
    if not returned or returned in {".", ".."}:
        return fallback
    return returned


class ExportService:
    # ------------------------------------------------------------------
    #                          Job preparation
    # ------------------------------------------------------------------
    def parse_ranges(self, value: str) -> List[int]:
        """Expand ``1-50, 75, 80-90`` into unique, sorted serials."""
        parts = [part.strip() for part in re.split(r"[,;\n]+", value or "") if part.strip()]
        if not parts:
            raise _invalid("Enter at least one chapter range, e.g. 1-50, 75, 80-90.")

        serials: Set[int] = set()
        for part in parts:
            match = _RANGE_PART.match(part)
            if not match:
                raise _invalid(f"Could not read the chapter range '{part}'.")
            start = int(match.group(1))
            end = int(match.group(2) or start)
            if start < 1 or end < start:
                raise _invalid(f"Chapter range '{part}' must count forward from 1.")
            if end - start + 1 > MAX_CHAPTERS:
                raise _invalid(f"Each range may cover at most {MAX_CHAPTERS} chapters.")
            serials.update(range(start, end + 1))
            if len(serials) > MAX_CHAPTERS:
                raise _invalid(f"A single export may cover at most {MAX_CHAPTERS} chapters.")

        return sorted(serials)

    def resolve_serials(self, novel_id: str, ranges: str) -> List[int]:
        """Parse ranges and check every serial against the novel's TOC."""
        novel = ctx.novels.get(novel_id)
        serials = self.parse_ranges(ranges)
        toc = {chapter.serial for chapter in ctx.chapters.list_toc(novel.id)}
        if not toc:
            raise _invalid("This novel has no table of contents to export.")
        missing = [serial for serial in serials if serial not in toc]
        if missing:
            shown = ", ".join(str(serial) for serial in missing[:8])
            more = f" (+{len(missing) - 8} more)" if len(missing) > 8 else ""
            raise _invalid(f"Chapters {shown}{more} are not in this novel's table of contents.")
        return serials

    def summary_profiles(
        self,
        contents: Sequence[str],
        requested: Sequence[str],
    ) -> List[str]:
        """Resolve summary profiles before the job is queued, not at run time."""
        if "summaries" not in contents:
            return []
        available = [profile.name for profile in ctx.summarizer.profiles()]
        chosen = list(dict.fromkeys(name for name in requested if name))
        if chosen:
            unknown = [name for name in chosen if name not in available]
            if unknown:
                raise _invalid(f"Unknown summary profile: {', '.join(unknown)}")
            return chosen
        if not available:
            raise _invalid("No summary profiles are configured.")
        return available

    # ------------------------------------------------------------------
    #                            Build zip
    # ------------------------------------------------------------------
    def build(
        self,
        *,
        user: User,
        job,
        novel_id: str,
        serials: Sequence[int],
        contents: Sequence[str],
        summary_profiles: Sequence[str],
        language: Optional[str] = None,
        ranges: str = "",
        signal: Optional[Event] = None,
        on_progress: Optional[Callable[[], None]] = None,
    ) -> Artifact:
        signal = signal or Event()
        selected_contents = [item for item in CONTENTS if item in set(contents)]
        if not selected_contents:
            raise ExportEmpty("Select at least one file type to export.")

        novel = ctx.novels.get(novel_id)
        target = resolve_language(language)
        codes = language_codes(target)
        ordered_serials = sorted({int(serial) for serial in serials})
        if not ordered_serials:
            raise ExportEmpty("Select at least one chapter to export.")

        chapters = {chapter.serial: chapter for chapter in ctx.chapters.list(novel_id=novel.id)}
        selected = [chapters[serial] for serial in ordered_serials if serial in chapters]
        if not selected:
            raise ExportEmpty("The selected chapters are no longer in this novel.")

        use_language = bool(_LANGUAGE_CONTENTS.intersection(selected_contents))
        artifact = Artifact(
            novel_id=novel.id,
            job_id=job.id,
            user_id=user.id,
            language=target if use_language else None,
            format=OutputFormat.zip,
            file_name="",
        )
        stem = safe_filename(novel.title)[:180].strip() or "novel"
        artifact.file_name = f"{stem.title()}.Export.{artifact.id}.zip"

        # Load summary and narration rows once; the chapter loop then stays
        # cheap and progress is reported per selected chapter.
        summary_data: Dict[Tuple[str, int], Tuple[str, str]] = {}
        if "summaries" in selected_contents:
            for profile in summary_profiles:
                for serial, title, body in ctx.summarizer.export_entries(
                    novel.id,
                    profile,
                    target,
                    ordered_serials,
                ):
                    summary_data[(profile, serial)] = (title, body)

        audio_data: Dict[int, List[Tuple[str, Artifact]]] = {}
        caption_data: Dict[int, List[Tuple[str, Artifact]]] = {}
        if "audio" in selected_contents or "captions" in selected_contents:
            audio_data, caption_data = self._narration_files(
                novel.id,
                ordered_serials,
                codes,
                include_audio="audio" in selected_contents,
                include_captions="captions" in selected_contents,
            )

        built_artifacts = (
            self._built_artifacts(novel.id, user) if "artifacts" in selected_contents else []
        )
        # Keep every entry under one sanitized folder so extracting a zip does
        # not scatter chapters into the reader's current directory.
        folder = safe_filename(novel.title)[:120].strip(" .") or "novel"
        working_dir = ctx.config.app.app_dir / "tmp" / f"export-{artifact.id}"
        tmp_file = working_dir / "export.zip"
        output_file = ctx.files.resolve(artifact.output_file)
        moved = False
        files: List[Dict[str, Any]] = []
        missing: List[str] = []
        written = 0
        total_bytes = 0

        try:
            shutil.rmtree(working_dir, True)
            working_dir.mkdir(parents=True)

            with zipfile.ZipFile(
                tmp_file,
                "w",
                zipfile.ZIP_DEFLATED,
                allowZip64=True,
            ) as archive:

                def add(
                    path: str,
                    data: bytes,
                    kind: str,
                    serial: Optional[int] = None,
                ) -> None:
                    nonlocal written, total_bytes
                    if signal.is_set():
                        raise AbortedException()
                    total_bytes += len(data)
                    if total_bytes > MAX_EXPORT_BYTES:
                        raise ExportTooLarge(
                            "This export is larger than the 2 GiB cap. "
                            "Narrow the chapter range or select fewer file types."
                        )
                    archive_path = f"{folder}/{path}"
                    archive.writestr(archive_path, data)
                    files.append(
                        {
                            "path": archive_path,
                            "bytes": len(data),
                            "kind": kind,
                            **({"serial": serial} if serial is not None else {}),
                        }
                    )
                    written += 1

                for chapter in selected:
                    serial = chapter.serial
                    if "original" in selected_contents:
                        body = self._chapter_text(chapter, None)
                        if body:
                            add(
                                f"chapters/{serial:04d}.txt",
                                f"{chapter.title}\n\n{body}\n".encode("utf-8"),
                                "original",
                                serial,
                            )
                        else:
                            missing.append(f"original: chapter {serial} has no stored text")

                    if "translation" in selected_contents:
                        translation = find_translation(chapter, target)
                        translated = self._chapter_text(chapter, target)
                        if translation is not None and translated:
                            title = translation.chapter_title or chapter.title
                            add(
                                f"translations/{_component(target, 'en')}/{serial:04d}.txt",
                                f"{title}\n\n{translated}\n".encode("utf-8"),
                                "translation",
                                serial,
                            )
                        else:
                            missing.append(
                                f"translation: chapter {serial} is not translated to {target}"
                            )

                    if "summaries" in selected_contents:
                        for profile in summary_profiles:
                            summary = summary_data.get((profile, serial))
                            if not summary:
                                continue
                            title, body = summary
                            add(
                                f"summaries/{_component(profile, 'summary')}/{serial:04d}.md",
                                f"# {title}\n\n{body}\n".encode("utf-8"),
                                "summary",
                                serial,
                            )

                    if "audio" in selected_contents:
                        for path, item in audio_data.get(serial, []):
                            try:
                                add(path, ctx.files.load(item.output_file), "audio", serial)
                            except Exception:
                                missing.append(f"audio: chapter {serial} is unavailable")

                    if "captions" in selected_contents:
                        for path, item in caption_data.get(serial, []):
                            try:
                                add(path, ctx.files.load(item.output_file), "caption", serial)
                            except Exception:
                                missing.append(f"caption: chapter {serial} is unavailable")

                    if on_progress is not None:
                        on_progress()

                for built in built_artifacts:
                    if signal.is_set():
                        raise AbortedException()
                    try:
                        data = ctx.files.load(built.output_file)
                    except Exception:
                        missing.append(f"artifact: {built.file_name} is unavailable")
                        continue
                    add(
                        f"artifacts/{safe_filename(built.file_name)}",
                        data,
                        "artifact",
                    )

                if written == 0:
                    raise ExportEmpty(
                        "None of the selected chapters or file types had a stored file to export."
                    )

                manifest = {
                    "format": "lncrawl-export/1",
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "novel": {
                        "id": novel.id,
                        "title": novel.title,
                        "authors": novel.authors,
                        "url": novel.url,
                        "language": novel.language,
                    },
                    "ranges": ranges,
                    "chapter_serials": [chapter.serial for chapter in selected],
                    "chapters": [
                        {
                            "serial": chapter.serial,
                            "title": chapter.title,
                            "volume_id": chapter.volume_id,
                        }
                        for chapter in selected
                    ],
                    "contents": selected_contents,
                    "language": target if use_language else None,
                    "summary_profiles": list(summary_profiles),
                    "files": files,
                    "missing": missing,
                }
                add(
                    "manifest.json",
                    json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"),
                    "manifest",
                )
                add(
                    "README.txt",
                    self._readme(
                        novel,
                        ranges,
                        selected,
                        selected_contents,
                        target,
                        summary_profiles,
                        files,
                        missing,
                    ).encode("utf-8"),
                    "readme",
                )

            size = tmp_file.stat().st_size
            if size > MAX_EXPORT_BYTES:
                raise ExportTooLarge(
                    "This export is larger than the 2 GiB cap. Narrow the chapter range."
                )
            artifact.file_size = size
            output_file.parent.mkdir(parents=True, exist_ok=True)
            output_file.unlink(True)
            shutil.move(str(tmp_file), str(output_file))
            moved = True

            try:
                with ctx.db.session() as sess:
                    sess.add(artifact)
                    sess.commit()
                    sess.refresh(artifact)
            except Exception:
                output_file.unlink(True)
                raise
            return artifact
        finally:
            shutil.rmtree(working_dir, True)
            if moved and not artifact.is_available:
                output_file.unlink(True)

    # ------------------------------------------------------------------
    #                            Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _chapter_text(chapter: Chapter, language: Optional[str]) -> str:
        if language:
            translation = find_translation(chapter, language)
            if translation is None or not translation.is_available:
                return ""
            return extract_text(ctx.files.load_text(translation.content_file)).strip()
        if not chapter.is_available:
            return ""
        return extract_text(ctx.files.load_text(chapter.content_file)).strip()

    def _narration_files(
        self,
        novel_id: str,
        serials: Sequence[int],
        codes: Sequence[str],
        *,
        include_audio: bool,
        include_captions: bool,
    ) -> Tuple[Dict[int, List[Tuple[str, Artifact]]], Dict[int, List[Tuple[str, Artifact]]]]:
        with ctx.db.session() as sess:
            rows = list(
                sess.exec(
                    sq.select(Narration)
                    .where(
                        Narration.novel_id == novel_id,
                        sq.col(Narration.chapter_serial).in_(list(serials)),
                        sq.col(Narration.language).in_(list(codes)),
                    )
                    .order_by(sq.desc(Narration.updated_at))
                ).all()
            )
            ids = {
                artifact_id
                for row in rows
                for artifact_id in (row.audio_artifact_id, row.srt_artifact_id)
                if artifact_id
            }
            artifacts = (
                {
                    artifact.id: artifact
                    for artifact in sess.exec(
                        sq.select(Artifact).where(sq.col(Artifact.id).in_(list(ids)))
                    ).all()
                }
                if ids
                else {}
            )

        audio: Dict[int, List[Tuple[str, Artifact]]] = {}
        captions: Dict[int, List[Tuple[str, Artifact]]] = {}
        seen_audio: Set[str] = set()
        seen_captions: Set[str] = set()
        for row in rows:
            source_dir = "full" if row.source != "summary" else _component(row.profile, "summary")
            audio_path = f"audio/{source_dir}/{row.chapter_serial:04d}.mp3"
            caption_path = f"captions/{source_dir}/{row.chapter_serial:04d}.srt"
            audio_artifact = artifacts.get(row.audio_artifact_id or "")
            caption_artifact = artifacts.get(row.srt_artifact_id or "")
            if include_audio and audio_path not in seen_audio and audio_artifact:
                if audio_artifact.is_available:
                    audio.setdefault(row.chapter_serial, []).append((audio_path, audio_artifact))
                    seen_audio.add(audio_path)
            if include_captions and caption_path not in seen_captions and caption_artifact:
                if caption_artifact.is_available:
                    captions.setdefault(row.chapter_serial, []).append(
                        (caption_path, caption_artifact)
                    )
                    seen_captions.add(caption_path)
        return audio, captions

    @staticmethod
    def _built_artifacts(novel_id: str, user: User) -> List[Artifact]:
        formats = [OutputFormat.epub, OutputFormat.text, OutputFormat.json]
        with ctx.db.session() as sess:
            stmt = (
                sq.select(Artifact)
                .where(
                    Artifact.novel_id == novel_id,
                    sq.col(Artifact.format).in_(formats),
                )
                .order_by(sq.desc(Artifact.updated_at))
            )
            # Built downloads are private to their owner; an export must not
            # become a way around the token check on `/static`.
            if user.role != UserRole.ADMIN:
                stmt = stmt.where(Artifact.user_id == user.id)
            rows = list(sess.exec(stmt).all())
        found: List[Artifact] = []
        seen: Set[Tuple[Any, Any, Any]] = set()
        for artifact in rows:
            key = (artifact.format, artifact.language, artifact.volume)
            if key in seen:
                continue
            seen.add(key)
            if artifact.is_available:
                found.append(artifact)
            if len(found) >= MAX_BUILT_ARTIFACTS:
                break
        return found

    @staticmethod
    def _readme(
        novel,
        ranges: str,
        chapters: Sequence[Chapter],
        contents: Sequence[str],
        language: str,
        summary_profiles: Sequence[str],
        files: Sequence[Dict[str, Any]],
        missing: Sequence[str],
    ) -> str:
        lines = [
            f"{novel.title}",
            "=" * len(novel.title),
            "",
            f"Authors: {novel.authors or 'Unknown'}",
            f"Source: {novel.url}",
            f"Generated: {datetime.now(timezone.utc).isoformat()}",
            f"Ranges: {ranges}",
            f"Chapters: {chapters[0].serial}-{chapters[-1].serial} ({len(chapters)} selected)",
            f"Contents: {', '.join(contents)}",
        ]
        if set(contents).intersection(_LANGUAGE_CONTENTS):
            lines.append(f"Target language: {language}")
        if summary_profiles:
            lines.append(f"Summary profiles: {', '.join(summary_profiles)}")
        lines.extend(
            [
                "",
                "Layout",
                "------",
                "chapters/           original chapter text",
                "translations/<lang>/ translated chapter text",
                "summaries/<profile>/ stored summaries",
                "audio/<source>/     narration MP3 files",
                "captions/<source>/  SRT captions",
                "artifacts/          built EPUB/TXT/JSON files",
                "manifest.json       machine-readable file list",
            ]
        )
        lines.extend(["", f"Files: {len(files)}"])
        if missing:
            lines.extend(["", f"Missing ({len(missing)}):"])
            lines.extend(f"- {item}" for item in missing[:100])
            if len(missing) > 100:
                lines.append(f"- ... and {len(missing) - 100} more")
        return "\n".join(lines) + "\n"
