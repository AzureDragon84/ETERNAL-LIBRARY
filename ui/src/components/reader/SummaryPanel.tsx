import { Copy, Headphones, Play } from "lucide-react";

import type { ReaderNarrationEntry, ReaderSummary } from "@/api/reader";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { formatCount } from "@/lib/format";

import { SummarySourceBadge } from "./SummarySourceBadge";

export function SummaryPanel({
  profiles,
  activeProfile,
  onProfile,
  summary,
  content,
  loading,
  error,
  emptyMessage,
  narration,
  onCopy,
  onPlay,
  onNarrate,
  narrating,
}: {
  profiles: string[];
  activeProfile: string;
  onProfile: (profile: string) => void;
  summary: ReaderSummary | null;
  content: string | null;
  loading: boolean;
  error: string | null;
  emptyMessage: string;
  narration: ReaderNarrationEntry | null;
  onCopy: () => void;
  onPlay: () => void;
  onNarrate: () => void;
  narrating: boolean;
}) {
  if (!profiles.length) {
    return <p className="text-sm leading-relaxed text-ink-faint">{emptyMessage}</p>;
  }

  return (
    <div>
      <div className="flex flex-wrap gap-1 border-b border-line/80 pb-2">
        {profiles.map((profile) => (
          <button
            key={profile}
            type="button"
            onClick={() => onProfile(profile)}
            className={cn(
              "rounded-md px-2.5 py-1 text-xs capitalize transition-colors",
              profile === activeProfile
                ? "bg-ink text-paper-soft"
                : "text-ink-soft hover:bg-paper-deep hover:text-ink",
            )}
          >
            {profile}
          </button>
        ))}
      </div>

      {error ? (
        <p className="mt-4 rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs leading-relaxed text-rust-deep">
          {error}
        </p>
      ) : loading ? (
        <p className="mt-4 inline-flex items-center gap-2 text-xs text-ink-faint">
          <Spinner className="size-3.5" /> Loading summary…
        </p>
      ) : summary && content !== null ? (
        <div className="mt-4">
          <p className="inline-flex flex-wrap items-center gap-2 text-[11px] text-ink-faint">
            <span>
              {summary.profile} · {formatCount(summary.summary_words)} words
              {summary.model ? ` · ${summary.model}` : ""}
            </span>
            <SummarySourceBadge summary={summary} />
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="quiet" className="h-8 px-2.5 text-xs" onClick={onCopy}>
              <Copy className="size-3.5" aria-hidden="true" />
              Copy
            </Button>
            {narration ? (
              <Button className="h-8 px-2.5 text-xs" onClick={onPlay}>
                <Play className="size-3.5" aria-hidden="true" />
                Play MP3
              </Button>
            ) : (
              <Button
                variant="quiet"
                className="h-8 px-2.5 text-xs"
                onClick={onNarrate}
                disabled={narrating}
              >
                {narrating ? (
                  <Spinner className="size-3.5" />
                ) : (
                  <Headphones className="size-3.5" aria-hidden="true" />
                )}
                Narrate
              </Button>
            )}
          </div>
          <div className="mt-4 whitespace-pre-wrap font-serif text-[15px] leading-relaxed text-ink">
            {content}
          </div>
        </div>
      ) : (
        <p className="mt-4 text-sm leading-relaxed text-ink-faint">{emptyMessage}</p>
      )}
    </div>
  );
}
