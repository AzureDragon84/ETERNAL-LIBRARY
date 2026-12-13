import { ArrowLeft, ArrowRight, Copy } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import { useJob, useJobs, type Job } from "@/api/jobs";
import {
  useGlossaryImpact,
  useGlossaryJob,
  useNovelDetail,
  useNovelGlossaries,
  useNovelGlossaryEntry,
  useNovelToc,
  useTranslateChapters,
} from "@/api/novelWorkspace";
import { useAuth } from "@/auth/store";
import { GlossaryBuildPanel } from "@/components/glossary/GlossaryBuildPanel";
import { GlossaryDataPanel } from "@/components/glossary/GlossaryDataPanel";
import { GlossaryImpactBanner } from "@/components/glossary/GlossaryImpactBanner";
import { GlossaryJobsPanel } from "@/components/glossary/GlossaryJobsPanel";
import { GlossaryReviewPanel } from "@/components/glossary/GlossaryReviewPanel";
import { GlossaryTermsPanel } from "@/components/glossary/GlossaryTermsPanel";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatCount, relativeTime } from "@/lib/format";
import { glossaryReviewPrompt } from "@/lib/glossaryReviewPrompt";
import { isActiveJob } from "@/lib/jobs";
import { LANGUAGES, languageLabel } from "@/lib/languages";

type GlossaryTab = "terms" | "build" | "review" | "data" | "jobs";

const TABS: Array<{ id: GlossaryTab; label: string }> = [
  { id: "terms", label: "Terms" },
  { id: "build", label: "Build" },
  { id: "review", label: "Review" },
  { id: "data", label: "Data" },
  { id: "jobs", label: "Jobs" },
];

function parseTab(value: string | null): GlossaryTab {
  return value === "build" || value === "review" || value === "data" || value === "jobs"
    ? value
    : "terms";
}

function jobLanguage(job: Job): string {
  const value = job.extra?.language ?? job.extra?.target_language;
  return typeof value === "string" ? value : "";
}

function RetranslateWatcher({
  jobId,
  onDone,
}: {
  jobId: string | null;
  onDone: () => void;
}) {
  const job = useJob(jobId ?? undefined);
  const done = Boolean(job.data?.is_done);

  useEffect(() => {
    if (done) onDone();
  }, [done, onDone]);

  return null;
}

export function GlossaryPage() {
  const { novelId = "" } = useParams<{ novelId: string }>();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = parseTab(searchParams.get("tab"));
  const language = searchParams.get("language") || "en";
  const isAdmin = user?.role === "admin";

  const detail = useNovelDetail(novelId, language);
  const rawToc = useNovelToc(novelId, null);
  const entry = useNovelGlossaryEntry(novelId, language);
  const glossaries = useNovelGlossaries(novelId);
  const impact = useGlossaryImpact(novelId, language);
  const activeJob = useGlossaryJob(novelId, language);
  const jobs = useJobs(
    { userId: user?.id, type: 90, limit: 100, offset: 0 },
    Boolean(user?.id) && (tab === "build" || tab === "jobs"),
  );
  const translateChapters = useTranslateChapters();

  const [termsReloadToken, setTermsReloadToken] = useState(0);
  const [retranslateOpen, setRetranslateOpen] = useState(false);
  const [retranslateJobId, setRetranslateJobId] = useState<string | null>(null);
  const wasBuilding = useRef(false);

  // Only languages that already have a glossary, plus the one in the link.
  const targetLanguages = useMemo(() => {
    const codes = new Set(Object.keys(glossaries.data ?? {}));
    codes.add(language);
    const known = LANGUAGES.filter((item) => codes.has(item.code));
    const extra = [...codes]
      .filter((code) => !LANGUAGES.some((item) => item.code === code))
      .sort()
      .map((code) => ({ code, label: languageLabel(code) }));
    return [...known, ...extra];
  }, [glossaries.data, language]);

  const glossaryJobs = useMemo(() => {
    const items = jobs.data?.items ?? [];
    return items
      .filter(
        (job) =>
          job.type === 90 &&
          job.extra?.novel_id === novelId &&
          (!jobLanguage(job) || jobLanguage(job) === language),
      )
      .sort((left, right) => (right.created_at ?? 0) - (left.created_at ?? 0));
  }, [jobs.data, language, novelId]);
  const lastFinishedJob = glossaryJobs.find((job) => job.is_done);
  const activeBuild = activeJob.data && isActiveJob(activeJob.data) ? activeJob.data : null;
  const termCount = Object.keys(entry.data?.terms ?? {}).length;
  const missingDetails = Object.keys(entry.data?.terms ?? {}).filter(
    (term) => !entry.data?.details[term],
  ).length;
  const availableChapters =
    rawToc.data?.chapters.filter((chapter) => chapter.is_available).length ?? 0;
  const rejectedCount = entry.data?.rejected.length ?? 0;
  const lockedCount = entry.data?.locked.length ?? 0;
  const showReview = rejectedCount > 0 || tab === "review";
  const visibleTabs = showReview ? TABS : TABS.filter((item) => item.id !== "review");
  const activeTab: GlossaryTab =
    tab === "review" && Boolean(entry.data) && rejectedCount === 0 ? "terms" : tab;

  useEffect(() => {
    if (tab !== "review" || !entry.data || rejectedCount > 0) return;
    const next = new URLSearchParams(searchParams);
    next.set("tab", "terms");
    setSearchParams(next, { replace: true });
  }, [entry.data, rejectedCount, searchParams, setSearchParams, tab]);

  useEffect(() => {
    const job = activeJob.data;
    if (job && !job.is_done) {
      wasBuilding.current = true;
      return;
    }
    if (!wasBuilding.current) return;
    wasBuilding.current = false;
    setTermsReloadToken((value) => value + 1);
    void entry.refetch();
    void impact.refetch();
    void jobs.refetch();
  }, [activeJob.data, entry.refetch, impact.refetch, jobs.refetch]);

  function setParam(name: string, value: string | null) {
    const next = new URLSearchParams(searchParams);
    if (!value) next.delete(name);
    else next.set(name, value);
    setSearchParams(next);
  }

  function selectLanguage(value: string) {
    setParam("language", value);
  }

  function runRetranslate() {
    const chapters = impact.data?.chapters.map((chapter) => chapter.id) ?? [];
    if (!chapters.length) return;
    translateChapters.mutate(
      { chapters, language },
      {
        onSuccess: (job) => {
          setRetranslateOpen(false);
          setRetranslateJobId(job.id ?? null);
          toast.success(`Retranslation queued for ${formatCount(chapters.length)} chapters`, {
            action: job.id
              ? { label: "View job", onClick: () => navigate(`/job/${job.id}`) }
              : undefined,
          });
        },
        onError: (cause) => {
          setRetranslateOpen(false);
          toast.error(errorText(cause, "Could not queue the retranslation"));
        },
      },
    );
  }

  if (!novelId) {
    return (
      <div className="mx-auto max-w-3xl rounded-lg border border-line bg-paper-soft/60 p-6">
        <p className="text-sm text-rust-deep">This glossary link has no novel id.</p>
        <Link to="/novels" className="mt-4 inline-flex text-sm text-ink-soft underline">
          Back to novels
        </Link>
      </div>
    );
  }

  if (detail.isPending) {
    return (
      <div className="flex items-center gap-2 py-20 text-sm text-ink-soft">
        <Spinner className="text-rust" />
        Loading glossary workspace…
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
          <h1 className="font-serif text-xl">Could not open this glossary</h1>
          <p className="mt-2 text-sm leading-relaxed text-rust-deep">
            {errorText(detail.error, "The novel may have been removed or the link may be wrong.")}
          </p>
          <Button variant="quiet" className="mt-4 h-9 text-xs" onClick={() => detail.refetch()}>
            Try again
          </Button>
        </div>
      </div>
    );
  }

  const novel = detail.data;
  const reloadEntry = () => void entry.refetch();

  async function copyPrompt() {
    try {
      await navigator.clipboard.writeText(
        glossaryReviewPrompt(novel.id ?? novelId, language),
      );
      toast.success("Review prompt copied");
    } catch {
      toast.error("Could not copy the prompt");
    }
  }

  return (
    <div className="mx-auto max-w-7xl">
      <Link
        to={`/novel/${novelId}`}
        className="inline-flex items-center gap-1.5 text-xs text-ink-soft hover:text-ink"
      >
        <ArrowLeft className="size-3.5" aria-hidden="true" />
        Back to novel
      </Link>

      <header className="mt-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-rust">
              Glossary workspace
            </p>
            <h1 className="mt-2 font-serif text-4xl leading-tight tracking-tight md:text-5xl">
              {novel.title}
            </h1>
            <p className="mt-2 text-sm text-ink-soft">
              {novel.authors?.trim() || "Unknown author"} · {languageLabel(novel.language)} source ·{" "}
              {languageLabel(language)} glossary
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {targetLanguages.length > 1 ? (
              <label className="text-xs text-ink-soft">
                <span className="mb-1 block font-medium">Target language</span>
                <select
                  value={language}
                  onChange={(event) => selectLanguage(event.target.value)}
                  className="h-10 min-w-40 rounded-md border border-line bg-paper-soft px-3 text-sm text-ink focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
                >
                  {targetLanguages.map((item) => (
                    <option key={item.code} value={item.code}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <Link
              to={`/read/${novelId}`}
              className="inline-flex h-10 items-center gap-1.5 self-end rounded-md border border-line bg-paper-soft px-3 text-sm text-ink-soft transition-colors hover:border-ink/40 hover:text-ink"
            >
              Open reader
              <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
            <Button
              variant="quiet"
              className="h-10 self-end text-sm"
              onClick={copyPrompt}
              title="Copy a review prompt for another model"
            >
              <Copy className="size-3.5" aria-hidden="true" />
              Copy prompt
            </Button>
          </div>
        </div>

        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
          <div className="rounded-md border border-line bg-paper-soft/70 px-4 py-3">
            <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
              Saved terms
            </p>
            <p className="mt-1 font-serif text-2xl">
              {entry.isPending ? "…" : formatCount(termCount)}
            </p>
          </div>
          <div className="rounded-md border border-line bg-paper-soft/70 px-4 py-3">
            <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
              Missing details
            </p>
            <p className="mt-1 font-serif text-2xl">
              {entry.isPending ? "…" : formatCount(missingDetails)}
            </p>
          </div>
          <div className="rounded-md border border-line bg-paper-soft/70 px-4 py-3">
            <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
              Locked terms
            </p>
            <p className="mt-1 font-serif text-2xl">
              {entry.isPending ? "…" : formatCount(lockedCount)}
            </p>
          </div>
          <div className="rounded-md border border-line bg-paper-soft/70 px-4 py-3">
            <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
              Stored chapters
            </p>
            <p className="mt-1 font-serif text-2xl">
              {rawToc.isPending ? "…" : formatCount(availableChapters)}
            </p>
          </div>
          <div className="rounded-md border border-line bg-paper-soft/70 px-4 py-3">
            <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
              Stale chapters
            </p>
            <p className="mt-1 font-serif text-2xl">
              {impact.isPending ? "…" : formatCount(impact.data?.total ?? 0)}
            </p>
          </div>
          <div className="rounded-md border border-line bg-paper-soft/70 px-4 py-3">
            <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
              Build state
            </p>
            <p className="mt-1 text-sm font-medium text-ink-soft">
              {activeBuild
                ? "Running"
                : lastFinishedJob
                  ? "Last run finished"
                  : termCount > 0
                    ? "Terms ready"
                    : "Not built yet"}
            </p>
            {activeBuild ? (
              <p className="mt-1 text-[11px] text-rust-deep">
                {formatCount(activeBuild.done)} / {formatCount(activeBuild.total)}
              </p>
            ) : lastFinishedJob?.finished_at ? (
              <p className="mt-1 text-[11px] text-ink-faint">
                {relativeTime(lastFinishedJob.finished_at)}
              </p>
            ) : null}
          </div>
        </div>
      </header>

      <div
        role="tablist"
        aria-label="Glossary views"
        className="mt-6 flex flex-wrap items-center gap-2 border-b border-line pb-3"
      >
        {visibleTabs.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={activeTab === item.id}
            onClick={() => setParam("tab", item.id)}
            className={cn(
              "inline-flex h-9 items-center rounded-md px-3 text-sm transition-colors",
              activeTab === item.id
                ? "bg-ink text-paper-soft"
                : "text-ink-soft hover:bg-paper-deep hover:text-ink",
            )}
          >
            {item.label}
            {item.id === "terms" ? (
              <span className="ml-1.5 text-[10px] opacity-70">{formatCount(termCount)}</span>
            ) : null}
            {item.id === "review" ? (
              <span className="ml-1.5 text-[10px] opacity-70">{formatCount(rejectedCount)}</span>
            ) : null}
            {item.id === "build" && activeBuild ? (
              <span className="ml-1.5 size-1.5 animate-pulse rounded-full bg-rust" />
            ) : null}
            {item.id === "terms" && (impact.data?.total ?? 0) > 0 ? (
              <span className="ml-1.5 size-1.5 rounded-full bg-rust" title="Stale translations" />
            ) : null}
          </button>
        ))}
        <span className="ml-auto text-[11px] text-ink-faint">
          {entry.data ? `Revision ${formatCount(entry.data.revision)}` : "Loading revision…"}
        </span>
      </div>

      <GlossaryImpactBanner
        impact={impact.data}
        pending={translateChapters.isPending || Boolean(retranslateJobId)}
        onRetranslate={() => setRetranslateOpen(true)}
      />

      {activeTab === "terms" ? (
        <GlossaryTermsPanel
          key={language}
          novelId={novelId}
          language={language}
          snapshot={entry.data}
          isPending={entry.isPending}
          isError={entry.isError}
          error={entry.error}
          isFetching={entry.isFetching}
          reloadToken={termsReloadToken}
          onReload={reloadEntry}
          onBuild={() => setParam("tab", "build")}
          onSaved={() => void impact.refetch()}
        />
      ) : activeTab === "build" ? (
        <GlossaryBuildPanel
          novelId={novelId}
          language={language}
          novelLanguage={novel.language ?? null}
          availableChapters={availableChapters}
          chaptersPending={rawToc.isPending}
          missingDetails={missingDetails}
          activeBuild={activeBuild}
          lastFinishedJob={lastFinishedJob}
          jobsPending={jobs.isPending}
          jobsError={jobs.error}
          jobsRefetch={() => void jobs.refetch()}
          isAdmin={isAdmin}
          onQueued={() => void jobs.refetch()}
        />
      ) : activeTab === "review" ? (
        <GlossaryReviewPanel
          novelId={novelId}
          language={language}
          snapshot={entry.data}
          isPending={entry.isPending}
          isError={entry.isError}
          error={entry.error}
          onReload={reloadEntry}
        />
      ) : activeTab === "data" ? (
        <GlossaryDataPanel
          novelId={novelId}
          language={language}
          snapshot={entry.data}
          onImported={() => {
            setTermsReloadToken((value) => value + 1);
            void entry.refetch();
            void impact.refetch();
          }}
        />
      ) : (
        <GlossaryJobsPanel
          novelId={novelId}
          language={language}
          jobs={jobs.data?.items ?? []}
          isPending={jobs.isPending}
          isError={jobs.isError}
          error={jobs.error}
          onRefresh={() => void jobs.refetch()}
        />
      )}

      <ConfirmDialog
        open={retranslateOpen}
        title="Retranslate stale chapters?"
        message={`Queue ${formatCount(impact.data?.total ?? 0)} translated ${
          impact.data?.total === 1 ? "chapter" : "chapters"
        } in ${languageLabel(language)}. They will use the current glossary. This spends model credits.`}
        confirmLabel="Retranslate affected"
        pending={translateChapters.isPending || Boolean(retranslateJobId)}
        onConfirm={runRetranslate}
        onClose={() => setRetranslateOpen(false)}
      />

      <RetranslateWatcher
        jobId={retranslateJobId}
        onDone={() => {
          setRetranslateJobId(null);
          void impact.refetch();
          void entry.refetch();
        }}
      />
    </div>
  );
}
