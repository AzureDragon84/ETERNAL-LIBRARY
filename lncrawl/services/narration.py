"""Chapter narration (chapter_tts_colab notebook).

edge-tts returns audio plus WordBoundary events; subtitles are aligned to the
*source* text, so spoken words that the service normalizes (numbers, names) do
not leak into the SRT. MP3 chunks concatenate as-is (same codec/bitrate).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import re
import string
import textwrap
from typing import Any, Dict, List, Optional, Sequence, Tuple

import sqlmodel as sq

from ..context import ctx
from ..dao import Chapter, Narration
from ..exceptions import AbortedException
from .coverage import language_codes, read_source, resolve_language

logger = logging.getLogger(__name__)

CHAPTER_RE = re.compile(
    r"^#{1,6}\s*Chapter\s+\d+\s*[:\\-–—.]?\s*(.*)$", re.IGNORECASE | re.MULTILINE
)
CJK_RE = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")

SENT_SPLIT = re.compile(r'(?:(?<=[.!?…])|(?<=[.!?…]["”’\')\]]))\s+(?=["“‘\'(\[A-Z0-9])')
STRIP = string.punctuation + "’‘“”—–…"
TAIL = set(".,!?;:…\"”’')]—–-")

# Edge MP3s are 48 kbps constant bitrate.
_BYTES_PER_SECOND = 48000 / 8


@dataclass
class NarrationResult:
    mp3: bytes
    srt: str
    duration: float
    cues: int
    requests: int


# --------------------------------------------------------------------------- text
def clean_text(text: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*([-*_]\s*){3,}$", "", text, flags=re.MULTILINE)
    text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
    text = re.sub(r"(\*|_)(.*?)\1", r"\2", text)
    text = text.replace("`", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_segments(text: str, system_voice: Optional[str]) -> List[Tuple[str, str]]:
    """[('narr'|'sys', text)], merging consecutive blocks of the same kind."""
    segments: List[Tuple[str, str]] = []
    for part in re.split(r"(\[[^\]]*\]|【[^】]*】)", text):
        if not part.strip():
            continue
        bracketed = (part.startswith("[") and part.endswith("]")) or (
            part.startswith("【") and part.endswith("】")
        )
        body = part[1:-1].strip() if bracketed else part.strip()
        kind = "sys" if (bracketed and system_voice) else "narr"
        # Consecutive bracketed terms leave the punctuation between them as its
        # own segment (", "); edge-tts sends no audio for punctuation-only text,
        # which would fail the whole chapter. Nothing is lost by skipping it.
        if not body or not any(char.isalnum() for char in body):
            continue
        if segments and segments[-1][0] == kind:
            segments[-1] = (kind, segments[-1][1] + "\n\n" + body)
        else:
            segments.append((kind, body))
    return segments


def chunk_text(text: str, limit: int) -> List[str]:
    units: List[str] = []
    for paragraph in (item.strip() for item in re.split(r"\n+", text)):
        if not paragraph:
            continue
        if len(paragraph) <= limit:
            units.append(paragraph)
        else:
            units.extend(item.strip() for item in SENT_SPLIT.split(paragraph) if item.strip())
    chunks: List[str] = []
    current = ""
    for unit in units:
        if current and len(current) + len(unit) + 1 > limit:
            chunks.append(current)
            current = unit
        else:
            current = f"{current}\n{unit}" if current else unit
    if current:
        chunks.append(current)
    if (
        len(chunks) > 1
        and len(chunks[-1]) < 150
        and len(chunks[-2]) + len(chunks[-1]) < limit * 1.3
    ):
        last = chunks.pop()
        chunks[-1] += "\n" + last
    return chunks


# --------------------------------------------------------------------------- subtitles
def attach_tail(src: str, pos: int) -> int:
    while pos < len(src) and src[pos] in TAIL:
        pos += 1
    return pos


def align_words(src: str, words: Sequence[Tuple[float, float, str, str]]):
    low, cursor, out = src.lower(), 0, []
    for t0, t1, word, _ in words:
        word = word.strip()
        for candidate in (word, word.strip(STRIP)):
            if not candidate:
                continue
            index = low.find(candidate.lower(), cursor)
            if index != -1 and index - cursor <= 80:
                out.append((index, index + len(candidate), t0, t1))
                cursor = index + len(candidate)
                break
    return out


def cues_from_words(
    src: str,
    words,
    *,
    max_chars: int,
    soft_min: int,
    max_seconds: float,
):
    cues, start_char, cue_t0, count = [], 0, None, 0
    prev_end, prev_t1 = 0, 0.0
    for index, (char_start, char_end, t0, t1) in enumerate(words):
        last = index == len(words) - 1
        end_char = len(src) if last else attach_tail(src, char_end)
        ends_sentence = any(c in src[char_end:end_char] for c in ".!?…")
        slack = 14 if ends_sentence else 0
        if count and (
            (end_char - start_char) > max_chars + slack
            or (t1 - cue_t0) > max_seconds + (1.5 if ends_sentence else 0)
        ):
            cues.append((" ".join(src[start_char:prev_end].split()), cue_t0, prev_t1))
            start_char, cue_t0, count = prev_end, None, 0
        if cue_t0 is None:
            cue_t0 = t0
        count += 1
        prev_end, prev_t1 = end_char, t1
        tail = src[char_end:end_char]
        length = end_char - start_char
        gap = (words[index + 1][2] - t1) if not last else 0
        if (
            last
            or any(c in tail for c in ".!?…")
            or (any(c in tail for c in ",;:—–") and length >= soft_min)
            or (gap > 0.7 and length >= 15)
        ):
            cues.append((" ".join(src[start_char:end_char].split()), cue_t0, t1))
            start_char, cue_t0, count = end_char, None, 0
    return cues


def split_pieces(text: str, max_chars: int) -> List[str]:
    out: List[str] = []
    for sentence in SENT_SPLIT.split(" ".join(text.split())):
        while len(sentence) > max_chars:
            cut = max(sentence.rfind(c, 0, max_chars) for c in (", ", "; ", ": "))
            if cut < max_chars * 0.4:
                cut = sentence.rfind(" ", 0, max_chars)
            if cut <= 0:
                break
            out.append(sentence[: cut + 1].strip())
            sentence = sentence[cut + 1 :].strip()
        if sentence:
            out.append(sentence)
    return out


def cues_proportional(text: str, t0: float, t1: float, max_chars: int):
    pieces = split_pieces(text, max_chars)
    total = sum(len(piece) for piece in pieces) or 1
    cursor, out = t0, []
    for piece in pieces:
        duration = (t1 - t0) * len(piece) / total
        out.append((piece, cursor, cursor + duration))
        cursor += duration
    return out


def build_cues(
    chunk: str,
    events,
    duration: float,
    *,
    max_chars: int,
    soft_min: int,
    max_seconds: float,
):
    words = [e for e in events if e[3] == "WordBoundary"]
    sentences = [e for e in events if e[3] == "SentenceBoundary"]
    if words:
        aligned = align_words(chunk, words)
        if aligned:
            return cues_from_words(
                chunk,
                aligned,
                max_chars=max_chars,
                soft_min=soft_min,
                max_seconds=max_seconds,
            )
    if sentences:
        out = []
        for t0, t1, text, _ in sentences:
            out += cues_proportional(text, t0, t1, max_chars)
        return out
    return cues_proportional(chunk, 0, duration, max_chars)


def fmt_time(value: float) -> str:
    ms = int(round(max(value, 0) * 1000))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"


def write_srt(
    cues,
    *,
    line_chars: int,
    fill_gaps: bool,
) -> str:
    cues = [(text, start, end) for text, start, end in cues if text.strip()]
    lines: List[str] = []
    for index, (text, start, end) in enumerate(cues):
        if index + 1 < len(cues):
            nxt = cues[index + 1][1]
            if fill_gaps and 0 <= nxt - end < 0.35:
                end = nxt
            end = min(end, nxt)
        end = max(end, start + 0.05)
        if line_chars and len(text) > line_chars:
            width = max(line_chars, -(-len(text) // 2) + 4)
            text = textwrap.fill(text, width)
        lines.append(f"{index + 1}\n{fmt_time(start)} --> {fmt_time(end)}\n{text}\n")
    return "\n".join(lines)


# --------------------------------------------------------------------------- TTS
def make_comm(chunk: str, voice: str, rate: str, pitch: str):
    import edge_tts

    try:
        return edge_tts.Communicate(chunk, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    except TypeError:
        return edge_tts.Communicate(chunk, voice, rate=rate, pitch=pitch)


def audio_seconds(data: bytes) -> float:
    try:
        # Optional: edge-tts reports no duration, so this only sharpens the
        # estimate and the byte-rate fallback stays when it is not installed.
        from importlib import import_module
        import io

        MP3 = import_module("mutagen.mp3").MP3

        return float(MP3(io.BytesIO(data)).info.length)
    except Exception:
        return len(data) / _BYTES_PER_SECOND


async def synth(
    chunk: str,
    voice: str,
    rate: str,
    pitch: str,
    semaphore: asyncio.Semaphore,
    retries: int,
) -> Tuple[bytes, List[Tuple[float, float, str, str]], float]:
    last: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            async with semaphore:
                communicate = make_comm(chunk, voice, rate, pitch)
                audio = bytearray()
                events: List[Tuple[float, float, str, str]] = []
                async for message in communicate.stream():
                    kind = message["type"]
                    if kind == "audio":
                        if "data" in message:
                            audio.extend(message["data"])
                    elif kind in ("WordBoundary", "SentenceBoundary"):
                        start = (message["offset"] if "offset" in message else 0) / 1e7
                        span = (message["duration"] if "duration" in message else 0) / 1e7
                        events.append(
                            (
                                start,
                                start + span,
                                message["text"] if "text" in message else "",
                                kind,
                            )
                        )
            if not audio:
                raise RuntimeError("No audio received")
            data = bytes(audio)
            return data, events, audio_seconds(data)
        except Exception as error:
            last = error
            await asyncio.sleep(2 * attempt)
    raise RuntimeError(f"TTS failed after {retries} attempts: {last}")


class NarrationService:
    # ------------------------------------------------------------------ #
    def text_for(
        self,
        chapter: Chapter,
        source: str = "full",
        profile: str = "",
        language: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Plain text to narrate: the chapter itself, or one of its summaries."""
        target = resolve_language(language)
        if source == "summary":
            from .summarizer import get_summary

            summary = None
            for code in language_codes(target):
                summary = get_summary(chapter.novel_id, chapter.serial, code, profile)
                if summary:
                    break
            if not summary or not summary.is_available:
                raise RuntimeError(
                    f"No {profile or 'summary'} summary in {target} for chapter {chapter.serial}"
                )
            text = ctx.files.load_text(summary.content_file)
            heading = ""
            lang = summary.language
        else:
            source_text = read_source(chapter, target)
            text = source_text["text"]
            title = source_text["title"]
            lang = source_text["language"]
            heading = (
                f"Chapter {chapter.serial}. {title}." if title else f"Chapter {chapter.serial}."
            )
        text = clean_text(text)
        if not text:
            raise RuntimeError(f"Chapter {chapter.serial} has no text to narrate")
        if heading:
            text = f"{heading}\n\n{text}"
        return {"text": text, "language": lang, "title": chapter.title}

    # ------------------------------------------------------------------ #
    async def _render(
        self,
        text: str,
        voice: str,
        system_voice: str,
        rate: str,
        pitch: str,
        signal=None,
    ) -> NarrationResult:
        try:
            import edge_tts  # noqa: F401
        except Exception as error:  # pragma: no cover - dependency check
            raise RuntimeError(
                "edge-tts is not installed. Install the package to generate audio."
            ) from error

        cfg = ctx.config.translator
        jobs: List[Tuple[str, str, str]] = []
        for kind, body in split_segments(text, system_voice or None):
            chosen = system_voice if kind == "sys" and system_voice else voice
            for chunk in chunk_text(clean_text(body), cfg.narration_chunk_chars):
                jobs.append((kind, chunk, chosen))

        if not jobs:
            raise RuntimeError("Nothing to narrate")

        semaphore = asyncio.Semaphore(max(1, cfg.narration_concurrency))
        results = await asyncio.gather(
            *(synth(chunk, chosen, rate, pitch, semaphore, 5) for _, chunk, chosen in jobs)
        )

        audio: List[bytes] = []
        cues: List[Tuple[str, float, float]] = []
        offset = 0.0
        for (kind, chunk, _), (data, events, duration) in zip(jobs, results):
            audio.append(data)
            local = [
                (text_, offset + max(0.0, start), offset + min(end, duration))
                for text_, start, end in build_cues(
                    chunk,
                    events,
                    duration,
                    max_chars=cfg.srt_max_chars,
                    soft_min=max(20, cfg.srt_max_chars // 2),
                    max_seconds=cfg.srt_max_seconds,
                )
            ]
            if kind == "sys" and cfg.srt_brackets_on_system and local:
                first_text, start, end = local[0]
                local[0] = ("[" + first_text, start, end)
                last_text, start, end = local[-1]
                local[-1] = (last_text + "]", start, end)
            cues += local
            offset += duration

        srt = write_srt(cues, line_chars=cfg.srt_line_chars, fill_gaps=cfg.srt_fill_gaps)
        return NarrationResult(
            mp3=b"".join(audio),
            srt=srt,
            duration=offset,
            cues=len(cues),
            requests=len(jobs),
        )

    def render(
        self,
        text: str,
        *,
        voice: Optional[str] = None,
        system_voice: Optional[str] = None,
        rate: Optional[str] = None,
        pitch: Optional[str] = None,
        signal=None,
    ) -> NarrationResult:
        cfg = ctx.config.translator
        if signal is not None and signal.is_set():
            raise AbortedException("Stopped before narration")
        result = asyncio.run(
            self._render(
                text,
                voice or cfg.narration_voice,
                system_voice if system_voice is not None else cfg.narration_system_voice,
                rate or cfg.narration_rate,
                pitch or cfg.narration_pitch,
                signal=signal,
            )
        )
        if signal is not None and signal.is_set():
            raise AbortedException("Stopped during narration")
        return result

    # ------------------------------------------------------------------ #
    def list_for_chapter(self, chapter: Chapter, language: Optional[str] = None) -> List[dict]:
        with ctx.db.session() as sess:
            stmt = sq.select(Narration).where(
                Narration.chapter_id == chapter.id,
            )
            if language:
                stmt = stmt.where(Narration.language == language)
            stmt = stmt.order_by(sq.asc(Narration.source), sq.asc(Narration.profile))
            rows = list(sess.exec(stmt).all())
        return [self.get_detail(row.id) for row in rows]

    def get_detail(self, narration_id: str) -> dict:
        with ctx.db.session() as sess:
            row = sess.get(Narration, narration_id)
        if row is None:
            raise RuntimeError(f"No narration with id {narration_id}")
        detail: Dict[str, Any] = {"narration": row, "audio": None, "srt": None}
        for key, artifact_id in (
            ("audio", row.audio_artifact_id),
            ("srt", row.srt_artifact_id),
        ):
            if not artifact_id:
                continue
            try:
                detail[key] = ctx.artifacts.get(artifact_id)
            except Exception:
                detail[key] = None
        return detail

    def close(self) -> None:
        pass


def apply_voice_defaults() -> Dict[str, str]:
    cfg = ctx.config.translator
    return {
        "voice": cfg.narration_voice,
        "system_voice": cfg.narration_system_voice,
        "rate": cfg.narration_rate,
        "pitch": cfg.narration_pitch,
    }
