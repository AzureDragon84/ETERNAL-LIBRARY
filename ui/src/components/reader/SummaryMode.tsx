import { FileText, ScrollText } from "lucide-react";
import type { RefObject } from "react";
import { Link } from "react-router-dom";

import type { ReaderSummary } from "@/api/reader";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { formatCount } from "@/lib/format";

import { SummarySourceBadge } from "./SummarySourceBadge";

const SOURCE_LABELS: Record<string, string> = {
  translation: "Translation",
  source: "Original text",
  auto: "Auto (translation, else original)",
};

export function SummaryMode({
  profile,
  summary,
  content,
  loading,
  error,
  summarizing,
  ready,
  summarySource,
  translating,
  sameLanguage,
  onSummarize,
  onTranslate,
  onReadFull,
  contentRef,
}: {
  profile: string;
  summary: ReaderSummary | null;
  content: string | null;
  loading: boolean;
  error: string | null;
  summarizing: boolean;
  ready: boolean;
  summarySource: string;
  translating: boolean;
  sameLanguage: boolean;
  onSummarize: () => void;
  onTranslate: () => void;
  onReadFull: () => void;
  contentRef: RefObject<HTMLDivElement | null>;
}) {
  const emptyText = ready
    ? `No ${profile} summary for this chapter yet.`
    : sameLanguage
      ? "This chapter has no downloaded text to summarize."
      : "Summaries read the English text, and this chapter has no translation yet.";

  return (
    <section className="mt-6 rounded-lg border border-line bg-paper-soft/70 p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line/80 pb-3">
        <div>
          <p className="inline-flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.18em] text-rust">
            <ScrollText className="size-3.5" aria-hidden="true" />
            Summary · {profile}
          </p>
          <p className="mt-1 inline-flex flex-wrap items-center gap-2 text-[11px] text-ink-faint">
            <span>
              {summary
                ? [
                    `${formatCount(summary.summary_words)} of ${formatCount(summary.word_count)} words`,
                    summary.model || null,
                  ]
                    .filter(Boolean)
                    .join(" · ")
                : "The full chapter is still one switch away."}
            </span>
            {summary ? <SummarySourceBadge summary={summary} /> : null}
            {summary?.stale ? (
              <span
                className="inline-flex items-center rounded-full border border-rust/40 bg-rust/10 px-2 py-0.5 text-[10px] font-medium text-rust-deep"
                title="A glossary term used by this summary changed. Regenerate the summary to apply the new name."
              >
                Glossary changed
              </span>
            ) : null}
          </p>
        </div>
        <Button
          variant="quiet"
          className="h-8 px-3 text-xs"
          onClick={onReadFull}
          title="Switch back to the chapter text"
        >
          Read full chapter
        </Button>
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
        <div ref={contentRef} className="reader-prose mt-4 whitespace-pre-wrap">
          {content}
        </div>
      ) : (
        <div className="mt-4">
          <p className="text-sm leading-relaxed text-ink-faint">{emptyText}</p>
          {ready ? (
            <Button
              className="mt-3 h-9 px-3 text-xs"
              onClick={onSummarize}
              disabled={summarizing}
            >
              {summarizing ? (
                <Spinner className="size-3.5" />
              ) : (
                <FileText className="size-3.5" aria-hidden="true" />
              )}
              Summarize this chapter
            </Button>
          ) : sameLanguage ? null : (
            <Button
              className="mt-3 h-9 px-3 text-xs"
              onClick={onTranslate}
              disabled={translating}
            >
              {translating ? <Spinner className="size-3.5" /> : null}
              Translate this chapter
            </Button>
          )}
          <p className="mt-3 text-[11px] text-ink-faint">
            Summary source: {SOURCE_LABELS[summarySource] ?? summarySource} ·{" "}
            <Link to="/admin/settings?tab=translator" className="underline underline-offset-2">
              Settings
            </Link>
          </p>
        </div>
      )}
    </section>
  );
}
