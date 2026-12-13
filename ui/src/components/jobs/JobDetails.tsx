import { Copy, Download, Workflow } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import type { Job } from "@/api/jobs";
import { useJobChildren } from "@/api/jobs";
import { useArtifactsForJobs } from "@/api/novelWorkspace";
import { useAuth } from "@/auth/store";
import { GlossaryJobCounts } from "@/components/glossary/GlossaryJobCounts";
import { JobCard } from "@/components/jobs/JobCard";
import { SearchResults } from "@/components/jobs/SearchResults";
import { Button } from "@/components/ui/Button";
import { errorText } from "@/lib/errors";
import { staticFileUrl } from "@/lib/files";
import {
  fileSize,
  formatCount,
  formatDateTime,
  formatDuration,
  relativeTime,
} from "@/lib/format";
import {
  isActiveJob,
  jobDomain,
  jobError,
  jobErrorSummary,
  jobNovelId,
  jobNovelTitle,
  jobProgressCounts,
  jobQuery,
  jobSearchResults,
  jobSourceUrl,
} from "@/lib/jobs";
import { languageLabel } from "@/lib/languages";

function extraText(job: Job, key: string): string | null {
  const value = job.extra?.[key];
  if (typeof value === "string" && value.trim()) return value;
  if (typeof value === "number") return String(value);
  return null;
}

/** The job's own content, shown under its card and on the job page. */
export function JobDetails({ job }: { job: Job }) {
  const { token } = useAuth();
  const active = isActiveJob(job);
  const children = useJobChildren(job.id, active);
  const [copied, setCopied] = useState<string | null>(null);

  const childItems = children.data?.items ?? [];
  const novelId = jobNovelId(job);
  const novelTitle = jobNovelTitle(job);
  const artifacts = useArtifactsForJobs(
    job.id ? [job.id, ...childItems.map((child) => child.id ?? "")] : [],
    novelId,
  );

  const error = jobError(job);
  const errorSummary = jobErrorSummary(job);
  const results = jobSearchResults(job);
  const counts = jobProgressCounts(job);
  const elapsed = job.started_at ? (job.finished_at ?? Date.now()) - job.started_at : null;
  const artifact = artifacts.data?.[0] ?? null;
  const downloadHref = artifact ? staticFileUrl(artifact.output_file, token) : null;

  const facts: Array<[string, string]> = [];
  const queryText = jobQuery(job);
  const domain = jobDomain(job);
  const sourceUrl = jobSourceUrl(job);
  const language = extraText(job, "language");
  const format = extraText(job, "format") ?? artifact?.format ?? null;
  const volume = extraText(job, "volume_serial");
  const chapter = extraText(job, "chapter_serial");
  const engine = extraText(job, "engine");
  if (queryText) facts.push(["Query", queryText]);
  if (domain) facts.push(["Domain", domain]);
  if (sourceUrl) facts.push(["Source URL", sourceUrl]);
  if (format) facts.push(["Format", format.toUpperCase()]);
  if (language) facts.push(["Language", languageLabel(language)]);
  if (volume) facts.push(["Volume", volume]);
  if (chapter) facts.push(["Chapter", chapter]);
  facts.push(["Items", `${formatCount(counts.completed)} of ${formatCount(counts.total)}`]);
  facts.push(["Started", formatDateTime(job.started_at)]);
  facts.push(["Finished", formatDateTime(job.finished_at)]);
  facts.push(["Elapsed", formatDuration(elapsed)]);
  if (engine) facts.push(["Engine", engine]);
  if (artifact) {
    facts.push(["File", artifact.file_name]);
    facts.push(["Size", fileSize(artifact.file_size)]);
  }

  async function copy(text: string, key: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(key);
      window.setTimeout(() => setCopied(null), 1500);
      toast.success("Copied");
    } catch {
      toast.error("Could not copy");
    }
  }

  // Only take up space when there is something to say.
  const showChildren = children.isError || childItems.length > 0;

  return (
    <div className="space-y-4">
      {errorSummary ? (
        <div className="rounded-md border border-rust/30 bg-rust/5 px-4 py-3">
          <p className="text-[10px] font-medium uppercase tracking-wide text-rust-deep">Failure</p>
          <p className="mt-1 text-sm leading-relaxed text-rust-deep">{errorSummary}</p>
          {error ? (
            <details className="mt-2">
              <summary className="cursor-pointer text-[11px] text-ink-soft">
                Technical details
              </summary>
              <pre className="mt-1.5 max-h-56 overflow-auto whitespace-pre-wrap break-all rounded border border-line bg-paper px-2.5 py-2 font-mono text-[11px] leading-relaxed text-ink-soft">
                {error}
              </pre>
              <button
                type="button"
                onClick={() => copy(error, "error")}
                className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-ink-soft hover:text-ink"
              >
                <Copy className="size-3" aria-hidden="true" />
                {copied === "error" ? "Copied" : "Copy error"}
              </button>
            </details>
          ) : null}
        </div>
      ) : null}

      {downloadHref && artifact ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-sage/30 bg-sage-soft/50 px-4 py-3">
          <p className="min-w-0 truncate text-xs text-ink-soft">
            <span className="font-medium text-ink">{artifact.file_name}</span>
            {` · ${artifact.file_size > 0 ? fileSize(artifact.file_size) : "size unknown"} · ${relativeTime(artifact.updated_at)}`}
          </p>
          <a
            href={downloadHref}
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-line bg-paper-soft px-2.5 text-xs font-medium text-ink transition-colors hover:border-ink/40 hover:bg-paper-deep"
          >
            <Download className="size-3.5" aria-hidden="true" />
            Download {artifact.format.toUpperCase()}
          </a>
        </div>
      ) : null}

      {(job.type === 50 || job.type === 51 || results.length > 0) && (
        <SearchResults key={job.id ?? "search"} job={job} />
      )}

      <GlossaryJobCounts job={job} />

      <dl className="grid gap-x-8 gap-y-1.5 text-xs sm:grid-cols-2">
        {facts.map(([label, value]) => (
          <div key={label} className="flex min-w-0 items-baseline justify-between gap-3">
            <dt className="shrink-0 text-ink-faint">{label}</dt>
            <dd className="truncate text-right text-ink-soft" title={value}>
              {value}
            </dd>
          </div>
        ))}
        {novelId ? (
          <div className="flex min-w-0 items-baseline justify-between gap-3">
            <dt className="shrink-0 text-ink-faint">Novel</dt>
            <dd className="min-w-0 truncate text-right">
              <Link to={`/novel/${novelId}`} className="text-rust-deep hover:underline">
                {novelTitle ?? "Open novel"}
              </Link>
            </dd>
          </div>
        ) : null}
        {job.id ? (
          <div className="flex min-w-0 items-baseline justify-between gap-3">
            <dt className="shrink-0 text-ink-faint">Job ID</dt>
            <dd className="flex min-w-0 items-center gap-1.5 text-ink-soft">
              <span className="truncate font-mono">{job.id}</span>
              <button
                type="button"
                onClick={() => copy(job.id ?? "", "job-id")}
                aria-label="Copy job id"
                className="inline-flex size-5 shrink-0 items-center justify-center rounded border border-line text-ink-faint transition-colors hover:border-ink/40 hover:text-ink"
              >
                <Copy className="size-3" aria-hidden="true" />
              </button>
              {copied === "job-id" ? <span className="text-[10px] text-sage">copied</span> : null}
            </dd>
          </div>
        ) : null}
      </dl>

      {showChildren ? (
        <section>
          <div className="flex items-center justify-between gap-3 border-b border-line pb-2">
            <div className="flex items-center gap-2">
              <Workflow className="size-4 text-ink-faint" aria-hidden="true" />
              <h2 className="font-serif text-lg">
                {children.data?.total === 1 ? "Child job" : "Child jobs"}
              </h2>
            </div>
            <span className="text-[11px] text-ink-faint">
              {children.isError
                ? "unavailable"
                : `${children.data?.total ?? childItems.length} ${children.data?.total === 1 ? "child" : "children"}`}
            </span>
          </div>

          {children.data && children.data.total > childItems.length ? (
            <p className="mt-2 text-[11px] text-ink-faint">
              Showing the first {childItems.length} of {children.data.total} child jobs.
            </p>
          ) : null}

          {children.isError ? (
            <div className="mt-3 rounded-md border border-rust/30 bg-rust/5 p-3">
              <p className="text-sm text-rust-deep">
                {errorText(children.error, "Could not load child jobs.")}
              </p>
              <Button variant="quiet" className="mt-2 h-8 text-xs" onClick={() => children.refetch()}>
                Try again
              </Button>
            </div>
          ) : (
            <div className="mt-3 space-y-2">
              {childItems.map((child) => (
                <JobCard key={child.id} job={child} compact />
              ))}
            </div>
          )}
        </section>
      ) : null}
    </div>
  );
}
