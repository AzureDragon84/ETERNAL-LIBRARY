import { AlertTriangle, Calculator } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import {
  useLlmEstimate,
  useLlmModels,
  useLlmProfiles,
  type LlmEstimateRequest,
} from "@/api/llm";
import { useNovels } from "@/api/novels";
import {
  useNovelToc,
  type TocChapter,
  type TranslationEstimate,
} from "@/api/novelWorkspace";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Select } from "@/components/ui/Select";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatCount, formatEta, formatTokens } from "@/lib/format";
import { languageLabel } from "@/lib/languages";

const MAX_CHAPTERS = 100;

type Chapter = Pick<TocChapter, "serial" | "is_available">;
type Range = { from: number; to: number };

export type TokenCalculatorProps = {
  /** Fixed novel mode; omit to show the global novel picker. */
  novel?: { id: string; title: string; chapters: Chapter[] };
  initialRange?: Range | null;
  className?: string;
};

function defaultRange(chapters: Chapter[]): Range | null {
  const available = chapters
    .filter((chapter) => chapter.is_available)
    .map((chapter) => chapter.serial)
    .sort((a, b) => a - b);
  if (!available.length) return null;
  return { from: available[0], to: available[Math.min(9, available.length - 1)] };
}

function Metric({
  label,
  value,
  note,
  tone,
}: {
  label: string;
  value: string;
  note?: string;
  tone?: "good" | "bad";
}) {
  return (
    <div className="rounded-md border border-line bg-paper px-4 py-3">
      <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">{label}</p>
      <p
        className={cn(
          "mt-1 text-lg font-semibold tabular-nums text-ink",
          tone === "good" && "text-sage",
          tone === "bad" && "text-rust-deep",
        )}
      >
        {value}
      </p>
      {note ? <p className="mt-1 text-[11px] leading-relaxed text-ink-faint">{note}</p> : null}
    </div>
  );
}

export function TokenCalculator({ novel, initialRange, className }: TokenCalculatorProps) {
  const novelsQuery = useNovels({ limit: 100, sort: "title_asc" }, !novel);
  const [selectedNovelId, setSelectedNovelId] = useState("");
  const novelId = novel?.id ?? (selectedNovelId || novelsQuery.data?.items[0]?.id || "");
  const tocQuery = useNovelToc(novel ? undefined : novelId, null);
  const chapters = novel?.chapters ?? tocQuery.data?.chapters ?? [];

  const modelsQuery = useLlmModels();
  const profilesQuery = useLlmProfiles();
  const estimate = useLlmEstimate();

  const [from, setFrom] = useState(initialRange?.from ?? 0);
  const [to, setTo] = useState(initialRange?.to ?? 0);
  const [operation, setOperation] = useState<"translate" | "summary">("translate");
  const [model, setModel] = useState("");
  const [profile, setProfile] = useState("");
  const [perRequest, setPerRequest] = useState("");
  const [result, setResult] = useState<TranslationEstimate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const initializedFor = useRef("");

  useEffect(() => {
    if (!chapters.length) return;
    const signature = `${novelId}:${initialRange?.from ?? ""}:${initialRange?.to ?? ""}`;
    if (initializedFor.current === signature) return;
    initializedFor.current = signature;
    const next = initialRange ?? defaultRange(chapters);
    if (!next) return;
    setFrom(next.from);
    setTo(next.to);
    setResult(null);
    setError(null);
  }, [chapters, initialRange, novelId]);

  const lastSerial = chapters.reduce((last, chapter) => Math.max(last, chapter.serial), 0);
  const inRange = chapters.filter((chapter) => chapter.serial >= from && chapter.serial <= to);
  const available = inRange
    .filter((chapter) => chapter.is_available)
    .sort((a, b) => a.serial - b.serial);
  const serials = available.map((chapter) => chapter.serial);
  const missing = inRange.length - available.length;
  const invalidRange = from > 0 && to > 0 && from > to;
  const overLimit = serials.length > MAX_CHAPTERS;

  const models = modelsQuery.data?.models ?? [];
  const defaultModel =
    modelsQuery.data?.selected[operation] || modelsQuery.data?.defaults[operation] || "";
  const activeModel = models.some((item) => item.id === model) ? model : defaultModel;
  const profiles = profilesQuery.data?.profiles ?? [];
  const activeProfile = profiles.some((item) => item.name === profile)
    ? profile
    : (profiles[0]?.name ?? "");
  const configuredPerRequest = profilesQuery.data?.summary_chapters_per_request ?? 25;
  const activePerRequest = perRequest || String(configuredPerRequest);
  const language = profilesQuery.data?.target_language ?? "en";

  function calculate() {
    setError(null);
    if (!novelId) {
      setError("Pick a novel first.");
      return;
    }
    if (!serials.length) {
      setError("No stored chapters in that range.");
      return;
    }
    if (overLimit) {
      setError(`Keep the range to ${MAX_CHAPTERS} stored chapters per estimate.`);
      return;
    }
    if (operation === "summary" && !activeProfile) {
      setError("No summary profile is configured.");
      return;
    }

    const body: LlmEstimateRequest = {
      novel_id: novelId,
      chapter_serials: serials,
      operation,
      model: activeModel || null,
      target_language: language || null,
    };
    if (operation === "summary") {
      body.profile = activeProfile;
      body.chapters_per_request = Math.max(1, Math.min(100, Number(activePerRequest) || 25));
    }

    estimate.mutate(body, {
      onSuccess: (data) => setResult(data),
      onError: (cause) => {
        setResult(null);
        setError(errorText(cause, "Could not estimate this range."));
      },
    });
  }

  const noChapters = !chapters.length;
  const canCalculate =
    Boolean(novelId) &&
    serials.length > 0 &&
    !overLimit &&
    !invalidRange &&
    !estimate.isPending &&
    (operation !== "summary" || Boolean(activeProfile));
  const rangeNote = invalidRange
    ? "The From chapter must come before To."
    : noChapters
      ? "This novel has no chapters to price."
      : serials.length === 0
        ? "No stored chapters in that range."
        : `${formatCount(serials.length)} stored ${
            serials.length === 1 ? "chapter" : "chapters"
          } in range${missing ? ` · ${formatCount(missing)} missing excluded` : ""}`;

  return (
    <section
      className={cn(
        "min-w-0 overflow-hidden rounded-lg border border-line bg-paper-soft/70",
        className,
      )}
    >
      <header className="flex items-start gap-3 border-b border-line px-5 py-4">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-paper-deep text-ink-soft">
          <Calculator className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h2 className="font-serif text-xl tracking-tight">Token calculator</h2>
          <p className="mt-1 max-w-3xl text-xs leading-relaxed text-ink-soft">
            Prices a chapter range with the same estimator and summary packer jobs use.
            {novel ? ` ${novel.title}.` : " Pick any novel to plan without opening it."}
          </p>
        </div>
        <span className="ml-auto shrink-0 text-[11px] text-ink-faint">
          {languageLabel(language)}
        </span>
      </header>

      <div className="px-5 py-5">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {novel ? null : (
            <div className="sm:col-span-2">
              <Select
                label="Novel"
                value={novelId}
                onChange={(event) => setSelectedNovelId(event.target.value)}
                disabled={novelsQuery.isPending || !novelsQuery.data?.items.length}
              >
                {novelsQuery.data?.items.length ? (
                  novelsQuery.data.items.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title} ({formatCount(item.chapter_count)})
                    </option>
                  ))
                ) : (
                  <option value="">{novelsQuery.isPending ? "Loading novels…" : "No novels"}</option>
                )}
              </Select>
            </div>
          )}
          <Input
            label="From chapter"
            type="number"
            min={1}
            max={lastSerial || undefined}
            value={from || ""}
            onChange={(event) => {
              setFrom(Number(event.target.value) || 0);
              setResult(null);
            }}
            disabled={noChapters}
          />
          <Input
            label="To chapter"
            type="number"
            min={1}
            max={lastSerial || undefined}
            value={to || ""}
            onChange={(event) => {
              setTo(Number(event.target.value) || 0);
              setResult(null);
            }}
            disabled={noChapters}
          />
          <Select
            label="Operation"
            value={operation}
            onChange={(event) => {
              setOperation(event.target.value as "translate" | "summary");
              setModel("");
              setResult(null);
            }}
          >
            <option value="translate">Translate</option>
            <option value="summary">Summary</option>
          </Select>
          <Select
            label="Model"
            value={activeModel}
            onChange={(event) => {
              setModel(event.target.value);
              setResult(null);
            }}
            disabled={modelsQuery.isPending || !models.length}
          >
            {models.length ? (
              models.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label} · {item.safe.rpm} RPM / {item.safe.rpd} RPD
                </option>
              ))
            ) : (
              <option value="">{modelsQuery.isPending ? "Loading models…" : "Unavailable"}</option>
            )}
          </Select>
          {operation === "summary" ? (
            <>
              <Select
                label="Summary profile"
                value={activeProfile}
                onChange={(event) => {
                  setProfile(event.target.value);
                  setResult(null);
                }}
                disabled={profilesQuery.isPending || !profiles.length}
              >
                {profiles.length ? (
                  profiles.map((item) => (
                    <option key={item.name} value={item.name}>
                      {item.name} ({item.min_pct}-{item.max_pct}%)
                    </option>
                  ))
                ) : (
                  <option value="">
                    {profilesQuery.isPending ? "Loading profiles…" : "No profiles"}
                  </option>
                )}
              </Select>
              <Input
                label="Chapters / request"
                type="number"
                min={1}
                max={100}
                value={activePerRequest}
                onChange={(event) => {
                  setPerRequest(event.target.value);
                  setResult(null);
                }}
              />
            </>
          ) : null}
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button onClick={calculate} disabled={!canCalculate}>
            {estimate.isPending ? <Spinner /> : <Calculator className="size-4" aria-hidden="true" />}
            Calculate
          </Button>
          <p className="text-[11px] leading-relaxed text-ink-faint">
            {rangeNote}
            {overLimit ? ` · keep it to ${MAX_CHAPTERS}` : ""}
          </p>
        </div>

        {novelsQuery.isError || tocQuery.isError ? (
          <p className="mt-3 flex items-start gap-2 rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs text-rust-deep">
            <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            {errorText(
              novelsQuery.error ?? tocQuery.error,
              "Could not load the chapter range for this novel.",
            )}
          </p>
        ) : null}

        {error ? (
          <p
            role="alert"
            className="mt-3 rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs text-rust-deep"
          >
            {error}
          </p>
        ) : null}

        {result ? (
          <div className="mt-5 border-t border-line pt-5">
            <p className="text-xs text-ink-faint">
              {result.novel_title} · {result.model} · {result.operation}
              {result.profile ? ` · ${result.profile}` : ""} · {languageLabel(result.language)}
            </p>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <Metric
                label="Chapters"
                value={formatCount(result.chapters)}
                note={`${formatCount(result.requests)} request${result.requests === 1 ? "" : "s"}`}
              />
              <Metric
                label="Per chapter"
                value={formatTokens(result.per_chapter.reserve)}
                note={`reserve · ${formatTokens(result.per_chapter.input_tokens)} in / ${formatTokens(
                  result.per_chapter.output_tokens,
                )} out`}
              />
              <Metric
                label="Total reserved"
                value={formatTokens(result.total_reserved)}
                note={`${formatTokens(result.total_input)} input · ${formatTokens(
                  result.total_output,
                )} output`}
              />
              <Metric
                label="Chapters / request"
                value={formatCount(result.chapters_per_request)}
                note={`groups ${result.groups.length ? result.groups.join(" + ") : "—"}`}
              />
              <Metric
                label="Daily cap"
                value={result.fits_rpd ? "Fits RPD" : "Over RPD"}
                tone={result.fits_rpd ? "good" : "bad"}
                note={`${formatCount(result.requests)} of ${formatCount(result.rpd_capacity)} requests`}
              />
              <Metric
                label="Estimated time"
                value={result.eta_seconds ? formatEta(result.eta_seconds * 1000) : "—"}
                note="RPM-limited · ~30 s/request"
              />
            </div>
            {result.warnings.length ? (
              <ul className="mt-4 space-y-2">
                {result.warnings.map((warning) => (
                  <li
                    key={warning}
                    className="flex items-start gap-2 rounded-md border border-rust/25 bg-rust/5 px-3 py-2 text-xs leading-relaxed text-rust-deep"
                  >
                    <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                    {warning}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-4 rounded-md border border-sage/30 bg-sage-soft/60 px-3 py-2 text-xs text-sage">
                No warnings.
              </p>
            )}
          </div>
        ) : null}
      </div>
    </section>
  );
}
