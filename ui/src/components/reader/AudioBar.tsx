import { Play } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import type { ReaderNarrationEntry } from "@/api/reader";
import { audioKeyOf, srtToVtt, staticFileUrl } from "@/lib/reader";

const SPEEDS = ["0.75", "1", "1.25", "1.5"];

export function AudioBar({
  entries,
  selectedKey,
  onSelect,
  playRequest,
  onError,
}: {
  entries: ReaderNarrationEntry[];
  selectedKey: string;
  onSelect: (key: string) => void;
  playRequest: number;
  onError: (message: string) => void;
}) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const lastPlayRequest = useRef(0);
  const [speed, setSpeed] = useState("1");
  const [subtitleUrl, setSubtitleUrl] = useState<string | null>(null);

  const entry = entries.find((item) => audioKeyOf(item) === selectedKey) ?? null;
  const audioUrl = entry?.audio ? staticFileUrl(entry.audio.output_file) : null;
  const srtFile = entry?.srt?.output_file ?? null;

  useEffect(() => {
    setSubtitleUrl(null);
    if (!srtFile) return;
    let cancelled = false;
    let objectUrl: string | null = null;
    fetch(staticFileUrl(srtFile))
      .then((response) => (response.ok ? response.text() : ""))
      .then((text) => {
        if (cancelled || !text) return;
        objectUrl = URL.createObjectURL(
          new Blob([srtToVtt(text)], { type: "text/vtt" }),
        );
        setSubtitleUrl(objectUrl);
      })
      .catch(() => {
        // Subtitles are optional; keep playing the audio without them.
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [srtFile]);

  useEffect(() => {
    if (audioRef.current) audioRef.current.playbackRate = Number(speed) || 1;
  }, [speed, audioUrl]);

  const playAudio = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    void audio.play().catch((error: unknown) => {
      onError(error instanceof Error ? error.message : "Could not play this audio");
    });
  }, [onError]);

  useEffect(() => {
    if (playRequest === lastPlayRequest.current) return;
    lastPlayRequest.current = playRequest;
    if (!audioUrl) return;
    playAudio();
  }, [playRequest, audioUrl, playAudio]);

  const narration = entry?.narration;
  const label = narration
    ? `${narration.source === "summary" ? `Summary · ${narration.profile}` : "Full chapter"} · ${Math.round(
        (narration.duration || 0) / 60,
      )} min · ${narration.voice}`
    : "No audio yet — press Listen.";

  // Rendered inside the reader's side panel, not as a fixed bar: the article
  // and both rails keep their full height.
  return (
    <div className="space-y-1.5 rounded-md border border-line/70 bg-paper/70 p-2">
      {audioUrl ? (
        <>
          <audio
            key={audioUrl}
            ref={audioRef}
            controls
            preload="none"
            src={audioUrl}
            className="h-9 w-full"
          >
            {subtitleUrl ? (
              <track
                kind="subtitles"
                label="Subtitles"
                srcLang={narration?.language || "en"}
                src={subtitleUrl}
                default
              />
            ) : null}
          </audio>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={playAudio}
              className="inline-flex size-7 shrink-0 items-center justify-center rounded-md bg-ink text-paper-soft transition-colors hover:bg-rust-deep"
              aria-label="Play"
              title="Play"
            >
              <Play className="size-3.5" aria-hidden="true" />
            </button>
            <span className="min-w-0 flex-1 truncate text-[10px] text-ink-faint" title={label}>
              {label}
            </span>
          </div>
        </>
      ) : (
        <p className="text-[10px] leading-relaxed text-ink-faint">No audio yet — press Listen.</p>
      )}

      {entries.length ? (
        <label className="block text-[10px] uppercase tracking-wide text-ink-faint">
          Audio
          <select
            value={selectedKey}
            onChange={(event) => onSelect(event.target.value)}
            className="mt-1 h-8 w-full rounded-md border border-line bg-paper px-2 text-xs normal-case tracking-normal text-ink"
          >
            {entries.map((item) => (
              <option key={audioKeyOf(item)} value={audioKeyOf(item)}>
                {item.narration.source === "summary"
                  ? `Summary · ${item.narration.profile}`
                  : "Full chapter"}
              </option>
            ))}
          </select>
        </label>
      ) : null}

      {audioUrl ? (
        <label className="block text-[10px] uppercase tracking-wide text-ink-faint">
          Speed
          <select
            value={speed}
            onChange={(event) => setSpeed(event.target.value)}
            className="mt-1 h-8 w-full rounded-md border border-line bg-paper px-2 text-xs normal-case tracking-normal text-ink"
          >
            {SPEEDS.map((value) => (
              <option key={value} value={value}>
                {value}×
              </option>
            ))}
          </select>
        </label>
      ) : null}
    </div>
  );
}
