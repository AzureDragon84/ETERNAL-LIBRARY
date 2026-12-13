import { ArrowRight, Eye, RefreshCw, Sparkles } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";

import type { Job } from "@/api/jobs";
import { useLlmModels } from "@/api/llm";
import type { GlossaryBuildOptions, GlossaryExtractor } from "@/api/novelWorkspace";
import { useBuildGlossary, usePreviewGlossary } from "@/api/novelWorkspace";
import { GlossaryJobCounts } from "@/components/glossary/GlossaryJobCounts";
import { JobCard } from "@/components/jobs/JobCard";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import { Select } from "@/components/ui/Select";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";
import { languageLabel } from "@/lib/languages";

const EXTRACTORS: Array<{ value: GlossaryExtractor; label: string; note: string }> = [
  {
    value: "jieba",
    label: "Jieba (default)",
    note: "Splits Chinese words and keeps names, titles and genre suffixes. Good first run.",
  },
  {
    value: "ngram",
    label: "Token n-grams",
    note: "Joins short runs of words. Finds coined names that jieba splits or misses. Noisier.",
  },
  {
    value: "hybrid",
    label: "Hybrid",
    note: "Runs both miners. Finds the most terms, but sends a larger review batch.",
  },
];

function integerOr(value: string, fallback: number): number {
  const parsed = Number.parseInt(value, 10);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function optionalInteger(value: string): number | undefined {
  const trimmed = value.trim();
  if (!trimmed) return undefined;
  const parsed = Number.parseInt(trimmed, 10);
  return Number.isFinite(parsed) ? parsed : undefined;
}

function jobIsDetailsOnly(job: Job): boolean {
  return Boolean(job.extra?.details_only);
}

export function GlossaryBuildPanel({
  novelId,
  language,
  novelLanguage,
  availableChapters,
  chaptersPending,
  missingDetails,
  activeBuild,
  lastFinishedJob,
  jobsPending,
  jobsError,
  jobsRefetch,
  isAdmin,
  onQueued,
}: {
  novelId: string;
  language: string;
  novelLanguage: string | null;
  availableChapters: number;
  chaptersPending: boolean;
  missingDetails: number;
  activeBuild: Job | null;
  lastFinishedJob: Job | undefined;
  jobsPending: boolean;
  jobsError: unknown;
  jobsRefetch: () => void;
  isAdmin: boolean;
  onQueued: (job: Job) => void;
}) {
  const navigate = useNavigate();
  const models = useLlmModels(isAdmin);
  const buildGlossary = useBuildGlossary(novelId);
  const previewGlossary = usePreviewGlossary(novelId);

  const [extractor, setExtractor] = useState<GlossaryExtractor>("jieba");
  const [chapterLimit, setChapterLimit] = useState("0");
  const [maxCandidates, setMaxCandidates] = useState("");
  const [ngramMinFreq, setNgramMinFreq] = useState("2");
  const [minFrequency, setMinFrequency] = useState("1");
  const [model, setModel] = useState("");
  const [buildOpen, setBuildOpen] = useState(false);
  const [backfillOpen, setBackfillOpen] = useState(false);

  const source = (novelLanguage ?? "").toLowerCase();
  const sourceSupported = !source || source.startsWith("zh") || source.startsWith("en");
  const candidateDefault = extractor === "jieba" ? 300 : 1000;
  const buildBlocked =
    !sourceSupported || chaptersPending || availableChapters === 0 || Boolean(activeBuild);
  const buildPending = buildGlossary.isPending || previewGlossary.isPending;
  const preview = previewGlossary.data;

  function currentBuildOptions(): GlossaryBuildOptions {
    return {
      language,
      chapter_limit: Math.max(0, integerOr(chapterLimit, 0)),
      extractor,
      ngram_min_freq: Math.max(1, integerOr(ngramMinFreq, 2)),
      max_candidates: optionalInteger(maxCandidates),
      min_frequency: Math.max(1, integerOr(minFrequency, 1)),
      model: model || undefined,
    };
  }

  function runPreview() {
    previewGlossary.mutate(currentBuildOptions(), {
      onError: (cause) => toast.error(errorText(cause, "Could not preview candidates")),
    });
  }

  function runBuild() {
    buildGlossary.mutate(currentBuildOptions(), {
      onSuccess: (job) => {
        setBuildOpen(false);
        onQueued(job);
        toast.success(jobIsDetailsOnly(job) ? "Details fill queued" : "Glossary build queued", {
          action: job.id
            ? { label: "View job", onClick: () => navigate(`/job/${job.id}`) }
            : undefined,
        });
      },
      onError: (cause) => {
        setBuildOpen(false);
        toast.error(errorText(cause, "Could not start the glossary build"));
      },
    });
  }

  function runBackfill() {
    buildGlossary.mutate(
      { language, chapter_limit: 0, details_only: true },
      {
        onSuccess: (job) => {
          setBackfillOpen(false);
          onQueued(job);
          toast.success("Validator details queued", {
            action: job.id
              ? { label: "View job", onClick: () => navigate(`/job/${job.id}`) }
              : undefined,
          });
        },
        onError: (cause) => {
          setBackfillOpen(false);
          toast.error(errorText(cause, "Could not start the details backfill"));
        },
      },
    );
  }

  return (
    <div
      role="tabpanel"
      aria-label="Build"
      className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1fr)_21rem]"
    >
      <section className="rounded-lg border border-line bg-paper-soft/60 p-5">
        <div>
          <h2 className="font-serif text-2xl tracking-tight">Build glossary</h2>
          <p className="mt-1 text-xs leading-relaxed text-ink-soft">
            Preview candidates for free. A build sends the selected candidates to the model and
            adds new terms without renaming saved terms.
          </p>
        </div>

        {activeBuild ? (
          <div className="mt-4 rounded-md border border-rust/25 bg-rust/5 p-3">
            <p className="text-xs font-medium text-rust-deep">
              A glossary job is already running.
            </p>
            <Link
              to={`/job/${activeBuild.id}`}
              className="mt-1 inline-flex items-center gap-1 text-xs text-rust-deep underline"
            >
              View job
              <ArrowRight className="size-3" aria-hidden="true" />
            </Link>
          </div>
        ) : null}

        {!sourceSupported ? (
          <div className="mt-4 rounded-md border border-rust/30 bg-rust/5 p-3 text-xs leading-relaxed text-rust-deep">
            Glossary mining supports Chinese and English source novels. This novel is{" "}
            {languageLabel(novelLanguage)}.
          </div>
        ) : chaptersPending ? (
          <div className="mt-4 rounded-md border border-line bg-paper p-3 text-xs leading-relaxed text-ink-soft">
            Checking stored chapters…
          </div>
        ) : availableChapters === 0 ? (
          <div className="mt-4 rounded-md border border-rust/30 bg-rust/5 p-3 text-xs leading-relaxed text-rust-deep">
            No stored chapter content is available. Fetch chapters before building a glossary.
          </div>
        ) : null}

        <div className="mt-5 grid gap-4 sm:grid-cols-2">
          <div>
            <Select
              label="Extractor"
              value={extractor}
              onChange={(event) => setExtractor(event.target.value as GlossaryExtractor)}
            >
              {EXTRACTORS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </Select>
            <p className="mt-2 text-[11px] leading-relaxed text-ink-soft">
              {EXTRACTORS.find((item) => item.value === extractor)?.note}
            </p>
            <p className="mt-1 text-[11px] leading-relaxed text-ink-faint">
              Every option ends with the same AI review. That paid step writes the final terms.
            </p>
          </div>
          <Input
            label="Chapter limit"
            type="number"
            min={0}
            max={20000}
            value={chapterLimit}
            onChange={(event) => setChapterLimit(event.target.value)}
            help={
              chaptersPending
                ? "0 mines every stored chapter."
                : `0 mines all ${formatCount(availableChapters)} stored chapters.`
            }
          />
          <Input
            label="Candidate cap"
            type="number"
            min={1}
            max={5000}
            value={maxCandidates}
            onChange={(event) => setMaxCandidates(event.target.value)}
            placeholder={String(candidateDefault)}
            help={`Blank uses ${formatCount(candidateDefault)} for ${extractor}. Max 5,000.`}
          />
          {extractor !== "jieba" ? (
            <Input
              label="N-gram minimum frequency"
              type="number"
              min={1}
              max={20}
              value={ngramMinFreq}
              onChange={(event) => setNgramMinFreq(event.target.value)}
              help="Applied only to n-gram-only candidates."
            />
          ) : null}
          <Input
            label="Minimum frequency"
            type="number"
            min={1}
            max={100}
            value={minFrequency}
            onChange={(event) => setMinFrequency(event.target.value)}
            help="Any candidate below this count is dropped."
          />
          {isAdmin ? (
            <Select
              label="Model"
              value={model}
              onChange={(event) => setModel(event.target.value)}
              disabled={models.isPending}
            >
              <option value="">Use the configured model</option>
              {(models.data?.models ?? []).map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </Select>
          ) : (
            <div className="rounded-md border border-line bg-paper px-3 py-2.5">
              <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
                Model
              </p>
              <p className="mt-1 text-sm text-ink-soft">The configured translation model.</p>
            </div>
          )}
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-line/80 pt-4">
          <Button
            className="h-10 text-xs"
            onClick={() => setBuildOpen(true)}
            disabled={buildBlocked || buildPending}
          >
            {buildGlossary.isPending ? <Spinner /> : <Sparkles className="size-4" />}
            Build with AI
          </Button>
          <Button
            variant="quiet"
            className="h-10 text-xs"
            onClick={runPreview}
            disabled={buildBlocked || buildPending}
          >
            {previewGlossary.isPending ? <Spinner /> : <Eye className="size-4" />}
            Preview candidates
          </Button>
          {missingDetails > 0 ? (
            <Button
              variant="quiet"
              className="h-10 text-xs"
              onClick={() => setBackfillOpen(true)}
              disabled={buildBlocked || buildPending}
            >
              <Sparkles className="size-4" aria-hidden="true" />
              Backfill details ({formatCount(missingDetails)})
            </Button>
          ) : null}
        </div>
        <p className="mt-2 text-[11px] leading-relaxed text-ink-faint">
          Preview is local and free. Build and backfill spend model credits. Backfill handles up to
          300 terms per run.
        </p>

        {previewGlossary.isError ? (
          <p className="mt-4 rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs leading-relaxed text-rust-deep">
            {errorText(previewGlossary.error, "Could not preview candidates.")}
          </p>
        ) : null}

        {preview ? (
          <div className="mt-5 rounded-lg border border-line bg-paper p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="font-serif text-xl">Preview</h3>
                <p className="mt-1 text-xs text-ink-soft">
                  {formatCount(preview.chapter_count)} chapters mined · {preview.extractor} · max{" "}
                  {formatCount(preview.max_candidates)}
                </p>
              </div>
              <span className="rounded-full border border-line px-2 py-0.5 text-[10px] uppercase tracking-wide text-ink-faint">
                no model call
              </span>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
              {[
                ["Mined", preview.mined],
                ["Selected", preview.selected],
                ["Rejected", preview.rejected],
                ["Batches", preview.batches],
              ].map(([label, value]) => (
                <div key={label} className="rounded-md bg-paper-deep/50 px-2.5 py-2">
                  <p className="text-ink-faint">{label}</p>
                  <p className="mt-0.5 font-semibold">{formatCount(Number(value))}</p>
                </div>
              ))}
            </div>
            {Object.keys(preview.gates).length ? (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {Object.entries(preview.gates)
                  .sort((left, right) => right[1] - left[1])
                  .map(([gate, count]) => (
                    <span
                      key={gate}
                      className="rounded-full border border-line bg-paper-soft px-2 py-0.5 text-[10px] text-ink-faint"
                    >
                      {gate} <span className="font-medium text-ink-soft">{count}</span>
                    </span>
                  ))}
              </div>
            ) : null}
            {preview.notes.length ? (
              <ul className="mt-3 space-y-1 text-[11px] leading-relaxed text-ink-soft">
                {preview.notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            ) : null}
            {preview.terms.length ? (
              <div className="mt-3 overflow-x-auto rounded-md border border-line">
                <table className="w-full min-w-[36rem] border-collapse text-left text-xs">
                  <thead className="bg-paper-deep/50 text-[10px] uppercase tracking-[0.12em] text-ink-faint">
                    <tr>
                      <th className="px-3 py-2 font-medium">Term</th>
                      <th className="px-3 py-2 text-right font-medium">Freq</th>
                      <th className="px-3 py-2 text-right font-medium">First chapter</th>
                      <th className="px-3 py-2 text-right font-medium">Last chapter</th>
                      <th className="px-3 py-2 font-medium">Context</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line/70">
                    {preview.terms.map((term) => (
                      <tr key={term.zh}>
                        <td className="whitespace-nowrap px-3 py-2 font-medium">{term.zh}</td>
                        <td className="px-3 py-2 text-right tabular-nums text-ink-soft">
                          {formatCount(term.freq)}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums text-ink-soft">
                          {formatCount(term.first_serial)}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums text-ink-soft">
                          {formatCount(term.last_serial)}
                        </td>
                        <td
                          className="max-w-72 truncate px-3 py-2 text-ink-soft"
                          title={term.contexts[0]}
                        >
                          {term.contexts[0] ?? "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>
        ) : null}
      </section>

      <aside className="space-y-4">
        <section className="rounded-lg border border-line bg-paper-soft/60 p-4">
          <h3 className="font-serif text-xl">Build status</h3>
          {activeBuild ? (
            <div className="mt-3">
              <p className="text-xs font-medium text-rust-deep">
                {jobIsDetailsOnly(activeBuild) ? "Filling details" : "Building glossary"}
              </p>
              <p className="mt-1 text-[11px] text-ink-faint">
                {formatCount(activeBuild.done)} / {formatCount(activeBuild.total)} steps
              </p>
              <Link
                to={`/job/${activeBuild.id}`}
                className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-rust-deep underline"
              >
                View job
                <ArrowRight className="size-3" aria-hidden="true" />
              </Link>
            </div>
          ) : (
            <p className="mt-2 text-xs leading-relaxed text-ink-soft">
              No build is running. Start one when the settings are ready.
            </p>
          )}
        </section>

        <section className="rounded-lg border border-line bg-paper-soft/60 p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-serif text-xl">Last result</h3>
            <button
              type="button"
              onClick={jobsRefetch}
              className="rounded-md p-1.5 text-ink-faint hover:bg-paper-deep hover:text-ink"
              aria-label="Refresh glossary jobs"
              title="Refresh"
            >
              <RefreshCw className="size-3.5" aria-hidden="true" />
            </button>
          </div>
          {jobsPending ? (
            <div className="mt-3 flex items-center gap-2 text-xs text-ink-soft">
              <Spinner className="size-3.5" />
              Loading runs…
            </div>
          ) : jobsError ? (
            <p className="mt-3 text-xs leading-relaxed text-rust-deep">
              {errorText(jobsError, "Could not load glossary jobs.")}
            </p>
          ) : lastFinishedJob ? (
            <div className="mt-3 space-y-2">
              <JobCard job={lastFinishedJob} compact />
              <GlossaryJobCounts job={lastFinishedJob} />
            </div>
          ) : (
            <p className="mt-2 text-xs leading-relaxed text-ink-soft">
              No glossary build has run for {languageLabel(language)} yet.
            </p>
          )}
        </section>
      </aside>

      <ConfirmDialog
        open={buildOpen}
        title="Build glossary?"
        message={`Mine the stored chapters with ${extractor} and add or update terms in the ${languageLabel(
          language,
        )} glossary. Existing terms stay. ${
          preview ? `The preview selected ${formatCount(preview.selected)} candidates. ` : ""
        }This spends model credits.`}
        confirmLabel="Build glossary"
        pending={buildGlossary.isPending}
        onConfirm={runBuild}
        onClose={() => setBuildOpen(false)}
      />

      <ConfirmDialog
        open={backfillOpen}
        title="Backfill validator details?"
        message={`Fill type, gender, aliases and notes for ${formatCount(
          missingDetails,
        )} saved ${missingDetails === 1 ? "term" : "terms"} in ${languageLabel(
          language,
        )} that have no validator record. Each run processes up to 300 terms. The term map will not change. This spends model credits.`}
        confirmLabel="Backfill details"
        pending={buildGlossary.isPending}
        onConfirm={runBackfill}
        onClose={() => setBackfillOpen(false)}
      />
    </div>
  );
}
