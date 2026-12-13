import {
  Ban,
  BookOpen,
  ChevronDown,
  ChevronUp,
  Clock3,
  Copy,
  RotateCcw,
  Search,
} from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";

import type { Job } from "@/api/jobs";
import { useCancelJob, useReplayJob } from "@/api/jobs";
import { useJobArtifacts, useNovelArtifacts } from "@/api/novelWorkspace";
import { useAuth } from "@/auth/store";
import { JobDetails } from "@/components/jobs/JobDetails";
import { ProgressBar } from "@/components/jobs/ProgressBar";
import { StatusBadge } from "@/components/jobs/StatusBadge";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { FormatIcon, formatLabel } from "@/components/ui/FormatIcon";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { downloadArtifacts } from "@/lib/artifacts";
import { staticFileUrl } from "@/lib/files";
import { fileSize, formatCount, formatEta, formatFullDateTime, relativeTime } from "@/lib/format";
import {
  estimateRemainingMs,
  isActiveJob,
  jobDomain,
  jobError,
  jobErrorSummary,
  jobNovelId,
  jobNovelTitle,
  jobProducesFiles,
  jobProgressCounts,
  jobShowsNovelFiles,
  jobQuery,
  jobSearchResults,
  jobTypeLabel,
  replayConfirmCopy,
} from "@/lib/jobs";

type JobCardProps = {
  job: Job;
  compact?: boolean;
  /** Expand the details under the card instead of linking to the job page. */
  expandable?: boolean;
  open?: boolean;
  onToggle?: (jobId: string) => void;
};

export function JobCard({
  job,
  compact = false,
  expandable = false,
  open = false,
  onToggle,
}: JobCardProps) {
  const navigate = useNavigate();
  const { token } = useAuth();
  const cancel = useCancelJob();
  const replay = useReplayJob();
  const [confirmReplay, setConfirmReplay] = useState(false);
  const novelId = jobNovelId(job);
  // Artifact and narration jobs write the file themselves. A novel job leaves
  // that to a child, so a finished one offers the novel's own files instead.
  const ownFiles = useJobArtifacts(job.id, job.is_done && jobProducesFiles(job));
  const novelFiles = useNovelArtifacts(
    job.is_done && jobShowsNovelFiles(job) ? (novelId ?? undefined) : undefined,
  );
  const own = downloadArtifacts(ownFiles.data);
  const book = downloadArtifacts(novelFiles.data, { skipChapterFiles: true });
  const files = own.length > 0 ? own : book;

  const id = job.id ?? "";
  const active = isActiveJob(job);
  const failed = job.status === 3;
  const results = jobSearchResults(job);
  const novelTitle = jobNovelTitle(job);
  const query = jobQuery(job);
  const domain = jobDomain(job);
  const error = jobError(job);
  const errorSummary = jobErrorSummary(job);
  const eta = estimateRemainingMs(job);
  const progress = jobProgressCounts(job);
  const title = job.job_title || `Job ${id}`;
  const replayCopy = replayConfirmCopy(job);
  const detailsId = `job-details-${id.replace(/[^a-z0-9]+/gi, "-")}`;

  const lowered = title.toLowerCase();
  const context = [
    novelTitle && !lowered.includes(novelTitle.toLowerCase()) ? novelTitle : null,
    query && !lowered.includes(query.toLowerCase()) ? `“${query}”` : null,
    domain && !lowered.includes(domain.toLowerCase()) ? domain : null,
  ]
    .filter(Boolean)
    .join(" · ");

  function handleCancel() {
    if (!id) return;
    cancel.mutate(id, {
      onSuccess: () => toast.success("Cancellation requested"),
      onError: (cause) => toast.error(errorText(cause, "Could not cancel this job")),
    });
  }

  function handleReplay() {
    if (!id) return;
    replay.mutate(id, {
      onSuccess: (next) => {
        toast.success(failed ? "Job retried" : "Job replayed");
        if (next.id) navigate(`/job/${next.id}`);
      },
      onError: (cause) => toast.error(errorText(cause, "Could not replay this job")),
    });
  }

  async function copyError() {
    if (!error) return;
    try {
      await navigator.clipboard.writeText(error);
      toast.success("Error copied");
    } catch {
      toast.error("Could not copy the error");
    }
  }

  return (
    <article
      className={cn(
        "group overflow-hidden rounded-lg border transition-colors",
        compact ? "bg-paper-soft/60" : "bg-paper-soft/80",
        expandable && open ? "border-rust/35" : "border-line",
        !expandable && "hover:border-rust/40 hover:bg-paper-soft",
        expandable && !open && "hover:border-rust/40 hover:bg-paper-soft",
      )}
    >
      <div className="relative">
        {expandable ? (
          <button
            type="button"
            onClick={() => onToggle?.(id)}
            aria-expanded={open}
            aria-controls={detailsId}
            aria-label={`${open ? "Hide" : "Show"} details for ${title}`}
            className="absolute inset-0 z-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rust/50"
          />
        ) : (
          <Link
            to={`/job/${id}`}
            aria-label={`Open ${title}`}
            className="absolute inset-0 z-0 cursor-pointer focus-visible:outline-none"
          />
        )}

        <div className={cn(compact ? "p-4" : "p-5", "pointer-events-none relative z-10")}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={job.status} failed={job.failed} />
                <span className="rounded-full border border-line px-2 py-0.5 text-[10px] uppercase tracking-wide text-ink-faint">
                  {jobTypeLabel(job.type)}
                </span>
                {active ? (
                  <span className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wide text-rust-deep">
                    <span
                      className="size-1.5 animate-pulse rounded-full bg-rust"
                      aria-hidden="true"
                    />
                    live
                  </span>
                ) : null}
              </div>

              <p
                className="mt-2 truncate font-serif text-lg leading-snug tracking-tight transition-colors group-hover:text-rust-deep"
                title={title}
              >
                {title}
              </p>
              {context ? <p className="mt-1 truncate text-xs text-ink-faint">{context}</p> : null}
              {expandable ? (
                <p className="mt-1.5 flex items-center gap-1 text-[10px] uppercase tracking-wide text-rust-deep opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
                  {open ? "Click to collapse" : "Click to expand"}
                  {open ? (
                    <ChevronUp className="size-3" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="size-3" aria-hidden="true" />
                  )}
                </p>
              ) : null}
            </div>

            <div className="pointer-events-auto relative z-20 flex shrink-0 items-center gap-1">
              {files.map((file) => {
                const href = staticFileUrl(file.output_file, token);
                if (!href) return null;
                const label = formatLabel(file.format);
                return (
                  <a
                    key={file.id}
                    href={href}
                    download={file.file_name}
                    title={`Download ${label} · ${file.file_name}${file.file_size > 0 ? ` · ${fileSize(file.file_size)}` : ""}`}
                    aria-label={`Download ${label} of ${title}`}
                    className="inline-flex size-8 items-center justify-center rounded-md text-ink-soft transition-colors hover:bg-paper-deep hover:text-ink"
                  >
                    <FormatIcon format={file.format} className="size-4" />
                  </a>
                );
              })}
              {novelId ? (
                <Link
                  to={`/novel/${novelId}`}
                  className="inline-flex size-8 items-center justify-center rounded-md text-ink-soft transition-colors hover:bg-paper-deep hover:text-ink"
                  title="Open the novel workspace"
                  aria-label={`Open ${novelTitle || "the novel"} workspace`}
                >
                  <BookOpen className="size-4" strokeWidth={1.8} aria-hidden="true" />
                </Link>
              ) : null}
              {results.length > 0 ? (
                <span className="inline-flex h-8 items-center gap-1.5 px-1 text-xs text-ink-faint">
                  <Search className="size-4" strokeWidth={1.8} aria-hidden="true" />
                  {results.length}
                </span>
              ) : null}
              {active ? (
                <Button
                  variant="quiet"
                  className="h-8 px-2.5 text-xs"
                  onClick={handleCancel}
                  disabled={cancel.isPending}
                  aria-label={`Cancel ${title}`}
                >
                  {cancel.isPending ? (
                    <Spinner className="size-4" />
                  ) : (
                    <Ban className="size-4" strokeWidth={1.8} />
                  )}
                  Cancel
                </Button>
              ) : (
                <button
                  type="button"
                  onClick={failed ? handleReplay : () => setConfirmReplay(true)}
                  disabled={replay.isPending}
                  title={failed ? "Retry this job" : "Run this job again"}
                  aria-label={`${failed ? "Retry" : "Run again"} ${title}`}
                  className={cn(
                    "inline-flex size-8 items-center justify-center rounded-md transition-colors disabled:opacity-50",
                    failed
                      ? "text-rust-deep hover:bg-rust/10"
                      : "text-ink-soft hover:bg-paper-deep hover:text-ink",
                  )}
                >
                  {replay.isPending ? (
                    <Spinner className="size-4" />
                  ) : (
                    <RotateCcw className="size-4" strokeWidth={1.8} />
                  )}
                </button>
              )}
            </div>
          </div>

          {errorSummary && !open ? (
            expandable ? (
              // Expanding the card reveals the full error, so the closed card
              // only needs a summary and can stay clickable end to end.
              <p className="mt-3 rounded-md border border-rust/25 bg-rust/5 px-3 py-2 text-xs leading-relaxed text-rust-deep">
                {errorSummary}
              </p>
            ) : (
              <div className="pointer-events-auto relative z-20 mt-3 rounded-md border border-rust/25 bg-rust/5 px-3 py-2">
                <p className="text-xs leading-relaxed text-rust-deep">{errorSummary}</p>
                {error ? (
                  <details className="mt-1.5">
                  <summary className="cursor-pointer text-[11px] text-ink-soft">
                    Technical details
                  </summary>
                  <pre className="mt-1.5 max-h-32 overflow-auto whitespace-pre-wrap break-all rounded border border-line bg-paper px-2 py-1.5 font-mono text-[10px] leading-relaxed text-ink-soft">
                    {error}
                  </pre>
                  <button
                    type="button"
                    onClick={copyError}
                    className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-ink-soft hover:text-ink"
                  >
                    <Copy className="size-3" aria-hidden="true" />
                    Copy error
                  </button>
                </details>
                ) : null}
              </div>
            )
          ) : null}

          {active ? <ProgressBar job={job} className="mt-4" /> : null}

          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-ink-faint">
            <span>
              {formatCount(progress.completed)} / {formatCount(progress.total)} done
            </span>
            {progress.failed > 0 ? (
              <span className="text-rust-deep">{formatCount(progress.failed)} failed</span>
            ) : null}
            {eta != null ? (
              <span className="inline-flex items-center gap-1">
                <Clock3 className="size-3" aria-hidden="true" />
                {formatEta(eta)}
              </span>
            ) : null}
            <span className="ml-auto" title={formatFullDateTime(job.created_at)}>
              {relativeTime(job.created_at)}
            </span>
          </div>
        </div>
      </div>

      {expandable && open ? (
        <div id={detailsId} className="border-t border-line/70 p-5">
          <JobDetails job={job} />
        </div>
      ) : null}

      <ConfirmDialog
        open={confirmReplay}
        title={replayCopy.title}
        message={replayCopy.message}
        confirmLabel={replayCopy.confirmLabel}
        confirmVariant="primary"
        pending={replay.isPending}
        onConfirm={() => {
          setConfirmReplay(false);
          handleReplay();
        }}
        onClose={() => setConfirmReplay(false)}
      />
    </article>
  );
}
