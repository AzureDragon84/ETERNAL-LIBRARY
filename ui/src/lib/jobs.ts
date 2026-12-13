import type { Job } from "@/api/jobs";

export const JOB_TYPE_LABELS: Record<number, string> = {
  0: "Novel",
  1: "Novel batch",
  2: "Novel translation",
  3: "Novel translation batch",
  5: "Full novel",
  6: "Full novel batch",
  7: "Full novel translation",
  8: "Full novel translation batch",
  10: "Chapter",
  11: "Chapter batch",
  12: "Chapter translation",
  13: "Chapter translation batch",
  20: "Volume",
  21: "Volume batch",
  22: "Volume translation",
  23: "Volume translation batch",
  40: "Artifact",
  41: "Artifact batch",
  50: "Source search",
  51: "All-source search",
  60: "Fetch missing",
  61: "Fetch latest",
  70: "Summary",
  71: "Summary batch",
  80: "Narration",
  81: "Narration batch",
  90: "Glossary",
  100: "Export",
};

export function jobTypeLabel(type: number): string {
  return JOB_TYPE_LABELS[type] ?? "Job";
}

/** Type choices for the queue filter, in the order the work happens. */
export const JOB_TYPE_GROUPS: Array<{ label: string; types: number[] }> = [
  { label: "Novels", types: [0, 1, 5, 6, 60, 61] },
  { label: "Chapters & volumes", types: [10, 11, 20, 21] },
  { label: "Translations", types: [2, 3, 7, 8, 12, 13, 22, 23] },
  { label: "Summaries, narration & glossary", types: [70, 71, 80, 81, 90] },
  { label: "Downloads, exports & search", types: [40, 41, 50, 51, 100] },
];

export type JobStatusMeta = {
  label: string;
  badge: string;
  dot: string;
  bar: string;
};

const STATUS_META: Record<number, JobStatusMeta> = {
  0: {
    label: "Queued",
    badge: "border-line bg-paper-deep text-ink-soft",
    dot: "bg-ink-faint",
    bar: "bg-ink-faint",
  },
  1: {
    label: "Running",
    badge: "border-rust/30 bg-rust/10 text-rust-deep",
    dot: "bg-rust",
    bar: "bg-rust",
  },
  2: {
    label: "Done",
    badge: "border-sage/30 bg-sage-soft text-sage",
    dot: "bg-sage",
    bar: "bg-sage",
  },
  3: {
    label: "Failed",
    badge: "border-rust/40 bg-rust/10 text-rust-deep",
    dot: "bg-rust-deep",
    bar: "bg-rust-deep",
  },
  4: {
    label: "Canceled",
    badge: "border-line bg-paper-deep text-ink-faint",
    dot: "bg-ink-faint",
    bar: "bg-ink-faint",
  },
  5: {
    label: "Paused",
    badge: "border-line bg-sage-soft text-ink-soft",
    dot: "bg-sage",
    bar: "bg-sage",
  },
};

const WITH_ERRORS: JobStatusMeta = {
  label: "Done with errors",
  badge: "border-amber-500/40 bg-amber-500/10 text-amber-700",
  dot: "bg-amber-500",
  bar: "bg-amber-500",
};

/**
 * A job that finished can still have failed items; it is neither a plain
 * success nor a failure, so it gets its own label instead of contradicting
 * the failed count underneath it.
 */
export function jobStatusMeta(status: number, failed = 0): JobStatusMeta {
  if (status === 2 && failed > 0) return WITH_ERRORS;
  return STATUS_META[status] ?? STATUS_META[0];
}

/**
 * `done` counts everything the worker processed, failed items included, so the
 * completed count has to subtract them to agree with the "N failed" beside it.
 */
export function jobProgressCounts(
  job: Pick<Job, "done" | "total" | "failed">,
): { completed: number; failed: number; total: number } {
  const failed = Math.max(0, job.failed);
  const total = Math.max(job.total, job.done);
  const completed = Math.max(0, Math.min(total, job.done - failed));
  return { completed, failed, total };
}

export function isActiveStatus(status: number): boolean {
  return status === 0 || status === 1 || status === 5;
}

export function isActiveJob(job: Pick<Job, "status" | "is_done">): boolean {
  return !job.is_done && isActiveStatus(job.status);
}

export function progressPercent(job: Pick<Job, "done" | "total" | "progress">): number {
  if (job.total > 0) return Math.max(0, Math.min(100, (job.done / job.total) * 100));
  return Math.max(0, Math.min(100, job.progress));
}

export type JobSearchResult = {
  title: string;
  url: string;
  info: string;
};

export function jobSearchResults(job: Pick<Job, "extra">): JobSearchResult[] {
  const raw = job.extra?.search_results;
  if (!Array.isArray(raw)) return [];
  const results: JobSearchResult[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const record = item as Record<string, unknown>;
    if (typeof record.title !== "string" || typeof record.url !== "string") continue;
    // Search results are source-controlled data; never hand a non-http(s)
    // scheme to an anchor href or to a fetch job.
    try {
      const parsed = new URL(record.url);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") continue;
    } catch {
      continue;
    }
    results.push({
      title: record.title,
      url: record.url,
      info: typeof record.info === "string" ? record.info : "",
    });
  }
  return results;
}

export function jobNovelId(job: Pick<Job, "extra">): string | null {
  const value = job.extra?.novel_id;
  return typeof value === "string" && value ? value : null;
}

export function jobQuery(job: Pick<Job, "extra">): string | null {
  const value = job.extra?.query;
  return typeof value === "string" && value ? value : null;
}

export function jobDomain(job: Pick<Job, "domain" | "extra">): string | null {
  if (job.domain) return job.domain;
  const value = job.extra?.domain;
  return typeof value === "string" && value ? value : null;
}

export function jobSourceUrl(job: Pick<Job, "extra">): string | null {
  const value = job.extra?.url;
  if (typeof value === "string" && value) return value;
  const urls = job.extra?.urls;
  if (Array.isArray(urls) && typeof urls[0] === "string") return urls[0];
  return null;
}

export function jobNovelTitle(job: Pick<Job, "extra">): string | null {
  const value = job.extra?.novel_title;
  return typeof value === "string" && value ? value : null;
}

export function jobError(job: Pick<Job, "error">): string | null {
  return job.error?.trim() || null;
}

/** Artifact jobs write a downloadable file, so a replay adds a second copy. */
export function jobOutputsArtifact(job: Pick<Job, "type">): boolean {
  return job.type === 40 || job.type === 41 || job.type === 100;
}

/**
 * Types that write an artifact row of their own: the artifact jobs (epub, txt,
 * json…) and narration, which stores an mp3 and an srt. Other types hand the
 * file to a child job, which shows the download on its own card.
 */
export function jobProducesFiles(job: Pick<Job, "type">): boolean {
  return (
    job.type === 40 || job.type === 41 || job.type === 80 || job.type === 81 || job.type === 100
  );
}

/**
 * Types whose card should offer the finished book of the novel it touched. The
 * file is usually built by a child job, so this is how the row a reader
 * actually sees gets its download.
 */
const NOVEL_FILE_TYPES = new Set([0, 1, 2, 3, 5, 6, 7, 8, 20, 21, 60, 61]);

export function jobShowsNovelFiles(job: Pick<Job, "type">): boolean {
  return NOVEL_FILE_TYPES.has(job.type);
}

/** Copy for the confirmation shown before a finished job is queued again. */
export function replayConfirmCopy(job: Pick<Job, "type">): {
  title: string;
  message: string;
  confirmLabel: string;
} {
  if (jobOutputsArtifact(job)) {
    return {
      title: "Build this again?",
      message:
        "This job builds a downloadable file. Running it again builds a second copy next to the existing one rather than replacing it — if you only need the file, download it from the job instead.",
      confirmLabel: "Build again",
    };
  }
  return {
    title: "Run this job again?",
    message:
      "This queues the same work a second time. Anything it already produced stays available.",
    confirmLabel: "Run again",
  };
}

/**
 * The error text is often a Python exception dump. Lead with a sentence a
 * reader can act on and keep the raw text behind "Technical details".
 */
export function jobErrorSummary(job: Pick<Job, "error">): string | null {
  const error = jobError(job);
  if (!error) return null;
  if (/UNIQUE constraint failed:\s*chapter_translations/i.test(error)) {
    return "This chapter already has a translation stored for that language, so the new copy could not be saved. Run the job again to replace it.";
  }
  if (/IntegrityError|UNIQUE constraint failed/i.test(error)) {
    return "The database refused this write because a matching record already exists. Running the job again usually resolves it.";
  }
  if (/AuthError|invalid api key|quota|\b401\b|\b403\b/i.test(error)) {
    return "The translation engine rejected the request. Check the API key and its quota in Administration.";
  }
  if (/AbortedException|aborted/i.test(error)) {
    return "The job was stopped before it could finish.";
  }
  const firstLine =
    error
      .split("\n")
      .map((line) => line.trim())
      .find(Boolean) ?? "";
  return firstLine.length > 180 ? `${firstLine.slice(0, 177)}…` : firstLine;
}

/**
 * Rough remaining time from the observed rate. The backend does not persist an
 * ETA, so a queued or just-started job legitimately has none.
 */
export function estimateRemainingMs(job: Job, now = Date.now()): number | null {
  if (!isActiveJob(job)) return null;
  if (!job.started_at || job.done <= 0 || job.total <= 0 || job.total <= job.done) return null;
  const elapsed = now - job.started_at;
  if (elapsed < 5_000) return null;
  const rate = job.done / elapsed;
  if (rate <= 0) return null;
  return Math.max(0, (job.total - job.done) / rate);
}
