import { ChevronDown, ChevronRight, RotateCcw } from "lucide-react";
import { useState } from "react";

import { useJobChildren, type Job } from "@/api/jobs";
import type { CoverageChapter } from "@/api/novelWorkspace";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";
import { jobStatusMeta } from "@/lib/jobs";
import { failedChapterSerials, jobFailed, jobHasChildren } from "@/lib/reader";

export function JobsPanel({
  jobs,
  loading,
  error,
  chapters,
  onRetry,
  retryingId,
}: {
  jobs: Job[];
  loading: boolean;
  error: string | null;
  chapters: CoverageChapter[];
  onRetry: (job: Job) => void;
  retryingId: string | undefined;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  function toggle(jobId: string) {
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(jobId)) next.delete(jobId);
      else next.add(jobId);
      return next;
    });
  }

  if (loading) {
    return (
      <p className="inline-flex items-center gap-2 text-xs text-ink-faint">
        <Spinner className="size-3.5" /> Loading jobs…
      </p>
    );
  }

  if (error) {
    return (
      <p className="rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs leading-relaxed text-rust-deep">
        {error}
      </p>
    );
  }

  if (!jobs.length) {
    return <p className="text-sm text-ink-faint">No jobs for this novel yet.</p>;
  }

  return (
    <div className="space-y-2">
      {jobs.map((job) => (
        <JobRow
          key={job.id}
          job={job}
          isChild={false}
          chapters={chapters}
          expanded={Boolean(job.id && expanded.has(job.id))}
          onToggle={() => job.id && toggle(job.id)}
          onRetry={onRetry}
          retryingId={retryingId}
        />
      ))}
    </div>
  );
}

function JobRow({
  job,
  isChild,
  chapters,
  expanded,
  onToggle,
  onRetry,
  retryingId,
}: {
  job: Job;
  isChild: boolean;
  chapters: CoverageChapter[];
  expanded: boolean;
  onToggle: () => void;
  onRetry: (job: Job) => void;
  retryingId: string | undefined;
}) {
  const id = job.id ?? "";
  const status = jobStatusMeta(job.status);
  const title = isChild
    ? (job.job_title || `Job ${id}`).replace(/^.*?Chapter /, "Chapter ")
    : job.job_title || `Job ${id}`;
  const serials = failedChapterSerials(job, chapters);
  const retryable = jobFailed(job);

  return (
    <div className="rounded-md border border-line bg-paper p-3">
      <div className="flex items-start gap-2">
        <span
          className={cn(
            "shrink-0 rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wide",
            status.badge,
          )}
        >
          {status.label}
        </span>
        <p className="min-w-0 flex-1 truncate text-xs font-medium">{title}</p>
        <span className="shrink-0 text-[10px] text-ink-faint">
          {formatCount(job.done)}/{formatCount(job.total)}
          {job.failed ? ` · ${formatCount(job.failed)} failed` : ""}
        </span>
      </div>

      {serials.length ? (
        <p className="mt-1.5 text-[11px] text-rust-deep">
          Failed chapter(s): {serials.join(", ")}
        </p>
      ) : null}
      {job.error ? (
        <p className="mt-1.5 text-[11px] leading-relaxed text-rust-deep">{job.error}</p>
      ) : null}

      {(!isChild && jobHasChildren(job)) || retryable ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {!isChild && jobHasChildren(job) ? (
            <button
              type="button"
              onClick={onToggle}
              className="inline-flex h-7 items-center gap-1 rounded-md border border-line bg-paper-soft px-2 text-[11px] text-ink-soft transition-colors hover:border-ink/30 hover:text-ink"
            >
              {expanded ? (
                <ChevronDown className="size-3" aria-hidden="true" />
              ) : (
                <ChevronRight className="size-3" aria-hidden="true" />
              )}
              {expanded ? "Hide chapters" : "Chapters"}
            </button>
          ) : null}
          {retryable ? (
            <button
              type="button"
              onClick={() => onRetry(job)}
              disabled={retryingId === id}
              className="inline-flex h-7 items-center gap-1 rounded-md border border-line bg-paper-soft px-2 text-[11px] text-ink-soft transition-colors hover:border-ink/30 hover:text-ink disabled:opacity-50"
            >
              {retryingId === id ? (
                <Spinner className="size-3" />
              ) : (
                <RotateCcw className="size-3" aria-hidden="true" />
              )}
              Retry
            </button>
          ) : null}
        </div>
      ) : null}

      {!isChild && expanded && id ? (
        <JobChildren
          jobId={id}
          parentActive={!job.is_done}
          chapters={chapters}
          onRetry={onRetry}
          retryingId={retryingId}
        />
      ) : null}
    </div>
  );
}

function JobChildren({
  jobId,
  parentActive,
  chapters,
  onRetry,
  retryingId,
}: {
  jobId: string;
  parentActive: boolean;
  chapters: CoverageChapter[];
  onRetry: (job: Job) => void;
  retryingId: string | undefined;
}) {
  const query = useJobChildren(jobId, parentActive, true);

  if (query.isPending) {
    return (
      <p className="mt-2 inline-flex items-center gap-2 border-l border-line pl-3 text-[11px] text-ink-faint">
        <Spinner className="size-3" /> Loading chapters…
      </p>
    );
  }
  if (query.isError) {
    return (
      <p className="mt-2 border-l border-line pl-3 text-[11px] text-rust-deep">
        {errorText(query.error, "Could not load per-chapter jobs.")}
      </p>
    );
  }

  const items = query.data.items ?? [];
  if (!items.length) {
    return (
      <p className="mt-2 border-l border-line pl-3 text-[11px] text-ink-faint">
        No per-chapter jobs.
      </p>
    );
  }

  return (
    <div className="mt-2 space-y-2 border-l border-line pl-3">
      {items.map((child) => (
        <JobRow
          key={child.id}
          job={child}
          isChild
          chapters={chapters}
          expanded={false}
          onToggle={() => {}}
          onRetry={onRetry}
          retryingId={retryingId}
        />
      ))}
    </div>
  );
}
