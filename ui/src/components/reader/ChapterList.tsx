import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";

import type { CoverageChapter } from "@/api/novelWorkspace";
import { cn } from "@/lib/cn";
import { formatCount } from "@/lib/format";
import { readerPath } from "@/lib/reader";

function ChapterBadge({
  label,
  title,
  tone,
}: {
  label: string;
  title: string;
  tone: "translated" | "summarized" | "narrated";
}) {
  const tones = {
    translated: "bg-rust/10 text-rust-deep",
    summarized: "bg-sage-soft text-sage",
    narrated: "bg-paper-deep text-ink-soft",
  } as const;
  return (
    <span
      title={title}
      className={cn(
        "inline-flex size-4 shrink-0 items-center justify-center rounded text-[9px] font-semibold",
        tones[tone],
      )}
    >
      {label}
    </span>
  );
}

export function ChapterList({
  novelId,
  chapters,
  activeSerial,
  ready,
  missing,
  search,
  onNavigate,
}: {
  novelId: string;
  chapters: CoverageChapter[];
  activeSerial: number | null;
  ready: number;
  missing: number;
  search?: string;
  onNavigate?: () => void;
}) {
  const [filter, setFilter] = useState("");
  const activeRef = useRef<HTMLAnchorElement>(null);
  const visible = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    if (!needle) return chapters;
    return chapters.filter((chapter) =>
      `chapter ${chapter.serial} ${chapter.title || ""}`.toLowerCase().includes(needle),
    );
  }, [chapters, filter]);

  useEffect(() => {
    activeRef.current?.scrollIntoView({ block: "nearest" });
  }, [activeSerial, filter]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-b border-line/80 p-3">
        <input
          type="search"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
          placeholder="Filter chapters"
          className="h-9 w-full rounded-md border border-line bg-paper px-3 text-sm text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
        />
        <p className="mt-2 text-[11px] text-ink-faint">
          {formatCount(chapters.length)} chapters · {formatCount(ready)} ready ·{" "}
          {formatCount(missing)} missing
        </p>
      </div>

      <ol className="min-h-0 flex-1 overflow-y-auto p-2">
        {visible.map((chapter) => {
          const active = chapter.serial === activeSerial;
          return (
            <li key={chapter.id}>
              <Link
                ref={active ? activeRef : undefined}
                to={readerPath(novelId, chapter.serial, search)}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-2 rounded-md px-2 py-2 text-sm transition-colors",
                  active
                    ? "bg-paper-deep text-ink"
                    : "text-ink-soft hover:bg-paper-deep/70 hover:text-ink",
                )}
              >
                <span
                  className={cn(
                    "w-7 shrink-0 font-mono text-[10px]",
                    active ? "text-rust-deep" : "text-ink-faint",
                  )}
                >
                  {chapter.serial}
                </span>
                <span className="min-w-0 flex-1 truncate">
                  {chapter.title || "Untitled"}
                </span>
                <span className="flex shrink-0 gap-1">
                  {chapter.translated ? (
                    <ChapterBadge label="T" tone="translated" title="Translated" />
                  ) : null}
                  {chapter.summaries.length ? (
                    <ChapterBadge
                      label="S"
                      tone="summarized"
                      title={`Summarized: ${chapter.summaries.join(", ")}`}
                    />
                  ) : null}
                  {chapter.narrations.length ? (
                    <ChapterBadge
                      label="A"
                      tone="narrated"
                      title={`Narrated: ${chapter.narrations.join(", ")}`}
                    />
                  ) : null}
                </span>
              </Link>
            </li>
          );
        })}
        {!visible.length ? (
          <li className="px-2 py-3 text-xs text-ink-faint">
            {chapters.length ? "No chapters match this filter." : "No chapters yet."}
          </li>
        ) : null}
      </ol>
    </div>
  );
}
