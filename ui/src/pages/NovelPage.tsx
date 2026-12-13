import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  BookPlus,
  Boxes,
  Calculator,
  ChevronDown,
  ChevronUp,
  Clock3,
  Download,
  ExternalLink,
  FileText,
  Headphones,
  Languages,
  ListTree,
  RefreshCw,
  Sparkles,
  Tag,
  Trash2,
  Volume2,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import { useActiveJobs, useJob, useJobs, type Job } from "@/api/jobs";
import type { Novel } from "@/api/novels";
import type {
  Artifact,
  Coverage,
  CoverageChapter,
  NovelToc,
  TocChapter,
} from "@/api/novelWorkspace";
import {
  useDeleteNovel,
  useEnabledFormats,
  useFetchChapter,
  useFetchChapters,
  useFetchLatest,
  useFetchMissingChapters,
  useGlossaryJob,
  useMakeArtifact,
  useNovelArtifacts,
  useNovelCoverage,
  useNovelDetail,
  useNovelGlossaries,
  useNovelLanguages,
  useNovelRecommended,
  useNarrateChapter,
  useNarrateChapters,
  useNovelToc,
  useSummarizeChapter,
  useSummarizeChapters,
  useTranslateChapter,
  useTranslateChapters,
  useTranslateNovelDetails,
  useTranslationEstimate,
  workspaceKeys,
} from "@/api/novelWorkspace";
import { useAuth } from "@/auth/store";
import { ExportBuilder } from "@/components/exports/ExportBuilder";
import { JobCard } from "@/components/jobs/JobCard";
import { TokenCalculator } from "@/components/llm/TokenCalculator";
import { AddToLibraryDialog } from "@/components/novels/AddToLibraryDialog";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Dialog } from "@/components/ui/Dialog";
import { Select } from "@/components/ui/Select";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { staticFileUrl } from "@/lib/files";
import { fileSize, formatCount, formatEta, relativeTime } from "@/lib/format";
import { isActiveJob } from "@/lib/jobs";
import { languageLabel } from "@/lib/languages";
import { loadMetadataLanguage, saveMetadataLanguage } from "@/lib/metadataLanguage";
import { readerPath } from "@/lib/reader";

const TABS = ["overview", "contents", "estimate", "glossary", "jobs", "artifacts"] as const;
type Tab = (typeof TABS)[number];

const TAB_LABELS: Record<Tab, string> = {
  overview: "Overview",
  contents: "Contents",
  estimate: "Estimate",
  glossary: "Glossary",
  jobs: "Jobs",
  artifacts: "Artifacts",
};



function parseTab(value: string | null, allowEstimate: boolean): Tab {
  const tab = TABS.find((item) => item === value) ?? "overview";
  return tab === "estimate" && !allowEstimate ? "overview" : tab;
}

function serialRange(serials: number[]): { from: number; to: number } | null {
  if (!serials.length) return null;
  const sorted = [...serials].sort((a, b) => a - b);
  return {
    from: sorted[0],
    to: sorted[Math.min(MAX_ESTIMATE_CHAPTERS, sorted.length) - 1],
  };
}

function chapterState(chapter: Pick<TocChapter, "is_available" | "is_done">) {
  if (chapter.is_available) {
    return { label: "Stored", className: "border-sage/30 bg-sage-soft text-sage" };
  }
  if (chapter.is_done) {
    return { label: "Missing", className: "border-rust/30 bg-rust/5 text-rust-deep" };
  }
  return { label: "Not fetched", className: "border-line bg-paper text-ink-faint" };
}

function formatLabel(value: string): string {
  return value.toUpperCase();
}

function jobBelongsToNovel(job: Job, novelId: string): boolean {
  const extra = (job as Job & { extra?: Record<string, unknown> }).extra;
  if (!extra) return false;
  if (extra.novel_id === novelId) return true;
  const ids = extra.novel_ids;
  return Array.isArray(ids) && ids.includes(novelId);
}

function CoverageBar({
  coverage,
  translatable,
  canTranslate,
  onTranslateMissing,
  onEstimate,
  pending,
}: {
  coverage: Coverage;
  translatable: number;
  canTranslate: boolean;
  onTranslateMissing: () => void;
  onEstimate?: () => void;
  pending: boolean;
}) {
  const { totals } = coverage;
  const percent = totals.chapters > 0 ? Math.round((totals.ready / totals.chapters) * 100) : 0;

  return (
    <section className="rounded-lg border border-line bg-paper-soft/70 p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-ink-faint">
            Coverage · {languageLabel(coverage.language)}
          </p>
          <h2 className="mt-2 font-serif text-2xl tracking-tight">Ready to read</h2>
          <p className="mt-1 text-xs leading-relaxed text-ink-soft">
            A chapter is ready when it has a translation or its original language already
            matches the target.
          </p>
        </div>
        <div className="text-right">
          <p className="font-serif text-3xl leading-none">{percent}%</p>
          <p className="mt-1 text-[11px] text-ink-faint">
            {formatCount(totals.ready)} of {formatCount(totals.chapters)}
          </p>
        </div>
      </div>

      <div
        className="mt-4 h-2 overflow-hidden rounded-full bg-paper-deep"
        role="progressbar"
        aria-label="Chapter coverage"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
      >
        <div className="h-full rounded-full bg-sage transition-[width]" style={{ width: `${percent}%` }} />
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-[11px] text-ink-faint">
        <span>{formatCount(totals.translated)} translated</span>
        <span>{formatCount(totals.native)} native</span>
        {totals.stale > 0 ? (
          <span className="text-rust-deep">{formatCount(totals.stale)} stale</span>
        ) : null}
        {totals.missing > 0 ? (
          <span className="text-rust-deep">{formatCount(totals.missing)} missing</span>
        ) : totals.chapters === 0 ? (
          <span className="text-ink-faint">No chapters yet</span>
        ) : (
          <span className="text-sage">Every chapter is ready</span>
        )}
        {canTranslate && totals.missing > 0 && translatable > 0 ? (
          <Button
            variant="quiet"
            className="ml-auto h-8 text-xs"
            onClick={onTranslateMissing}
            disabled={pending}
          >
            {pending ? <Spinner className="size-3.5" /> : <Sparkles className="size-3.5" />}
            Translate {formatCount(translatable)} stored{" "}
            {translatable === 1 ? "chapter" : "chapters"}
          </Button>
        ) : canTranslate && totals.missing > 0 ? (
          <span className="ml-auto text-rust-deep">
            Fetch the missing chapters before translating.
          </span>
        ) : null}
        {onEstimate ? (
          <Button
            variant="quiet"
            className={cn(
              "h-8 text-xs",
              !(totals.missing > 0 && translatable > 0) && "ml-auto",
            )}
            onClick={onEstimate}
          >
            <Calculator className="size-3.5" aria-hidden="true" />
            Estimate tokens
          </Button>
        ) : null}
      </div>
    </section>
  );
}

function StoredBar({ stored, total }: { stored: number; total: number }) {
  const percent = total > 0 ? Math.round((stored / total) * 100) : 0;
  const unfetched = Math.max(0, total - stored);

  return (
    <section className="rounded-lg border border-line bg-paper-soft/70 p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-ink-faint">
            Original text
          </p>
          <h2 className="mt-2 font-serif text-2xl tracking-tight">Chapters stored</h2>
          <p className="mt-1 text-xs leading-relaxed text-ink-soft">
            A chapter is stored when its source text has been downloaded. Pick a translation
            language to see translation coverage and translate chapters.
          </p>
        </div>
        <div className="text-right">
          <p className="font-serif text-3xl leading-none">{percent}%</p>
          <p className="mt-1 text-[11px] text-ink-faint">
            {formatCount(stored)} of {formatCount(total)}
          </p>
        </div>
      </div>

      <div
        className="mt-4 h-2 overflow-hidden rounded-full bg-paper-deep"
        role="progressbar"
        aria-label="Chapters stored"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
      >
        <div className="h-full rounded-full bg-sage transition-[width]" style={{ width: `${percent}%` }} />
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-[11px] text-ink-faint">
        <span>{formatCount(stored)} stored</span>
        {unfetched > 0 ? (
          <span className="text-rust-deep">{formatCount(unfetched)} not fetched</span>
        ) : total === 0 ? (
          <span className="text-ink-faint">No chapters yet</span>
        ) : (
          <span className="text-sage">Every chapter is stored</span>
        )}
      </div>
    </section>
  );
}

function CoverageBadge({
  label,
  shortLabel,
  title,
  tone,
}: {
  label: string;
  shortLabel: string;
  title: string;
  tone: "translated" | "stale" | "summarized" | "narrated";
}) {
  const tones = {
    translated: "bg-rust/10 text-rust-deep",
    stale: "bg-rust/15 text-rust-deep ring-1 ring-rust/30",
    summarized: "bg-sage-soft text-sage",
    narrated: "bg-paper-deep text-ink-soft",
  } as const;
  return (
    <span
      title={title}
      aria-label={label}
      className={cn(
        "inline-flex shrink-0 items-center whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] font-medium leading-none",
        tones[tone],
      )}
    >
      <span className="xl:hidden">{label}</span>
      <span className="hidden xl:inline">{shortLabel}</span>
    </span>
  );
}

function CoverageBadges({ cov, language }: { cov?: CoverageChapter; language: string }) {
  if (!cov) return null;
  return (
    <span className="flex min-w-0 flex-wrap items-center gap-1" aria-label="Chapter assets">
      {cov.stale ? (
        <CoverageBadge
          label="Stale"
          shortLabel="!"
          tone="stale"
          title="Uses an old glossary term; open the glossary to retranslate it"
        />
      ) : null}
      {cov.translated ? (
        <CoverageBadge
          label="Translated"
          shortLabel="T"
          tone="translated"
          title={`Translated${language ? ` to ${languageLabel(language)}` : ""}`}
        />
      ) : null}
      {cov.summaries.length > 0 ? (
        <CoverageBadge
          label="Summarized"
          shortLabel="S"
          tone="summarized"
          title={`Summarized: ${cov.summaries.join(", ")}`}
        />
      ) : null}
      {cov.narrations.length > 0 ? (
        <CoverageBadge
          label="Audio"
          shortLabel="A"
          tone="narrated"
          title={`Narrated: ${cov.narrations.join(", ")}`}
        />
      ) : null}
    </span>
  );
}

function TranslateMissingDialog({
  open,
  novelId,
  language,
  serials,
  pending,
  onConfirm,
  onClose,
}: {
  open: boolean;
  novelId: string;
  language: string;
  serials: number[];
  pending: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const estimate = useTranslationEstimate(novelId, serials, language, open);
  const data = estimate.data;

  return (
    <Dialog
      open={open}
      title="Translate missing chapters?"
      onClose={onClose}
      className="max-w-lg"
      footer={
        <>
          <Button variant="quiet" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button variant="danger" onClick={onConfirm} disabled={pending || serials.length === 0}>
            {pending ? <Spinner /> : null}
            Queue translation
          </Button>
        </>
      }
    >
      <p className="text-sm leading-relaxed text-ink-soft">
        Queue {formatCount(serials.length)} stored{" "}
        {serials.length === 1 ? "chapter" : "chapters"} for translation into{" "}
        {languageLabel(language)}. This spends translation credits.
      </p>

      {serials.length === 0 ? (
        <p className="mt-4 rounded-md border border-line bg-paper px-4 py-3 text-xs text-ink-soft">
          Nothing is left to translate in this language.
        </p>
      ) : estimate.isPending ? (
        <div className="mt-4 flex items-center gap-2 rounded-md border border-line bg-paper px-4 py-3 text-xs text-ink-soft">
          <Spinner className="text-rust" />
          Pricing this batch against the current model and quota…
        </div>
      ) : estimate.isError ? (
        <p className="mt-4 rounded-md border border-rust/30 bg-rust/5 px-4 py-3 text-xs text-rust-deep">
          {errorText(estimate.error, "Could not estimate this batch.")}
        </p>
      ) : data ? (
        <div className="mt-4 rounded-md border border-line bg-paper px-4 py-3">
          <dl className="grid gap-1.5 text-xs text-ink-soft">
            <div className="flex items-center justify-between gap-4">
              <dt>Estimated reserve</dt>
              <dd className="font-mono text-ink">{formatCount(data.total_reserved)} tokens</dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt>Requests</dt>
              <dd className="text-ink">{formatCount(data.requests)}</dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt>Input / output</dt>
              <dd className="font-mono text-ink">
                {formatCount(data.total_input)} / {formatCount(data.total_output)}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt>Estimated time</dt>
              <dd className="text-ink">{formatEta(data.eta_seconds * 1000)}</dd>
            </div>
          </dl>
          {data.warnings.length > 0 ? (
            <ul className="mt-2 space-y-1 border-t border-line pt-2 text-[11px] leading-relaxed text-rust-deep">
              {data.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </Dialog>
  );
}

const CHAPTER_BATCH = 100;
const LATEST_COUNT = 5;
const SUMMARY_SOURCE_LABELS: Record<string, string> = {
  translation: "Translation",
  source: "Original text",
  auto: "Auto (translation, else original)",
};
const MAX_ESTIMATE_CHAPTERS = 100;

type BatchKind = "fetch" | "translate" | "summarize" | "narrate";

const BATCH_JOB_TYPES: Record<BatchKind, number[]> = {
  fetch: [10, 11],
  translate: [12, 13],
  summarize: [70, 71],
  narrate: [80, 81],
};

function textList(value: unknown): string[] {
  if (typeof value === "string") return [value];
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

/**
 * Finds the active server job that a batch button would repeat. The job is
 * matched by its chapter IDs because fetch jobs do not carry a novel ID.
 */
function activeBatchJobId(
  jobs: Job[],
  kind: BatchKind,
  chapters: TocChapter[],
  language: string,
  profile: string,
): string | undefined {
  const chapterIds = new Set(chapters.map((chapter) => chapter.id));
  if (!chapterIds.size) return undefined;

  return jobs.find((job) => {
    if (!job.id || !isActiveJob(job) || !BATCH_JOB_TYPES[kind].includes(job.type)) {
      return false;
    }

    const extra = job.extra ?? {};
    const ids = [...textList(extra.chapter_ids), ...textList(extra.chapter_id)];
    if (!ids.some((id) => chapterIds.has(id))) return false;

    if (kind === "translate") {
      const targets = [...textList(extra.language), ...textList(extra.target_language)];
      return !language || !targets.length || targets.includes(language);
    }

    if (kind === "summarize") {
      const profiles = [...textList(extra.profiles), ...textList(extra.profile)];
      return Boolean(profile) && profiles.includes(profile);
    }

    if (kind === "narrate") {
      const sources = [...textList(extra.sources), ...textList(extra.source)];
      return sources.includes("full");
    }

    return true;
  })?.id;
}

function BatchButton({
  icon,
  label,
  title,
  loading,
  disabled,
  onClick,
}: {
  icon: ReactNode;
  label: string;
  title: string;
  loading: boolean;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-paper px-2 text-[11px] text-ink-soft transition-colors hover:border-ink/30 hover:bg-paper-deep hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
      title={title}
    >
      {loading ? <Spinner className="size-3" /> : icon}
      {label}
    </button>
  );
}

function ChapterBatch({
  novelId,
  first,
  last,
  chapters,
  coverageBySerial,
  rawAvailableById,
  language,
  canTranslate,
  aiLanguage,
  profiles,
  summaryProfile,
  onFetch,
  onFetchBatch,
  onTranslate,
  onTranslateBatch,
  onSummarize,
  onSummarizeBatch,
  onNarrate,
  onNarrateBatch,
  onNarrateSummary,
  onEstimate,
  pending,
  activeJobs,
  activeJobsPending,
  defaultOpen,
}: {
  novelId: string;
  first: number;
  last: number;
  chapters: TocChapter[];
  coverageBySerial: Map<number, CoverageChapter>;
  rawAvailableById: Map<string, boolean>;
  language: string;
  canTranslate: boolean;
  aiLanguage: string;
  profiles: string[];
  summaryProfile: string;
  onFetch: (chapter: TocChapter) => void;
  onFetchBatch: (chapters: TocChapter[]) => Promise<Job | null>;
  onTranslate: (chapter: TocChapter) => void;
  onTranslateBatch: (chapters: TocChapter[]) => Promise<Job | null>;
  onSummarize: (chapter: TocChapter) => void;
  onSummarizeBatch: (chapters: TocChapter[]) => Promise<Job | null>;
  onNarrate: (chapter: TocChapter) => void;
  onNarrateBatch: (chapters: TocChapter[]) => Promise<Job | null>;
  onNarrateSummary: (chapter: TocChapter, profile: string) => void;
  onEstimate?: (range: { from: number; to: number }) => void;
  pending: string | null;
  activeJobs: Job[];
  activeJobsPending: boolean;
  defaultOpen: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const [batchAction, setBatchAction] = useState<BatchKind | null>(null);
  const [batchJobs, setBatchJobs] = useState<Partial<Record<BatchKind, string>>>({});
  const rawAvailable = (chapter: TocChapter) =>
    rawAvailableById.get(chapter.id) ?? chapter.is_available;
  const ready = chapters.filter(
    (chapter) => rawAvailable(chapter) && coverageBySerial.get(chapter.serial)?.ready,
  ).length;
  const summaryReady = chapters.filter((chapter) => {
    if (!rawAvailable(chapter)) return false;
    const cov = coverageBySerial.get(chapter.serial);
    return Boolean(cov?.summary_ready ?? cov?.ready);
  }).length;
  const stored = chapters.filter(rawAvailable).length;
  const missing = chapters.length - stored;
  const translated = chapters.filter((chapter) => {
    if (!rawAvailable(chapter)) return false;
    const cov = coverageBySerial.get(chapter.serial);
    return Boolean(cov?.translated || cov?.native);
  }).length;
  const translatable = chapters.filter((chapter) => {
    if (!rawAvailable(chapter)) return false;
    const cov = coverageBySerial.get(chapter.serial);
    return Boolean(cov && !cov.translated && !cov.native);
  }).length;
  const activeProfile = summaryProfile || profiles[0] || "";
  const serverBatchJobs: Partial<Record<BatchKind, string>> = {
    fetch: activeBatchJobId(activeJobs, "fetch", chapters, language, activeProfile),
    translate: activeBatchJobId(activeJobs, "translate", chapters, language, activeProfile),
    summarize: activeBatchJobId(activeJobs, "summarize", chapters, language, activeProfile),
    narrate: activeBatchJobId(activeJobs, "narrate", chapters, language, activeProfile),
  };
  const lockedJob = (kind: BatchKind) => batchJobs[kind] ?? serverBatchJobs[kind];
  const summarized = chapters.filter((chapter) => {
    if (!rawAvailable(chapter)) return false;
    const cov = coverageBySerial.get(chapter.serial);
    return Boolean(
      (cov?.summary_ready ?? cov?.ready) &&
        activeProfile &&
        cov.summaries.includes(activeProfile),
    );
  }).length;
  const narrated = chapters.filter((chapter) => {
    if (!rawAvailable(chapter)) return false;
    return Boolean(coverageBySerial.get(chapter.serial)?.narrations.length);
  }).length;
  const busy = batchAction !== null || pending !== null;

  function clearBatchJob(kind: BatchKind) {
    setBatchJobs((current) => {
      if (!current[kind]) return current;
      const next = { ...current };
      delete next[kind];
      return next;
    });
  }

  async function runBatch(kind: BatchKind, action: (chapters: TocChapter[]) => Promise<Job | null>) {
    if (busy || activeJobsPending || lockedJob(kind)) return;
    setBatchAction(kind);
    try {
      const job = await action(chapters);
      if (job?.id) {
        setBatchJobs((current) => ({ ...current, [kind]: job.id }));
      }
    } finally {
      setBatchAction(null);
    }
  }

  return (
    <section className="overflow-hidden rounded-md border border-line bg-paper-soft/50">
      <header className="flex flex-wrap items-center gap-2 px-4 py-2.5">
        <button
          type="button"
          onClick={() => setOpen((current) => !current)}
          aria-expanded={open}
          className="flex min-w-0 flex-1 items-center gap-3 rounded-md text-left transition-colors hover:text-rust-deep"
        >
          <span className="min-w-0 flex-1 font-serif text-base leading-tight tracking-tight">
            Chapters {first} - {last}
          </span>
          <span className="shrink-0 text-[11px] text-ink-faint">
            {formatCount(chapters.length)} chapters{ready ? ` · ${formatCount(ready)} ready` : ""}
          </span>
          {open ? (
            <ChevronUp className="size-4 shrink-0 text-ink-soft" aria-hidden="true" />
          ) : (
            <ChevronDown className="size-4 shrink-0 text-ink-soft" aria-hidden="true" />
          )}
        </button>
        <div className="flex flex-wrap items-center gap-1.5">
          {missing > 0 ? (
            <BatchButton
              icon={<Download className="size-3" aria-hidden="true" />}
              label={stored === 0 ? "Download all" : "Download remaining"}
              title={`Fetch ${formatCount(missing)} missing chapters`}
              loading={batchAction === "fetch" || Boolean(lockedJob("fetch"))}
              disabled={busy || activeJobsPending || Boolean(lockedJob("fetch"))}
              onClick={() => void runBatch("fetch", onFetchBatch)}
            />
          ) : null}
          {canTranslate && language && translatable > 0 ? (
            <BatchButton
              icon={<Languages className="size-3" aria-hidden="true" />}
              label={translated === 0 ? "Translate all" : "Translate remaining"}
              title={`Translate ${formatCount(translatable)} chapters into ${languageLabel(language)}`}
              loading={batchAction === "translate" || Boolean(lockedJob("translate"))}
              disabled={busy || activeJobsPending || Boolean(lockedJob("translate"))}
              onClick={() => void runBatch("translate", onTranslateBatch)}
            />
          ) : null}
          {activeProfile && summarized < summaryReady ? (
            <BatchButton
              icon={<Sparkles className="size-3" aria-hidden="true" />}
              label={summarized === 0 ? "Summarize all" : "Summarize remaining"}
              title={`Create ${activeProfile} summaries for ${formatCount(summaryReady - summarized)} chapters`}
              loading={batchAction === "summarize" || Boolean(lockedJob("summarize"))}
              disabled={busy || activeJobsPending || Boolean(lockedJob("summarize"))}
              onClick={() => void runBatch("summarize", onSummarizeBatch)}
            />
          ) : null}
          {narrated < ready ? (
            <BatchButton
              icon={<Headphones className="size-3" aria-hidden="true" />}
              label={narrated === 0 ? "Narrate all" : "Narrate remaining"}
              title={`Create audio for ${formatCount(ready - narrated)} chapters`}
              loading={batchAction === "narrate" || Boolean(lockedJob("narrate"))}
              disabled={busy || activeJobsPending || Boolean(lockedJob("narrate"))}
              onClick={() => void runBatch("narrate", onNarrateBatch)}
            />
          ) : null}
        </div>
      </header>

      {open ? (
        <div className="grid gap-2 border-t border-line/70 px-3 py-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {onEstimate ? (
            <div className="col-span-full flex justify-end pb-1">
              <button
                type="button"
                onClick={() => onEstimate({ from: first, to: last })}
                className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
                aria-label={`Estimate tokens for chapters ${first} to ${last}`}
              >
                <Calculator className="size-3" aria-hidden="true" />
                Estimate chapters {first}-{last}
              </button>
            </div>
          ) : null}
          {chapters.map((chapter) => {
            const available = rawAvailableById.get(chapter.id) ?? chapter.is_available;
            const cov = coverageBySerial.get(chapter.serial);
            const state = chapterState({ ...chapter, is_available: available });
            const fetchKey = `${chapter.id}:fetch`;
            const translateKey = `${chapter.id}:translate`;
            const summarizeKey = `${chapter.id}:summarize`;
            const narrateKey = `${chapter.id}:narrate`;
            const narrateProfile =
              summaryProfile && cov?.summaries.includes(summaryProfile)
                ? summaryProfile
                : (cov?.summaries[0] ?? "");
            const narrateSummaryKey = `${chapter.id}:narrate-summary-${narrateProfile}`;
            return (
              <div
                key={chapter.id}
                className="min-w-0 rounded-md border border-line/60 bg-paper px-3 py-2.5 transition-colors hover:border-line hover:bg-paper-deep/20"
              >
                <div className="flex min-w-0 flex-col gap-2">
                  <div className="flex min-w-0 items-start gap-2">
                    <span className="shrink-0 rounded bg-paper-deep px-1.5 py-0.5 font-mono text-[10px] text-rust/80">
                      #{chapter.serial}
                    </span>
                    <div className="min-w-0 flex-1">
                      {available && novelId ? (
                        <Link
                          to={readerPath(novelId, chapter.serial)}
                          className="line-clamp-2 text-[13px] leading-snug underline decoration-line decoration-dotted underline-offset-4 hover:text-rust-deep"
                          title={`Read ${chapter.title}`}
                        >
                          {chapter.title}
                        </Link>
                      ) : (
                        <span
                          className="line-clamp-2 text-[13px] leading-snug text-ink-soft"
                          title={`${chapter.title} · ${state.label}`}
                        >
                          {chapter.title}
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
                  <span
                    className={cn(
                      "rounded border px-1.5 py-0.5 text-[9px] uppercase tracking-wide",
                      state.className,
                    )}
                  >
                    {state.label}
                  </span>
                  <CoverageBadges cov={cov} language={language} />
                  </div>
                  <span className="flex shrink-0 items-center gap-0.5">
                  {!available ? (
                    <button
                      type="button"
                      onClick={() => onFetch(chapter)}
                      disabled={pending !== null}
                      className="rounded p-1 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
                      title="Fetch this chapter"
                      aria-label={`Fetch ${chapter.title}`}
                    >
                      {pending === fetchKey ? (
                        <Spinner className="size-3" />
                      ) : (
                        <Download className="size-3" aria-hidden="true" />
                      )}
                    </button>
                  ) : null}
                  {canTranslate && language && available && cov && !cov.translated && !cov.native ? (
                    <button
                      type="button"
                      onClick={() => onTranslate(chapter)}
                      disabled={pending !== null}
                      className="rounded p-1 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
                      title={`Translate to ${languageLabel(language)}`}
                      aria-label={`Translate ${chapter.title}`}
                    >
                      {pending === translateKey ? (
                        <Spinner className="size-3" />
                      ) : (
                        <Languages className="size-3" aria-hidden="true" />
                      )}
                    </button>
                  ) : null}
                  {(cov?.summary_ready ?? cov?.ready) && profiles.length > 0 ? (
                    <button
                      type="button"
                      onClick={() => onSummarize(chapter)}
                      disabled={pending !== null}
                      className="rounded p-1 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
                      title={`${
                        cov.summaries.includes(summaryProfile) ? "Regenerate" : "Create"
                      } ${summaryProfile || "summary"} summary in ${languageLabel(aiLanguage)}`}
                      aria-label={`Summarize ${chapter.title}`}
                    >
                      {pending === summarizeKey ? (
                        <Spinner className="size-3" />
                      ) : (
                        <Sparkles className="size-3" aria-hidden="true" />
                      )}
                    </button>
                  ) : null}
                  {cov?.ready ? (
                    <button
                      type="button"
                      onClick={() => onNarrate(chapter)}
                      disabled={pending !== null}
                      className="rounded p-1 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
                      title={`Narrate this chapter in ${languageLabel(aiLanguage)}`}
                      aria-label={`Narrate ${chapter.title}`}
                    >
                      {pending === narrateKey ? (
                        <Spinner className="size-3" />
                      ) : (
                        <Headphones className="size-3" aria-hidden="true" />
                      )}
                    </button>
                  ) : null}
                  {cov?.ready && narrateProfile ? (
                    <button
                      type="button"
                      onClick={() => onNarrateSummary(chapter, narrateProfile)}
                      disabled={pending !== null}
                      className="rounded p-1 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
                      title={`Narrate the ${narrateProfile} summary in ${languageLabel(aiLanguage)}`}
                      aria-label={`Narrate the ${narrateProfile} summary of ${chapter.title}`}
                    >
                      {pending === narrateSummaryKey ? (
                        <Spinner className="size-3" />
                      ) : (
                        <Volume2 className="size-3" aria-hidden="true" />
                      )}
                    </button>
                  ) : null}
                  {chapter.url ? (
                    <a
                      href={chapter.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="rounded p-1 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
                      aria-label={`Open source page for ${chapter.title}`}
                      title="Open source page"
                    >
                      <ExternalLink className="size-3" aria-hidden="true" />
                    </a>
                  ) : null}
                  </span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      ) : null}
      {batchJobs.fetch ? (
        <JobWatcher jobId={batchJobs.fetch} onDone={() => clearBatchJob("fetch")} />
      ) : null}
      {batchJobs.translate ? (
        <JobWatcher jobId={batchJobs.translate} onDone={() => clearBatchJob("translate")} />
      ) : null}
      {batchJobs.summarize ? (
        <JobWatcher jobId={batchJobs.summarize} onDone={() => clearBatchJob("summarize")} />
      ) : null}
      {batchJobs.narrate ? (
        <JobWatcher jobId={batchJobs.narrate} onDone={() => clearBatchJob("narrate")} />
      ) : null}
    </section>
  );
}

function JobWatcher({
  jobId,
  onDone,
}: {
  jobId: string;
  onDone: (jobId: string) => void;
}) {
  const job = useJob(jobId);
  const done = Boolean(job.data?.is_done);

  useEffect(() => {
    if (done) onDone(jobId);
  }, [done, jobId, onDone]);

  return null;
}

function TabButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      role="tab"
      aria-selected={active}
      className={cn(
        "relative inline-flex h-11 items-center gap-2 px-1 text-sm transition-colors",
        active ? "text-ink" : "text-ink-faint hover:text-ink",
      )}
    >
      {children}
      <span
        className={cn(
          "absolute inset-x-0 bottom-0 h-0.5 rounded-full",
          active ? "bg-rust" : "bg-transparent",
        )}
      />
    </button>
  );
}

export function NovelPage() {
  const { novelId } = useParams<{ novelId: string }>();
  const { user, token } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const isAdmin = user?.role === "admin";
  const tab = parseTab(searchParams.get("tab"), isAdmin);
  const language = searchParams.get("language") ?? "";

  const detail = useNovelDetail(novelId, language || null);
  const toc = useNovelToc(novelId, language || null);
  const rawToc = useNovelToc(novelId, null);
  const languages = useNovelLanguages(novelId);
  const coverage = useNovelCoverage(novelId, language || null);
  const glossaries = useNovelGlossaries(novelId);
  const artifacts = useNovelArtifacts(novelId);
  const recommended = useNovelRecommended(novelId);
  const enabledFormats = useEnabledFormats();
  const glossaryLanguage = language || coverage.data?.language || "en";
  const glossaryJob = useGlossaryJob(novelId, glossaryLanguage);
  const jobs = useJobs(
    { userId: user?.id, limit: 100, offset: 0 },
    tab === "jobs" && Boolean(user?.id),
  );
  const activeJobs = useActiveJobs(user?.id);

  const fetchMissing = useFetchMissingChapters(novelId ?? "");
  const fetchLatest = useFetchLatest(novelId ?? "");
  const translateChapters = useTranslateChapters();
  const translateDetails = useTranslateNovelDetails(novelId ?? "");
  const fetchChapter = useFetchChapter();
  const fetchChapters = useFetchChapters();
  const translateChapter = useTranslateChapter();
  const summarizeChapters = useSummarizeChapters();
  const narrateChapters = useNarrateChapters();
  const makeArtifact = useMakeArtifact(novelId ?? "");
  const deleteNovel = useDeleteNovel(novelId ?? "");
  const summarizeChapter = useSummarizeChapter();
  const narrateChapter = useNarrateChapter();

  const [libraryOpen, setLibraryOpen] = useState(false);
  const [translateOpen, setTranslateOpen] = useState(false);
  const [estimateRange, setEstimateRange] = useState<{ from: number; to: number } | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [pendingChapter, setPendingChapter] = useState<string | null>(null);
  const [watchedJobIds, setWatchedJobIds] = useState<string[]>([]);
  const [artifactFormat, setArtifactFormat] = useState("epub");
  const wasBuildingGlossary = useRef(false);

  const glossaryTerms = glossaries.data?.[glossaryLanguage] ?? {};
  const glossaryJobDetailsOnly = Boolean(glossaryJob.data?.extra?.details_only);
  const coverageProfiles = coverage.data?.profiles ?? [];
  const activeSummaryProfile = coverageProfiles[0] ?? "";
  const formats = enabledFormats.data ?? [];
  const activeArtifactFormat = formats.includes(artifactFormat)
    ? artifactFormat
    : (formats[0] ?? "");

  useEffect(() => {
    const job = glossaryJob.data;
    if (job && !job.is_done) {
      wasBuildingGlossary.current = true;
      return;
    }
    if (wasBuildingGlossary.current) {
      wasBuildingGlossary.current = false;
      void glossaries.refetch();
    }
  }, [glossaryJob.data, glossaries.refetch]);

  function setParam(name: string, value: string | null) {
    const next = new URLSearchParams(searchParams);
    if (!value) next.delete(name);
    else next.set(name, value);
    setSearchParams(next);
  }

  // A Chinese novel opens in the saved display language when an English
  // translation exists. The ref resets per novel, so the default applies to
  // each novel instead of staying decided by the first one.
  const preferredFor = useRef<string | null>(null);
  useEffect(() => {
    if (!novelId || language) return;
    if (preferredFor.current === novelId) return;
    if (loadMetadataLanguage() !== "en") return;
    const source = (detail.data?.language ?? "").toLowerCase();
    if (!source.startsWith("zh")) return;
    if (!languages.data?.some((code) => String(code) === "en")) return;
    preferredFor.current = novelId;
    const next = new URLSearchParams(searchParams);
    next.set("language", "en");
    setSearchParams(next, { replace: true });
  }, [novelId, language, detail.data?.language, languages.data, searchParams, setSearchParams]);

  function openEstimate(range: { from: number; to: number }) {
    setEstimateRange(range);
    setParam("tab", "estimate");
  }

  const refreshWorkspace = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: workspaceKeys.all });
  }, [queryClient]);

  const handleJobDone = useCallback(
    (jobId: string) => {
      setWatchedJobIds((ids) => ids.filter((id) => id !== jobId));
      refreshWorkspace();
    },
    [refreshWorkspace],
  );

  function watchJob(job: Job) {
    const jobId = job.id;
    if (!jobId) return;
    if (job.is_done) {
      refreshWorkspace();
      return;
    }
    setWatchedJobIds((ids) => (ids.includes(jobId) ? ids : [...ids, jobId]));
  }

  function announceJob(job: Job, message: string) {
    watchJob(job);
    toast.success(message, {
      action: job.id
        ? { label: "View job", onClick: () => navigate(`/job/${job.id}`) }
        : undefined,
    });
  }

  function showError(cause: unknown, fallback: string) {
    toast.error(errorText(cause, fallback));
  }

  function runFetchMissing() {
    fetchMissing.mutate(undefined, {
      onSuccess: (job) => announceJob(job, "Fetch queued for missing chapters"),
      onError: (cause) => showError(cause, "Could not queue the fetch"),
    });
  }

  function runFetchLatest() {
    fetchLatest.mutate(undefined, {
      onSuccess: (job) => announceJob(job, "Fetch-latest job queued"),
      onError: (cause) => showError(cause, "Could not queue the fetch"),
    });
  }

  function runTranslateMissing() {
    if (!canTranslate) return;
    const missing = (coverage.data?.missing_translation ?? []).filter((chapter) =>
      storedChapterIds.has(chapter.id),
    );
    if (!missing.length || !coverage.data) return;
    translateChapters.mutate(
      { chapters: missing.map((chapter) => chapter.id), language: coverage.data.language },
      {
        onSuccess: (job) => {
          setTranslateOpen(false);
          announceJob(job, `Translation queued for ${missing.length} chapters`);
        },
        onError: (cause) => {
          setTranslateOpen(false);
          showError(cause, "Could not queue the translation");
        },
      },
    );
  }

  function runTranslateDetails() {
    if (!canTranslate || !language) return;
    translateDetails.mutate(
      { language },
      {
        onSuccess: (job) =>
          announceJob(job, `Novel details queued for translation into ${languageLabel(language)}`),
        onError: (cause) => showError(cause, "Could not queue the detail translation"),
      },
    );
  }

  function runMakeArtifact() {
    if (!activeArtifactFormat) return;
    makeArtifact.mutate(
      { format: activeArtifactFormat, language: language || null },
      {
        onSuccess: (job) =>
          announceJob(job, `${formatLabel(activeArtifactFormat)} build queued`),
        onError: (cause) => showError(cause, "Could not start the artifact build"),
      },
    );
  }

  function runFetchChapter(chapter: TocChapter) {
    if (!chapter.id || pendingChapter) return;
    const key = `${chapter.id}:fetch`;
    setPendingChapter(key);
    fetchChapter.mutate(chapter.id, {
      onSuccess: (job) => announceJob(job, `Fetch queued for chapter ${chapter.serial}`),
      onError: (cause) => showError(cause, "Could not queue the chapter fetch"),
      onSettled: () => setPendingChapter(null),
    });
  }

  async function runFetchBatch(chapters: TocChapter[]): Promise<Job | null> {
    const targets = chapters.filter(
      (chapter) => chapter.id && !(rawAvailableById.get(chapter.id) ?? chapter.is_available),
    );
    if (!targets.length) return null;
    try {
      const job = await fetchChapters.mutateAsync(
        targets.map((chapter) => chapter.id).filter(Boolean),
      );
      announceJob(job, `Fetch queued for ${targets.length} chapters`);
      return job;
    } catch (cause) {
      showError(cause, "Could not queue the chapter downloads");
      return null;
    }
  }

  async function runTranslateBatch(chapters: TocChapter[]): Promise<Job | null> {
    if (!canTranslate || !coverageData?.language) return null;
    const targets = chapters.filter((chapter) => {
      if (!chapter.id) return false;
      if (!(rawAvailableById.get(chapter.id) ?? chapter.is_available)) return false;
      const cov = coverageBySerial.get(chapter.serial);
      return Boolean(cov && !cov.translated && !cov.native);
    });
    if (!targets.length) return null;
    try {
      const job = await translateChapters.mutateAsync({
        chapters: targets.map((chapter) => chapter.id).filter(Boolean),
        language: coverageData.language,
      });
      announceJob(job, `Translation queued for ${targets.length} chapters`);
      return job;
    } catch (cause) {
      showError(cause, "Could not queue the chapter translations");
      return null;
    }
  }

  async function runSummarizeBatch(chapters: TocChapter[]): Promise<Job | null> {
    const profile = activeSummaryProfile || coverageProfiles[0] || "";
    if (!profile) return null;
    const targets = chapters.filter((chapter) => {
      if (!chapter.id) return false;
      const cov = coverageBySerial.get(chapter.serial);
      return Boolean((cov?.summary_ready ?? cov?.ready) && !cov.summaries.includes(profile));
    });
    if (!targets.length) return null;
    try {
      const job = await summarizeChapters.mutateAsync({
        chapters: targets.map((chapter) => chapter.id).filter(Boolean),
        profile,
        language: targetLanguage,
      });
      announceJob(job, `Summary queued for ${targets.length} chapters`);
      return job;
    } catch (cause) {
      showError(cause, "Could not queue the chapter summaries");
      return null;
    }
  }

  async function runNarrateBatch(chapters: TocChapter[]): Promise<Job | null> {
    const targets = chapters.filter((chapter) => {
      if (!chapter.id) return false;
      const cov = coverageBySerial.get(chapter.serial);
      return Boolean(cov?.ready && cov.narrations.length === 0);
    });
    if (!targets.length) return null;
    try {
      const job = await narrateChapters.mutateAsync({
        chapters: targets.map((chapter) => chapter.id).filter(Boolean),
        language: targetLanguage,
      });
      announceJob(job, `Audio queued for ${targets.length} chapters`);
      return job;
    } catch (cause) {
      showError(cause, "Could not queue the chapter audio");
      return null;
    }
  }

  function runTranslateChapter(chapter: TocChapter) {
    if (!canTranslate || !chapter.id || !language || pendingChapter) return;
    const key = `${chapter.id}:translate`;
    setPendingChapter(key);
    translateChapter.mutate(
      { chapterId: chapter.id, language },
      {
        onSuccess: (job) => announceJob(job, `Translation queued for chapter ${chapter.serial}`),
        onError: (cause) => showError(cause, "Could not queue the chapter translation"),
        onSettled: () => setPendingChapter(null),
      },
    );
  }

  function runSummarizeChapter(chapter: TocChapter) {
    if (!chapter.id || pendingChapter) return;
    const target = coverage.data?.language ?? (language || "en");
    const redo = Boolean(
      coverageBySerial.get(chapter.serial)?.summaries.includes(activeSummaryProfile),
    );
    const key = `${chapter.id}:summarize`;
    setPendingChapter(key);
    summarizeChapter.mutate(
      {
        chapterId: chapter.id,
        profile: activeSummaryProfile || undefined,
        language: target,
        redo,
      },
      {
        onSuccess: (job) =>
          announceJob(
            job,
            `${redo ? "Summary refresh" : "Summary"} queued for chapter ${chapter.serial}`,
          ),
        onError: (cause) => showError(cause, "Could not queue the summary"),
        onSettled: () => setPendingChapter(null),
      },
    );
  }

  function runNarrateChapter(chapter: TocChapter, source: "full" | "summary", profile = "") {
    if (!chapter.id || pendingChapter) return;
    const target = coverage.data?.language ?? (language || "en");
    const key =
      source === "summary"
        ? `${chapter.id}:narrate-summary-${profile}`
        : `${chapter.id}:narrate`;
    setPendingChapter(key);
    narrateChapter.mutate(
      {
        chapterId: chapter.id,
        source,
        profile: source === "summary" ? profile : undefined,
        language: target,
      },
      {
        onSuccess: (job) =>
          announceJob(
            job,
            `${source === "summary" ? "Summary narration" : "Narration"} queued for chapter ${chapter.serial}`,
          ),
        onError: (cause) => showError(cause, "Could not queue the narration"),
        onSettled: () => setPendingChapter(null),
      },
    );
  }

  function runDelete() {
    if (!novelId) return;
    deleteNovel.mutate(undefined, {
      onSuccess: () => {
        setDeleteOpen(false);
        toast.success("Novel deleted");
        navigate("/novels");
      },
      onError: (cause) => {
        setDeleteOpen(false);
        showError(cause, "Could not delete the novel");
      },
    });
  }

  if (!novelId) {
    return (
      <div className="mx-auto max-w-3xl rounded-lg border border-dashed border-line px-6 py-12 text-center">
        <p className="font-serif text-xl">Novel not found</p>
        <Link to="/novels" className="mt-3 inline-block text-sm text-rust-deep underline">
          Back to novels
        </Link>
      </div>
    );
  }

  if (detail.isPending) {
    return (
      <div className="mx-auto flex max-w-6xl items-center gap-2 py-12 text-sm text-ink-soft">
        <Spinner className="text-rust" />
        Loading novel…
      </div>
    );
  }

  if (detail.isError || !detail.data) {
    return (
      <div className="mx-auto max-w-3xl">
        <Link
          to="/novels"
          className="inline-flex items-center gap-1.5 text-xs text-ink-soft hover:text-ink"
        >
          <ArrowLeft className="size-3.5" aria-hidden="true" />
          All novels
        </Link>
        <div className="mt-6 rounded-lg border border-rust/30 bg-rust/5 p-6">
          <h1 className="font-serif text-xl">This novel is not available</h1>
          <p className="mt-2 text-sm leading-relaxed text-rust-deep">
            {errorText(detail.error, "It may have been removed, or the link may be wrong.")}
          </p>
          <Button variant="quiet" className="mt-4 h-9 text-xs" onClick={() => detail.refetch()}>
            Try again
          </Button>
        </div>
      </div>
    );
  }

  const data: Novel = detail.data;
  const tocData: NovelToc | undefined = toc.data;
  const allChapters = tocData?.chapters ?? [];
  const chapterCount = tocData ? allChapters.length : data.chapter_count;
  const translatedLanguages = new Set(languages.data ?? []);
  const ownLanguage = (data.language ?? "").toLowerCase();
  const canTranslate = ownLanguage === "zh" || ownLanguage.startsWith("zh-");
  const coverageData = coverage.data;
  const targetLanguage = coverageData?.language ?? (language || "en");
  const coverageBySerial = new Map<number, CoverageChapter>(
    coverageData?.chapters.map((chapter) => [chapter.serial, chapter]) ?? [],
  );
  const rawAvailableById = new Map<string, boolean>(
    (rawToc.data?.chapters ?? []).map((chapter) => [chapter.id, chapter.is_available]),
  );
  const storedChapters = allChapters.filter(
    (chapter) => rawAvailableById.get(chapter.id) ?? chapter.is_available,
  );
  const storedChapterIds = new Set(storedChapters.map((chapter) => chapter.id));
  const readChapter = language
    ? allChapters.find((chapter) => coverageBySerial.get(chapter.serial)?.ready)
    : storedChapters[0];
  const missingTranslatable = (coverageData?.missing_translation ?? []).filter((chapter) =>
    storedChapterIds.has(chapter.id),
  );
  // Chapters are one flat list, shown in 100-chapter batches. Volumes from the
  // source are not a separate browsing level. (No hooks here: this runs after
  // the page's early returns.)
  const orderedChapters = [...allChapters].sort((a, b) => a.serial - b.serial);
  const chapterBatches: Array<{ first: number; last: number; chapters: TocChapter[] }> = [];
  for (let index = 0; index < orderedChapters.length; index += CHAPTER_BATCH) {
    const slice = orderedChapters.slice(index, index + CHAPTER_BATCH);
    chapterBatches.push({
      first: slice[0].serial,
      last: slice[slice.length - 1].serial,
      chapters: slice,
    });
  }
  const latestChapters = [...allChapters]
    .sort((a, b) => b.serial - a.serial)
    .slice(0, LATEST_COUNT);
  // The calculator starts from the same range the bulk actions target: the
  // missing translations when there are any, otherwise the stored chapters.
  const fallbackEstimateRange = serialRange(
    (missingTranslatable.length ? missingTranslatable : storedChapters).map(
      (chapter) => chapter.serial,
    ),
  );
  const calculatorRange = estimateRange ?? fallbackEstimateRange;
  const estimateChapters = allChapters.map((chapter) => ({
    serial: chapter.serial,
    is_available: rawAvailableById.get(chapter.id) ?? chapter.is_available,
  }));

  function openEstimateSelection() {
    if (fallbackEstimateRange) openEstimate(fallbackEstimateRange);
  }

  const novelJobs = (jobs.data?.items ?? []).filter((job) => jobBelongsToNovel(job, novelId));
  const glossaryBusy = Boolean(glossaryJob.data && isActiveJob(glossaryJob.data));
  const missingCount = coverageData?.totals.missing ?? 0;
  return (
    <div className="mx-auto max-w-7xl">
      <Link
        to="/novels"
        className="inline-flex items-center gap-1.5 text-xs text-ink-soft hover:text-ink"
      >
        <ArrowLeft className="size-3.5" aria-hidden="true" />
        All novels
      </Link>

      <header className="mt-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={data.url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 rounded-full border border-line bg-paper-soft px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide text-ink-soft hover:border-ink/30 hover:text-ink"
            >
              {data.domain}
              <ExternalLink className="size-2.5" aria-hidden="true" />
            </a>
            {data.manga ? (
              <span className="rounded-full bg-ink/80 px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide text-paper-soft">
                Manga
              </span>
            ) : null}
            {data.mtl ? (
              <span className="rounded-full bg-ink/80 px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide text-paper-soft">
                MTL
              </span>
            ) : null}
            <span className="text-[11px] text-ink-faint">updated {relativeTime(data.updated_at)}</span>
          </div>

          <h1 className="mt-3 font-serif text-4xl leading-tight tracking-tight md:text-5xl">
            {data.title}
          </h1>
          <p className="mt-2 text-sm text-ink-soft">
            {data.authors?.trim() || "Unknown author"} · {languageLabel(data.language)}
          </p>

          {data.tags.length > 0 ? (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {data.tags.map((tag) => (
                <Link
                  key={tag}
                  to={`/novels?tag=${encodeURIComponent(tag)}`}
                  className="inline-flex items-center gap-1 rounded-full border border-line bg-paper px-2 py-0.5 text-[10px] text-ink-faint transition-colors hover:border-rust/30 hover:text-rust-deep"
                >
                  <Tag className="size-2.5" aria-hidden="true" />
                  {tag}
                </Link>
              ))}
            </div>
          ) : null}

          <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-ink-faint">
            <span>{formatCount(chapterCount)} chapters</span>
            <span>{formatCount(data.popularity)} popularity</span>
          </div>

          <div className="mt-5 flex flex-wrap items-end gap-3">
            {readChapter && data.id ? (
              <Link
                to={readerPath(data.id, readChapter.serial)}
                className="inline-flex h-10 items-center gap-1.5 rounded-md bg-ink px-4 text-sm font-medium text-paper-soft transition-colors hover:bg-rust-deep"
              >
                <BookOpen className="size-4" aria-hidden="true" />
                Start reading
              </Link>
            ) : null}
            <Button variant="quiet" onClick={() => setLibraryOpen(true)}>
              <BookPlus className="size-4" aria-hidden="true" />
              Add to library
            </Button>
            <Button
              variant="quiet"
              onClick={runFetchMissing}
              disabled={fetchMissing.isPending}
            >
              {fetchMissing.isPending ? (
                <Spinner className="size-4" />
              ) : (
                <Download className="size-4" aria-hidden="true" />
              )}
              Fetch missing
            </Button>
            {canTranslate ? (
              <div className="space-y-1.5">
                <span className="block text-xs font-medium tracking-wide text-ink-soft">
                  Language
                </span>
                <div
                  role="group"
                  aria-label="Text language"
                  className="inline-flex h-10 rounded-md border border-line bg-paper-soft p-1"
                >
                  <button
                    type="button"
                    aria-pressed={!language}
                    onClick={() => {
                      preferredFor.current = novelId ?? null;
                      saveMetadataLanguage("original");
                      setParam("language", null);
                    }}
                    className={cn(
                      "rounded px-3 text-sm transition-colors",
                      !language ? "bg-ink text-paper-soft" : "text-ink-soft hover:text-ink",
                    )}
                  >
                    Chinese
                  </button>
                  <button
                    type="button"
                    aria-pressed={language === "en"}
                    onClick={() => {
                      preferredFor.current = novelId ?? null;
                      saveMetadataLanguage("en");
                      setParam("language", "en");
                    }}
                    className={cn(
                      "rounded px-3 text-sm transition-colors",
                      language === "en" ? "bg-ink text-paper-soft" : "text-ink-soft hover:text-ink",
                    )}
                  >
                    English
                  </button>
                </div>
              </div>
            ) : null}
            {canTranslate && language && !translatedLanguages.has(language) ? (
              <Button
                variant="quiet"
                className="h-10 text-xs"
                onClick={runTranslateDetails}
                disabled={translateDetails.isPending}
              >
                {translateDetails.isPending ? (
                  <Spinner className="size-3.5" />
                ) : (
                  <Languages className="size-3.5" aria-hidden="true" />
                )}
                Translate details
              </Button>
            ) : null}
          </div>
        </div>
      </header>

      <p className="mt-6 max-w-4xl whitespace-pre-line text-sm leading-relaxed text-ink-soft">
        {data.synopsis?.trim() || "No synopsis yet. Fetch the novel again to refresh its metadata."}
      </p>

      <div className="mt-7">
        {!language ? (
          toc.isPending ? (
            <div className="flex items-center gap-2 rounded-lg border border-line bg-paper-soft/60 p-4 text-sm text-ink-soft">
              <Spinner className="text-rust" />
              Checking stored chapters…
            </div>
          ) : toc.isError ? (
            <div className="rounded-lg border border-rust/30 bg-rust/5 p-4">
              <p className="text-sm text-rust-deep">
                {errorText(toc.error, "Could not load the table of contents.")}
              </p>
              <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={() => toc.refetch()}>
                Try again
              </Button>
            </div>
          ) : (
            <StoredBar stored={storedChapters.length} total={allChapters.length} />
          )
        ) : coverageData ? (
          <CoverageBar
            coverage={coverageData}
            translatable={missingTranslatable.length}
            canTranslate={canTranslate}
            pending={translateChapters.isPending}
            onTranslateMissing={() => setTranslateOpen(true)}
            onEstimate={isAdmin && fallbackEstimateRange ? openEstimateSelection : undefined}
          />
        ) : coverage.isError ? (
          <div className="rounded-lg border border-rust/30 bg-rust/5 p-4 text-sm text-rust-deep">
            {errorText(coverage.error, "Could not load chapter coverage.")}
          </div>
        ) : (
          <div className="flex items-center gap-2 rounded-lg border border-line bg-paper-soft/60 p-4 text-sm text-ink-soft">
            <Spinner className="text-rust" />
            Checking chapter coverage…
          </div>
        )}
      </div>

      <div className="mt-7 border-b border-line">
        <div role="tablist" aria-label="Novel workspace" className="flex gap-6 overflow-x-auto">
          <TabButton active={tab === "overview"} onClick={() => setParam("tab", null)}>
            {TAB_LABELS.overview}
          </TabButton>
          <TabButton active={tab === "contents"} onClick={() => setParam("tab", "contents")}>
            {TAB_LABELS.contents}
            <span className="text-[10px] text-ink-faint">{formatCount(chapterCount)}</span>
          </TabButton>
          {isAdmin ? (
            <TabButton active={tab === "estimate"} onClick={() => setParam("tab", "estimate")}>
              {TAB_LABELS.estimate}
            </TabButton>
          ) : null}
          <TabButton active={tab === "glossary"} onClick={() => setParam("tab", "glossary")}>
            {TAB_LABELS.glossary}
          </TabButton>
          <TabButton active={tab === "jobs"} onClick={() => setParam("tab", "jobs")}>
            {TAB_LABELS.jobs}
          </TabButton>
          <TabButton active={tab === "artifacts"} onClick={() => setParam("tab", "artifacts")}>
            {TAB_LABELS.artifacts}
          </TabButton>
        </div>
      </div>

      <div className="mt-6">
        {tab === "contents" ? (
          toc.isPending ? (
            <div className="flex items-center gap-2 py-8 text-sm text-ink-soft">
              <Spinner className="text-rust" />
              Loading the table of contents…
            </div>
          ) : toc.isError ? (
            <div className="rounded-lg border border-rust/30 bg-rust/5 p-5">
              <p className="text-sm text-rust-deep">
                {errorText(toc.error, "Could not load the table of contents.")}
              </p>
              <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={() => toc.refetch()}>
                Try again
              </Button>
            </div>
          ) : allChapters.length === 0 ? (
            <div className="rounded-lg border border-dashed border-line px-6 py-12 text-center">
              <ListTree className="mx-auto size-7 text-ink-faint" aria-hidden="true" />
              <h2 className="mt-3 font-serif text-xl">No chapters yet</h2>
              <p className="mx-auto mt-2 max-w-md text-sm text-ink-soft">
                Fetch the novel again or use fetch-missing to pull its table of contents.
              </p>
            </div>
          ) : (
            <div className="space-y-7">
              <section>
                <h2 className="flex items-center gap-2 font-serif text-lg tracking-tight">
                  <span className="h-4 w-0.5 rounded-full bg-rust" aria-hidden="true" />
                  Latest release
                </h2>
                <ul className="mt-2 space-y-1">
                  {latestChapters.map((chapter) => {
                    const rawAvailable = rawAvailableById.get(chapter.id) ?? chapter.is_available;
                    return (
                      <li
                        key={chapter.id}
                        className="flex items-baseline gap-2 rounded-md border border-line/70 bg-paper-soft/50 px-3 py-1.5"
                      >
                        <span className="w-11 shrink-0 font-mono text-[11px] text-rust/80">
                          #{chapter.serial}
                        </span>
                        {rawAvailable && data.id ? (
                          <Link
                            to={readerPath(data.id, chapter.serial)}
                            className="min-w-0 flex-1 truncate text-[13px] underline decoration-line decoration-dotted underline-offset-4 hover:text-rust-deep"
                          >
                            {chapter.title}
                          </Link>
                        ) : (
                          <span className="min-w-0 flex-1 truncate text-[13px] text-ink-soft">
                            {chapter.title}
                          </span>
                        )}
                        <span className="shrink-0 pl-3 text-[11px] text-ink-faint">
                          {relativeTime(chapter.updated_at)}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </section>

              <section>
                <h2 className="flex items-center gap-2 font-serif text-lg tracking-tight">
                  <span className="h-4 w-0.5 rounded-full bg-rust" aria-hidden="true" />
                  Chapters
                </h2>
                <p className="mt-1 text-[11px] text-ink-faint">
                  Summary source:{" "}
                  {SUMMARY_SOURCE_LABELS[coverageData?.summary_source ?? "translation"] ??
                    coverageData?.summary_source}{" "}
                  ·{" "}
                  <Link
                    to="/admin/settings?tab=translator"
                    className="underline underline-offset-2 hover:text-ink"
                  >
                    Settings
                  </Link>
                </p>
                <div className="mt-2 space-y-2">
                  {chapterBatches.map((batch, index) => (
                    <ChapterBatch
                      key={batch.first}
                      defaultOpen={index === chapterBatches.length - 1}
                      novelId={data.id ?? ""}
                      first={batch.first}
                      last={batch.last}
                      chapters={batch.chapters}
                      coverageBySerial={coverageBySerial}
                      rawAvailableById={rawAvailableById}
                      language={language}
                      canTranslate={canTranslate}
                      aiLanguage={targetLanguage}
                      profiles={coverageProfiles}
                      summaryProfile={activeSummaryProfile}
                      onFetch={runFetchChapter}
                      onFetchBatch={runFetchBatch}
                      onTranslate={runTranslateChapter}
                      onTranslateBatch={runTranslateBatch}
                      onSummarize={runSummarizeChapter}
                      onSummarizeBatch={runSummarizeBatch}
                      onNarrateBatch={runNarrateBatch}
                      onNarrate={(chapter) => runNarrateChapter(chapter, "full")}
                      onNarrateSummary={(chapter, profile) =>
                        runNarrateChapter(chapter, "summary", profile)
                      }
                      onEstimate={isAdmin ? openEstimate : undefined}
                      pending={pendingChapter}
                      activeJobs={activeJobs.data?.items ?? []}
                      activeJobsPending={activeJobs.isPending}
                    />
                  ))}
                </div>
              </section>
            </div>
          )
        ) : tab === "estimate" ? (
          <TokenCalculator
            novel={{ id: novelId, title: data.title, chapters: estimateChapters }}
            initialRange={calculatorRange}
          />
        ) : tab === "glossary" ? (
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
            <section className="rounded-lg border border-line bg-paper-soft/60 p-5">
              <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-ink-faint">
                Glossary · {languageLabel(glossaryLanguage)}
              </p>
              <h2 className="mt-2 font-serif text-2xl tracking-tight">Glossary workspace</h2>
              <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-soft">
                Terms, build options, candidate preview and job history now live on their own page.
                This tab keeps a quick summary so the novel page stays focused on reading and
                translation.
              </p>

              <div className="mt-5 grid gap-3 sm:grid-cols-3">
                <div className="rounded-md border border-line bg-paper px-4 py-3">
                  <p className="text-[10px] uppercase tracking-[0.14em] text-ink-faint">
                    Saved terms
                  </p>
                  <p className="mt-1 font-serif text-2xl">
                    {formatCount(Object.keys(glossaryTerms).length)}
                  </p>
                </div>
                <div className="rounded-md border border-line bg-paper px-4 py-3">
                  <p className="text-[10px] uppercase tracking-[0.14em] text-ink-faint">
                    Stale translations
                  </p>
                  <p className="mt-1 font-serif text-2xl">
                    {formatCount(coverage.data?.totals.stale ?? 0)}
                  </p>
                </div>
                <div className="rounded-md border border-line bg-paper px-4 py-3">
                  <p className="text-[10px] uppercase tracking-[0.14em] text-ink-faint">
                    Build state
                  </p>
                  <p className="mt-1 text-sm font-medium text-ink-soft">
                    {glossaryBusy
                      ? glossaryJobDetailsOnly
                        ? "Filling details"
                        : "Building glossary"
                      : Object.keys(glossaryTerms).length > 0
                        ? "Terms ready"
                        : "Not built yet"}
                  </p>
                  {glossaryBusy && glossaryJob.data ? (
                    <p className="mt-1 text-[11px] text-ink-faint">
                      {formatCount(glossaryJob.data.done)} / {formatCount(glossaryJob.data.total)}
                    </p>
                  ) : null}
                </div>
              </div>

              <div className="mt-5 flex flex-wrap gap-2 border-t border-line/80 pt-4">
                <Link
                  to={`/novel/${novelId}/glossary?language=${encodeURIComponent(
                    glossaryLanguage,
                  )}&tab=terms`}
                  className="inline-flex h-10 items-center gap-1.5 rounded-md bg-ink px-4 text-sm font-medium text-paper-soft transition-colors hover:bg-rust-deep"
                >
                  Open glossary
                  <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
                <Link
                  to={`/novel/${novelId}/glossary?language=${encodeURIComponent(
                    glossaryLanguage,
                  )}&tab=build`}
                  className="inline-flex h-10 items-center gap-1.5 rounded-md border border-line bg-paper-soft px-4 text-sm text-ink transition-colors hover:border-ink/40 hover:bg-paper-deep"
                >
                  <Sparkles className="size-4" aria-hidden="true" />
                  Build options
                </Link>
                {glossaryBusy && glossaryJob.data ? (
                  <Link
                    to={`/job/${glossaryJob.data.id}`}
                    className="inline-flex h-10 items-center gap-1.5 rounded-md px-3 text-sm text-rust-deep underline"
                  >
                    View build
                  </Link>
                ) : null}
              </div>
            </section>

            <aside className="rounded-lg border border-line bg-paper-soft/60 p-5">
              <h3 className="font-serif text-xl">What is on the page</h3>
              <ul className="mt-3 space-y-2 text-xs leading-relaxed text-ink-soft">
                <li>Search, add, edit and remove terms, with per-term versions.</li>
                <li>Choose jieba, n-gram or hybrid mining.</li>
                <li>Preview candidates before spending model credits.</li>
                <li>Set chapter limit, candidate cap, frequency floor and model.</li>
                <li>Find and retranslate chapters that use an old term.</li>
                <li>Follow active and finished glossary jobs.</li>
              </ul>
            </aside>
          </div>
        ) : tab === "jobs" ? (
          <section>
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="font-serif text-2xl tracking-tight">Jobs for this novel</h2>
                <p className="mt-1 text-xs text-ink-soft">
                  Fetch, translate, glossary and artifact work started from this novel.
                </p>
              </div>
              <Button variant="quiet" className="h-9 text-xs" onClick={() => jobs.refetch()}>
                <RefreshCw className="size-3.5" aria-hidden="true" />
                Refresh
              </Button>
            </div>

            {jobs.isPending ? (
              <div className="mt-5 flex items-center gap-2 py-8 text-sm text-ink-soft">
                <Spinner className="text-rust" />
                Loading jobs…
              </div>
            ) : jobs.isError ? (
              <div className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-5">
                <p className="text-sm text-rust-deep">
                  {errorText(jobs.error, "Could not load jobs.")}
                </p>
                <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={() => jobs.refetch()}>
                  Try again
                </Button>
              </div>
            ) : novelJobs.length === 0 ? (
              <div className="mt-5 rounded-lg border border-dashed border-line px-6 py-12 text-center">
                <Clock3 className="mx-auto size-7 text-ink-faint" aria-hidden="true" />
                <h3 className="mt-3 font-serif text-xl">No jobs for this novel yet</h3>
                <p className="mx-auto mt-2 max-w-md text-sm text-ink-soft">
                  Fetching, translating or building an artifact will show up here.
                </p>
              </div>
            ) : (
              <div className="mt-5 space-y-3">
                {novelJobs.map((job) => (
                  <JobCard key={job.id} job={job} compact />
                ))}
              </div>
            )}
          </section>
        ) : tab === "artifacts" ? (
          <div className="space-y-5">
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_19rem]">
            <section>
              <h2 className="font-serif text-2xl tracking-tight">Artifacts</h2>
              <p className="mt-1 text-xs text-ink-soft">
                Generated exports for this novel. Downloads use your signed-in session.
              </p>

              {artifacts.isPending ? (
                <div className="mt-5 flex items-center gap-2 py-8 text-sm text-ink-soft">
                  <Spinner className="text-rust" />
                  Loading artifacts…
                </div>
              ) : artifacts.isError ? (
                <div className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-5">
                  <p className="text-sm text-rust-deep">
                    {errorText(artifacts.error, "Could not load artifacts.")}
                  </p>
                  <Button
                    variant="quiet"
                    className="mt-3 h-8 text-xs"
                    onClick={() => artifacts.refetch()}
                  >
                    Try again
                  </Button>
                </div>
              ) : (artifacts.data?.length ?? 0) === 0 ? (
                <div className="mt-5 rounded-lg border border-dashed border-line px-6 py-12 text-center">
                  <Boxes className="mx-auto size-7 text-ink-faint" aria-hidden="true" />
                  <h3 className="mt-3 font-serif text-xl">No artifacts yet</h3>
                  <p className="mx-auto mt-2 max-w-md text-sm text-ink-soft">
                    Build an export in one of the available formats from the panel beside this list.
                  </p>
                </div>
              ) : (
                <ul className="mt-4 space-y-2">
                  {artifacts.data?.map((artifact: Artifact) => {
                    const href = staticFileUrl(artifact.output_file, token);
                    return (
                      <li
                        key={artifact.id}
                        className="flex flex-wrap items-center gap-3 rounded-lg border border-line bg-paper-soft/60 px-4 py-3"
                      >
                        <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-paper-deep text-ink-soft">
                          <FileText className="size-4" aria-hidden="true" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm font-medium">
                            {formatLabel(artifact.format)} · {artifact.file_name}
                          </p>
                          <p className="mt-0.5 text-[11px] text-ink-faint">
                            {artifact.language
                              ? languageLabel(artifact.language)
                              : "original language"}
                            {artifact.volume != null ? ` · volume ${artifact.volume}` : ""}
                            {` · ${fileSize(artifact.file_size)}`}
                            {` · ${relativeTime(artifact.updated_at)}`}
                          </p>
                        </div>
                        {artifact.job_id ? (
                          <Link
                            to={`/job/${artifact.job_id}`}
                            className="text-[11px] text-ink-faint hover:text-ink"
                          >
                            Job
                          </Link>
                        ) : null}
                        {artifact.is_available && href ? (
                          <a
                            href={href}
                            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-paper px-2.5 text-[11px] text-ink-soft transition-colors hover:border-ink/30 hover:text-ink"
                          >
                            <Download className="size-3.5" aria-hidden="true" />
                            Download
                          </a>
                        ) : (
                          <span className="text-[11px] text-rust-deep">File missing</span>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>

            <aside className="rounded-lg border border-line bg-paper-soft/60 p-5">
              <h3 className="font-serif text-xl">Build an artifact</h3>
              <p className="mt-2 text-xs leading-relaxed text-ink-soft">
                Exports run as a background job. Your tier decides which formats are available.
              </p>
              {languages.isPending ? (
                <div className="mt-4 flex items-center gap-2 text-xs text-ink-soft">
                  <Spinner className="text-rust" />
                  Loading translation state…
                </div>
              ) : canTranslate && language && !translatedLanguages.has(language) ? (
                <div className="mt-4 rounded-md border border-rust/25 bg-rust/5 p-3">
                  <p className="text-xs leading-relaxed text-rust-deep">
                    {languageLabel(language)} title and synopsis are not translated yet, so a
                    translated export cannot be built.
                  </p>
                  <Button
                    className="mt-3 w-full"
                    onClick={runTranslateDetails}
                    disabled={translateDetails.isPending}
                  >
                    {translateDetails.isPending ? (
                      <Spinner />
                    ) : (
                      <Languages className="size-4" aria-hidden="true" />
                    )}
                    Translate details
                  </Button>
                </div>
              ) : enabledFormats.isPending ? (
                <div className="mt-4 flex items-center gap-2 text-xs text-ink-soft">
                  <Spinner className="text-rust" />
                  Loading formats…
                </div>
              ) : enabledFormats.isError ? (
                <div className="mt-4 rounded-md border border-rust/30 bg-rust/5 p-3">
                  <p className="text-xs text-rust-deep">
                    {errorText(enabledFormats.error, "Could not load export formats.")}
                  </p>
                  <Button
                    variant="quiet"
                    className="mt-2 h-8 text-xs"
                    onClick={() => enabledFormats.refetch()}
                  >
                    Try again
                  </Button>
                </div>
              ) : formats.length === 0 ? (
                <p className="mt-4 text-xs text-rust-deep">No export formats are enabled.</p>
              ) : (
                <div className="mt-4 space-y-3">
                  <Select
                    label="Format"
                    value={activeArtifactFormat}
                    onChange={(event) => setArtifactFormat(event.target.value)}
                  >
                    {formats.map((format) => (
                      <option key={format} value={format}>
                        {formatLabel(format)}
                      </option>
                    ))}
                  </Select>
                  <Button
                    className="w-full"
                    onClick={runMakeArtifact}
                    disabled={makeArtifact.isPending}
                  >
                    {makeArtifact.isPending ? (
                      <Spinner />
                    ) : (
                      <Download className="size-4" aria-hidden="true" />
                    )}
                    Build artifact
                  </Button>
                  {language ? (
                    <p className="text-[11px] text-ink-faint">
                      In {languageLabel(language)}; switch to original text for a raw export.
                    </p>
                  ) : null}
                </div>
              )}
            </aside>
          </div>
          <ExportBuilder
            novelId={novelId ?? ""}
            novelTitle={data.title}
            initialRanges={
              fallbackEstimateRange
                ? `${fallbackEstimateRange.from}-${fallbackEstimateRange.to}`
                : ""
            }
            onQueued={watchJob}
          />
          </div>
        ) : (
          <div className="space-y-8">
            <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-lg border border-line bg-paper-soft/70 p-4">
                <p className="text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
                  Chapters
                </p>
                <p className="mt-2 font-serif text-2xl">{formatCount(chapterCount)}</p>
              </div>
              <div className="rounded-lg border border-line bg-paper-soft/70 p-4">
                <p className="text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
                  Translated
                </p>
                <p className="mt-2 font-serif text-2xl">
                  {formatCount(coverageData?.totals.translated ?? 0)}
                </p>
              </div>
              <div className="rounded-lg border border-line bg-paper-soft/70 p-4">
                <p className="text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
                  Missing
                </p>
                <p className="mt-2 font-serif text-2xl">{formatCount(missingCount)}</p>
              </div>
            </section>

            <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
              <section className="rounded-lg border border-line bg-paper-soft/60 p-5">
                <h2 className="font-serif text-2xl tracking-tight">Details</h2>
                <dl className="mt-4 space-y-3 text-sm">
                  <div className="flex items-baseline justify-between gap-4">
                    <dt className="text-ink-faint">Source</dt>
                    <dd className="truncate font-medium">{data.domain}</dd>
                  </div>
                  <div className="flex items-baseline justify-between gap-4">
                    <dt className="text-ink-faint">Original language</dt>
                    <dd className="font-medium">{languageLabel(data.language)}</dd>
                  </div>
                  <div className="flex items-baseline justify-between gap-4">
                    <dt className="text-ink-faint">Added</dt>
                    <dd className="font-medium">{relativeTime(data.created_at)}</dd>
                  </div>
                  <div className="flex items-baseline justify-between gap-4">
                    <dt className="text-ink-faint">Updated</dt>
                    <dd className="font-medium">{relativeTime(data.updated_at)}</dd>
                  </div>
                  <div className="flex items-baseline justify-between gap-4">
                    <dt className="text-ink-faint">Popularity</dt>
                    <dd className="font-medium">{formatCount(data.popularity)}</dd>
                  </div>
                  <div className="flex items-baseline justify-between gap-4">
                    <dt className="text-ink-faint">Novel id</dt>
                    <dd className="font-mono text-xs">{data.id}</dd>
                  </div>
                </dl>
              </section>

              <section className="rounded-lg border border-line bg-paper-soft/60 p-5">
                <h2 className="font-serif text-xl tracking-tight">Maintenance</h2>
                <div className="mt-4 space-y-2">
                  <Button
                    variant="quiet"
                    className="w-full justify-start"
                    onClick={runFetchLatest}
                    disabled={fetchLatest.isPending}
                  >
                    {fetchLatest.isPending ? (
                      <Spinner />
                    ) : (
                      <RefreshCw className="size-4" aria-hidden="true" />
                    )}
                    Fetch latest
                  </Button>
                  <Button
                    variant="quiet"
                    className="w-full justify-start"
                    onClick={() => setParam("tab", "glossary")}
                  >
                    <Sparkles className="size-4" aria-hidden="true" />
                    Build glossary
                  </Button>
                  <Button
                    variant="quiet"
                    className="w-full justify-start"
                    onClick={() => setParam("tab", "artifacts")}
                  >
                    <Boxes className="size-4" aria-hidden="true" />
                    Build artifact
                  </Button>
                </div>
                <p className="mt-4 text-[11px] leading-relaxed text-ink-faint">
                  Fetch latest refreshes metadata, downloads missing chapters and rebuilds
                  artifacts.
                </p>
              </section>
            </div>

            <section>
              <div className="flex items-baseline justify-between">
                <h2 className="font-serif text-xl tracking-tight">Recommended</h2>
                <span className="text-[11px] text-ink-faint">similar novels</span>
              </div>
              {recommended.isPending ? (
                <div className="mt-4 flex items-center gap-2 text-sm text-ink-soft">
                  <Spinner className="text-rust" />
                  Finding similar novels…
                </div>
              ) : recommended.isError ? (
                <div className="mt-4 rounded-lg border border-rust/30 bg-rust/5 p-4">
                  <p className="text-sm text-rust-deep">
                    {errorText(recommended.error, "Could not load recommendations.")}
                  </p>
                  <Button
                    variant="quiet"
                    className="mt-3 h-8 text-xs"
                    onClick={() => recommended.refetch()}
                  >
                    Try again
                  </Button>
                </div>
              ) : (recommended.data?.length ?? 0) === 0 ? (
                <p className="mt-4 rounded-lg border border-dashed border-line px-5 py-6 text-sm text-ink-soft">
                  No recommendations yet. They appear as the catalogue grows.
                </p>
              ) : (
                <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {recommended.data?.map((novel) => (
                    <Link
                      key={novel.id}
                      to={`/novel/${novel.id}`}
                      className="group flex min-w-0 gap-3 rounded-lg border border-line bg-paper-soft/60 p-3 transition-colors hover:border-rust/30"
                    >
                      <span className="min-w-0">
                        <span className="line-clamp-2 font-serif text-sm leading-tight group-hover:text-rust-deep">
                          {novel.title}
                        </span>
                        <span className="mt-1 block truncate text-[10px] text-ink-faint">
                          {novel.authors?.trim() || "Unknown author"}
                        </span>
                      </span>
                    </Link>
                  ))}
                </div>
              )}
            </section>

            {user?.role === "admin" ? (
              <section className="rounded-lg border border-rust/20 bg-rust/[0.03] p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="font-serif text-xl tracking-tight">Delete novel</h2>
                    <p className="mt-1 text-xs leading-relaxed text-ink-soft">
                      Removes chapters, volumes, translations, glossaries, artifacts, history and
                      library memberships.
                    </p>
                  </div>
                  <Button
                    variant="ghost"
                    className="h-9 px-2.5 text-xs text-rust-deep hover:bg-rust/10"
                    onClick={() => setDeleteOpen(true)}
                  >
                    <Trash2 className="size-3.5" aria-hidden="true" />
                    Delete
                  </Button>
                </div>
              </section>
            ) : null}
          </div>
        )}
      </div>

      {watchedJobIds.map((jobId) => (
        <JobWatcher key={jobId} jobId={jobId} onDone={handleJobDone} />
      ))}

      <AddToLibraryDialog novel={data} open={libraryOpen} onClose={() => setLibraryOpen(false)} />

      {canTranslate ? (
        <TranslateMissingDialog
          open={translateOpen}
          novelId={novelId}
          language={targetLanguage}
          serials={missingTranslatable.map((chapter) => chapter.serial)}
          pending={translateChapters.isPending}
          onConfirm={runTranslateMissing}
          onClose={() => setTranslateOpen(false)}
        />
      ) : null}

      <ConfirmDialog
        open={deleteOpen}
        title="Delete this novel?"
        message={`“${data.title}” and every chapter, volume, translation, glossary, artifact, history entry and library membership will be removed. This cannot be undone.`}
        confirmLabel="Delete novel"
        pending={deleteNovel.isPending}
        onConfirm={runDelete}
        onClose={() => setDeleteOpen(false)}
      />
    </div>
  );
}
