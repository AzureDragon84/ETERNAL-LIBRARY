import {
  CheckCircle2,
  Eye,
  Languages,
  Lock,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import type { GlossarySnapshot, GlossaryTermDetails } from "@/api/novelWorkspace";
import { useSaveGlossary, useSetGlossaryLock } from "@/api/novelWorkspace";
import { Button } from "@/components/ui/Button";
import { Pager } from "@/components/ui/Pager";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";
import { languageLabel } from "@/lib/languages";

type TermRow = { key: number; source: string; target: string };

type ColumnKey =
  | "type"
  | "subtype"
  | "render"
  | "gender"
  | "aliases"
  | "status"
  | "notes"
  | "pinyin_override"
  | "merged_into"
  | "locked"
  | "freq"
  | "first_serial"
  | "last_serial"
  | "confidence"
  | "pinyin";

const PAGE_SIZES = [25, 50, 100] as const;
const COLUMN_STORAGE_KEY = "glossary.terms.hidden-columns";

/** Every column except Source, Translation and Remove, which stay visible. */
const OPTIONAL_COLUMNS: { key: ColumnKey; label: string }[] = [
  { key: "type", label: "Type" },
  { key: "subtype", label: "Subtype" },
  { key: "render", label: "Render" },
  { key: "gender", label: "Gender" },
  { key: "aliases", label: "Aliases" },
  { key: "status", label: "Status" },
  { key: "notes", label: "Notes" },
  { key: "pinyin_override", label: "Pinyin override" },
  { key: "merged_into", label: "Merged into" },
  { key: "locked", label: "Locked" },
  { key: "freq", label: "Freq" },
  { key: "first_serial", label: "First ch." },
  { key: "last_serial", label: "Last ch." },
  { key: "confidence", label: "Confidence" },
  { key: "pinyin", label: "Pinyin" },
];

function readHiddenColumns(): Set<string> {
  try {
    const raw = window.localStorage.getItem(COLUMN_STORAGE_KEY);
    if (!raw) return new Set();
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return new Set();
    return new Set(parsed.filter((key): key is string => typeof key === "string"));
  } catch {
    return new Set();
  }
}

function detailText(value: string | number | null | undefined): string {
  if (value === undefined || value === null || value === "") return "—";
  return String(value);
}

/** The values a filter select can offer, in a stable order. */
function distinct(values: Array<string | null | undefined>): string[] {
  return [...new Set(values.map((value) => (value ?? "").trim()).filter(Boolean))].sort();
}

export function GlossaryTermsPanel({
  novelId,
  language,
  snapshot,
  isPending,
  isError,
  error,
  isFetching,
  reloadToken,
  onReload,
  onBuild,
  onSaved,
}: {
  novelId: string;
  language: string;
  snapshot: GlossarySnapshot | undefined;
  isPending: boolean;
  isError: boolean;
  error: unknown;
  isFetching: boolean;
  reloadToken: number;
  onReload: () => void;
  onBuild: () => void;
  onSaved: () => void;
}) {
  const saveGlossary = useSaveGlossary(novelId);
  const lockGlossary = useSetGlossaryLock(novelId);
  const [termRows, setTermRows] = useState<TermRow[]>([]);
  const [termFilter, setTermFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [confidenceFilter, setConfidenceFilter] = useState("");
  const [verdictFilter, setVerdictFilter] = useState("");
  const [termPage, setTermPage] = useState(0);
  const [pageSize, setPageSize] = useState<number>(PAGE_SIZES[1]);
  const [hiddenColumns, setHiddenColumns] = useState<Set<string>>(readHiddenColumns);
  const [columnsOpen, setColumnsOpen] = useState(false);
  const nextTermKey = useRef(0);
  const loadedTermsKey = useRef("");

  const terms = snapshot?.terms ?? {};
  const details = snapshot?.details ?? {};
  const versions = snapshot?.versions ?? {};
  const review = snapshot?.review ?? {};
  const revision = snapshot?.revision ?? 0;
  const lockedSet = useMemo(() => new Set(snapshot?.locked ?? []), [snapshot?.locked]);
  const termCount = Object.keys(terms).length;

  // Write on every change, not in an effect: a quick reload must keep the choice.
  function persistColumns(next: Set<string>) {
    try {
      window.localStorage.setItem(COLUMN_STORAGE_KEY, JSON.stringify([...next]));
    } catch {
      // A browser with storage disabled just keeps the choice for this page.
    }
  }

  useEffect(() => {
    if (!snapshot) return;
    const key = `${language}:${reloadToken}`;
    if (loadedTermsKey.current === key) return;
    loadedTermsKey.current = key;
    let keySeed = 0;
    setTermRows(
      Object.entries(snapshot.terms).map(([source, target]) => ({
        key: keySeed++,
        source,
        target,
      })),
    );
    nextTermKey.current = keySeed;
  }, [language, reloadToken, snapshot]);

  useEffect(() => {
    setTermPage(0);
  }, [confidenceFilter, pageSize, statusFilter, termFilter, typeFilter, verdictFilter]);

  const isDirty = useMemo(() => {
    const saved = snapshot?.terms ?? {};
    const seen = new Set<string>();
    for (const row of termRows) {
      const source = row.source.trim();
      const target = row.target.trim();
      if (!source || !target || seen.has(source)) return true;
      seen.add(source);
      if (saved[source] !== target) return true;
    }
    return Object.keys(saved).some((source) => !seen.has(source));
  }, [snapshot, termRows]);

  const typeOptions = useMemo(
    () => distinct(Object.values(details).map((detail) => detail.type)),
    [details],
  );
  const statusOptions = useMemo(
    () => distinct(Object.values(details).map((detail) => detail.status)),
    [details],
  );
  const confidenceOptions = useMemo(
    () => distinct(Object.values(details).map((detail) => detail.confidence)),
    [details],
  );

  const filteredRows = useMemo(() => {
    const needle = termFilter.trim().toLowerCase();
    return termRows.filter((row) => {
      const detail = details[row.source] ?? details[row.source.trim()];
      if (typeFilter && (detail?.type ?? "").trim() !== typeFilter) return false;
      if (statusFilter && (detail?.status ?? "").trim() !== statusFilter) return false;
      if (confidenceFilter && (detail?.confidence ?? "").trim() !== confidenceFilter) {
        return false;
      }
      if (verdictFilter) {
        const call = (review[row.source] ?? review[row.source.trim()])?.call
          ?.trim()
          .toLowerCase();
        if (verdictFilter === "none" && call) return false;
        if (verdictFilter === "other" && (!call || call === "keep" || call === "drop")) {
          return false;
        }
        if (verdictFilter !== "none" && verdictFilter !== "other" && call !== verdictFilter) {
          return false;
        }
      }
      if (!needle) return true;
      return (
        row.source.toLowerCase().includes(needle) || row.target.toLowerCase().includes(needle)
      );
    });
  }, [
    confidenceFilter,
    details,
    review,
    statusFilter,
    termFilter,
    termRows,
    typeFilter,
    verdictFilter,
  ]);
  // Count the calls on the rows shown, so the numbers follow the search.
  const callCounts = useMemo(() => {
    const byCall: Record<string, number> = {};
    let none = 0;
    for (const row of filteredRows) {
      const call = (review[row.source] ?? review[row.source.trim()])?.call?.trim().toLowerCase();
      if (!call) none += 1;
      else byCall[call] = (byCall[call] ?? 0) + 1;
    }
    const otherKeys = Object.keys(byCall).filter((key) => key !== "keep" && key !== "drop");
    return {
      keep: byCall.keep ?? 0,
      drop: byCall.drop ?? 0,
      other: otherKeys.reduce((sum, key) => sum + byCall[key], 0),
      otherBreakdown: otherKeys.map((key) => `${byCall[key]} ${key}`).join(", "),
      none,
    };
  }, [filteredRows, review]);
  const hasReview = Object.keys(review).length > 0;
  const pageCount = Math.max(1, Math.ceil(filteredRows.length / pageSize));
  const safePage = Math.min(termPage, pageCount - 1);
  const visibleRows = filteredRows.slice(safePage * pageSize, (safePage + 1) * pageSize);

  function showColumn(key: ColumnKey): boolean {
    return !hiddenColumns.has(key);
  }

  function toggleColumn(key: ColumnKey) {
    const next = new Set(hiddenColumns);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    setHiddenColumns(next);
    persistColumns(next);
  }

  function showAllColumns() {
    const next = new Set<string>();
    setHiddenColumns(next);
    persistColumns(next);
  }

  function addTerm() {
    setTermFilter("");
    setTermPage(0);
    setTermRows((rows) => [
      { key: nextTermKey.current++, source: "", target: "" },
      ...rows,
    ]);
  }

  const filtersActive = Boolean(typeFilter || statusFilter || confidenceFilter || verdictFilter);

  function clearFilters() {
    setTypeFilter("");
    setStatusFilter("");
    setConfidenceFilter("");
    setVerdictFilter("");
  }

  function updateTerm(key: number, field: "source" | "target", value: string) {
    setTermRows((rows) =>
      rows.map((row) => (row.key === key ? { ...row, [field]: value } : row)),
    );
  }

  function removeTerm(key: number) {
    setTermRows((rows) => rows.filter((row) => row.key !== key));
  }

  function toggleLock(row: TermRow) {
    const source = row.source.trim();
    if (!source || !terms[source] || isDirty || saveGlossary.isPending || lockGlossary.isPending) {
      return;
    }
    const locked = !lockedSet.has(source);
    lockGlossary.mutate(
      { language, source, locked, revision },
      {
        onSuccess: (_entry, vars) => {
          toast.success(`${source} is ${vars.locked ? "locked" : "unlocked"}`);
        },
        onError: (cause) => toast.error(errorText(cause, "Could not change the lock")),
      },
    );
  }

  function saveTerms() {
    const next: Record<string, string> = {};
    for (const row of termRows) {
      const source = row.source.trim();
      const target = row.target.trim();
      if (!source) continue;
      if (!target) {
        toast.error(`Add a translation for “${source}”.`);
        return;
      }
      next[source] = target;
    }
    if (Object.keys(next).length === 0) {
      toast.error("Add at least one glossary term.");
      return;
    }
    saveGlossary.mutate(
      { language, terms: next, revision },
      {
        onSuccess: (saved) => {
          let keySeed = 0;
          setTermRows(
            Object.entries(saved).map(([source, target]) => ({
              key: keySeed++,
              source,
              target,
            })),
          );
          nextTermKey.current = keySeed;
          onSaved();
          toast.success("Glossary saved");
        },
        onError: (cause) => toast.error(errorText(cause, "Could not save the glossary")),
      },
    );
  }

  function reload() {
    loadedTermsKey.current = "";
    onReload();
  }

  const hiddenCount = OPTIONAL_COLUMNS.filter((column) =>
    hiddenColumns.has(column.key),
  ).length;
  const shownCount = OPTIONAL_COLUMNS.length - hiddenCount;

  return (
    <div role="tabpanel" aria-label="Terms" className="mt-5">
      <section className="rounded-lg border border-line bg-paper-soft/60 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-serif text-2xl tracking-tight">Terms</h2>
            <p className="mt-1 text-xs leading-relaxed text-ink-soft">
              Source term to {languageLabel(language)} translation. These terms are injected
              into future translations.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="quiet" className="h-9 text-xs" onClick={addTerm}>
              <Plus className="size-3.5" aria-hidden="true" />
              Add term
            </Button>
            <Button className="h-9 text-xs" onClick={saveTerms} disabled={saveGlossary.isPending}>
              {saveGlossary.isPending ? <Spinner /> : <CheckCircle2 className="size-3.5" />}
              Save glossary
            </Button>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <label className="relative min-w-56 flex-1">
            <Search
              className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-ink-faint"
              aria-hidden="true"
            />
            <input
              type="search"
              value={termFilter}
              onChange={(event) => setTermFilter(event.target.value)}
              placeholder="Search term or translation"
              aria-label="Search glossary terms"
              className="h-10 w-full rounded-md border border-line bg-paper-soft pl-8 pr-3 text-sm text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
            />
          </label>
          <label className="flex items-center gap-2 text-xs text-ink-soft">
            Show
            <select
              value={pageSize}
              onChange={(event) => setPageSize(Number(event.target.value))}
              className="h-10 rounded-md border border-line bg-paper-soft px-2 text-sm text-ink focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
            >
              {PAGE_SIZES.map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </select>
          </label>
          <div className="relative">
            <Button
              variant="quiet"
              className="h-10 text-xs"
              aria-expanded={columnsOpen}
              onClick={() => setColumnsOpen((open) => !open)}
            >
              <Eye className="size-3.5" aria-hidden="true" />
              Columns
              {hiddenCount ? ` (${shownCount}/${OPTIONAL_COLUMNS.length})` : ""}
            </Button>
            {columnsOpen ? (
              <>
                <button
                  type="button"
                  aria-label="Close the column menu"
                  className="fixed inset-0 z-10 cursor-default bg-transparent"
                  onClick={() => setColumnsOpen(false)}
                />
                <div className="absolute right-0 z-20 mt-1 w-72 rounded-md border border-line bg-paper p-3 text-left shadow-xl">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-ink-faint">
                      Show columns
                    </span>
                    <button
                      type="button"
                      onClick={showAllColumns}
                      className="text-[11px] text-rust-deep underline underline-offset-2"
                    >
                      Show all
                    </button>
                  </div>
                  <div className="mt-2 grid max-h-72 grid-cols-2 gap-x-3 gap-y-1 overflow-y-auto">
                    {OPTIONAL_COLUMNS.map((column) => (
                      <label
                        key={column.key}
                        className="flex items-center gap-2 text-xs text-ink-soft"
                      >
                        <input
                          type="checkbox"
                          checked={showColumn(column.key)}
                          onChange={() => toggleColumn(column.key)}
                          className="size-3.5 accent-rust"
                        />
                        {column.label}
                      </label>
                    ))}
                  </div>
                  <p className="mt-2 text-[10px] leading-relaxed text-ink-faint">
                    Your choice is saved in this browser and stays after a reload.
                  </p>
                </div>
              </>
            ) : null}
          </div>
          <Button
            variant="quiet"
            className="h-10 text-xs"
            onClick={reload}
            disabled={isFetching}
          >
            <RefreshCw className="size-3.5" aria-hidden="true" />
            Reload
          </Button>
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-ink-faint">
            Filter
          </span>
          <select
            value={typeFilter}
            onChange={(event) => setTypeFilter(event.target.value)}
            aria-label="Filter by type"
            className="h-8 rounded-md border border-line bg-paper-soft px-2 text-xs text-ink focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
          >
            <option value="">All types</option>
            {typeOptions.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          <select
            value={statusFilter}
            onChange={(event) => setStatusFilter(event.target.value)}
            aria-label="Filter by status"
            className="h-8 rounded-md border border-line bg-paper-soft px-2 text-xs text-ink focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
          >
            <option value="">All statuses</option>
            {statusOptions.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          <select
            value={confidenceFilter}
            onChange={(event) => setConfidenceFilter(event.target.value)}
            aria-label="Filter by confidence"
            className="h-8 rounded-md border border-line bg-paper-soft px-2 text-xs text-ink focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
          >
            <option value="">All confidence</option>
            {confidenceOptions.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          <select
            value={verdictFilter}
            onChange={(event) => setVerdictFilter(event.target.value)}
            aria-label="Filter by review verdict"
            className="h-8 rounded-md border border-line bg-paper-soft px-2 text-xs text-ink focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
          >
            <option value="">All verdicts</option>
            <option value="keep">Keep</option>
            <option value="drop">Drop</option>
            <option value="other">Other</option>
            <option value="none">No review</option>
          </select>
          {filtersActive ? (
            <button
              type="button"
              onClick={clearFilters}
              className="text-[11px] text-rust-deep underline underline-offset-2"
            >
              Clear filters
            </button>
          ) : null}
        </div>

        <p className="mt-2 text-[11px] leading-relaxed text-ink-faint">
          Type, subtype, render, aliases, status, notes, confidence and pinyin come from the
          validator. Frequency and chapter numbers come from the chapter text: a build fills them
          for saved terms, and a hand-added term gets them when a later build finds it in the text.
          The keep/drop review comes from a CSV import on the Data tab.
        </p>

        {hasReview ? (
          <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px]">
            <span className="rounded-full border border-sage/30 bg-sage-soft px-2.5 py-1 font-medium text-sage">
              Keep {formatCount(callCounts.keep)}
            </span>
            <span className="rounded-full border border-rust/30 bg-rust/5 px-2.5 py-1 font-medium text-rust-deep">
              Drop {formatCount(callCounts.drop)}
            </span>
            <span
              className="rounded-full border border-line bg-paper-deep/50 px-2.5 py-1 font-medium text-ink-soft"
              title={
                callCounts.otherBreakdown
                  ? `Other calls: ${callCounts.otherBreakdown}`
                  : "Merge, fix and check calls"
              }
            >
              Other {formatCount(callCounts.other)}
            </span>
            {callCounts.none ? (
              <span className="rounded-full border border-dashed border-line px-2.5 py-1 text-ink-faint">
                No review {formatCount(callCounts.none)}
              </span>
            ) : null}
            {termFilter.trim() ? (
              <span className="text-ink-faint">
                of {formatCount(filteredRows.length)} matching · {formatCount(termRows.length)} loaded
              </span>
            ) : null}
          </div>
        ) : null}

        {isPending ? (
          <div className="flex items-center gap-2 py-8 text-sm text-ink-soft">
            <Spinner className="text-rust" />
            Loading glossary…
          </div>
        ) : isError ? (
          <div className="mt-5 rounded-md border border-rust/30 bg-rust/5 p-4">
            <p className="text-sm text-rust-deep">
              {errorText(error, "Could not load this glossary.")}
            </p>
            <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={onReload}>
              Try again
            </Button>
          </div>
        ) : termRows.length === 0 ? (
          <div className="mt-5 rounded-md border border-dashed border-line px-5 py-10 text-center">
            <Languages className="mx-auto size-6 text-ink-faint" aria-hidden="true" />
            <p className="mt-2 text-sm text-ink-soft">
              No terms yet. Build the glossary or add one by hand.
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              <Button className="h-9 text-xs" onClick={onBuild}>
                <Sparkles className="size-3.5" aria-hidden="true" />
                Build glossary
              </Button>
              <Button variant="quiet" className="h-9 text-xs" onClick={addTerm}>
                <Plus className="size-3.5" aria-hidden="true" />
                Add term
              </Button>
            </div>
          </div>
        ) : visibleRows.length === 0 ? (
          <p className="mt-5 rounded-md border border-dashed border-line px-4 py-8 text-center text-sm text-ink-soft">
            No terms match the search and filters.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto rounded-md border border-line">
            <table className="w-full min-w-[960px] border-collapse text-left text-xs">
              <thead className="bg-paper-deep/50 text-[10px] uppercase tracking-[0.12em] text-ink-faint">
                <tr>
                  <th className="px-3 py-2 font-medium">Source</th>
                  <th className="px-3 py-2 font-medium">Translation</th>
                  {showColumn("type") ? <th className="px-3 py-2 font-medium">Type</th> : null}
                  {showColumn("subtype") ? <th className="px-3 py-2 font-medium">Subtype</th> : null}
                  {showColumn("render") ? <th className="px-3 py-2 font-medium">Render</th> : null}
                  {showColumn("gender") ? <th className="px-3 py-2 font-medium">Gender</th> : null}
                  {showColumn("aliases") ? <th className="px-3 py-2 font-medium">Aliases</th> : null}
                  {showColumn("status") ? <th className="px-3 py-2 font-medium">Status</th> : null}
                  {showColumn("notes") ? <th className="px-3 py-2 font-medium">Notes</th> : null}
                  {showColumn("pinyin_override") ? (
                    <th className="px-3 py-2 font-medium">Pinyin override</th>
                  ) : null}
                  {showColumn("merged_into") ? (
                    <th className="px-3 py-2 font-medium">Merged into</th>
                  ) : null}
                  {showColumn("locked") ? <th className="px-3 py-2 font-medium">Locked</th> : null}
                  {showColumn("freq") ? (
                    <th className="px-3 py-2 text-right font-medium">Freq</th>
                  ) : null}
                  {showColumn("first_serial") ? (
                    <th className="px-3 py-2 text-right font-medium">First ch.</th>
                  ) : null}
                  {showColumn("last_serial") ? (
                    <th className="px-3 py-2 text-right font-medium">Last ch.</th>
                  ) : null}
                  {showColumn("confidence") ? (
                    <th className="px-3 py-2 font-medium">Confidence</th>
                  ) : null}
                  {showColumn("pinyin") ? <th className="px-3 py-2 font-medium">Pinyin</th> : null}
                  <th className="px-3 py-2 font-medium">
                    <span className="sr-only">Remove</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/70">
                {visibleRows.map((row) => {
                  const source = row.source.trim();
                  const locked = lockedSet.has(source);
                  const detail: GlossaryTermDetails | undefined =
                    details[source] ?? details[row.source];
                  const version = versions[row.source] ?? versions[source] ?? 1;
                  const pinyin =
                    (detail?.pinyin ?? "").trim() || (detail?.pinyin_override ?? "").trim();
                  const aliases = (detail?.aliases ?? []).filter(Boolean).join(", ");
                  return (
                    <tr key={row.key} className="align-top">
                      <td className="px-3 py-2">
                        <input
                          value={row.source}
                          onChange={(event) => updateTerm(row.key, "source", event.target.value)}
                          placeholder="lantern"
                          aria-label={`Source term ${row.key + 1}`}
                          className="h-9 w-40 rounded-md border border-line bg-paper-soft px-2 text-sm text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
                        />
                        <span
                          className="mt-1 block text-[10px] text-ink-faint"
                          title="Changes only when the saved translation changes"
                        >
                          v{version}
                        </span>
                      </td>
                      <td className="px-3 py-2">
                        <input
                          value={row.target}
                          onChange={(event) => updateTerm(row.key, "target", event.target.value)}
                          placeholder="lanterne"
                          aria-label={`Translation ${row.key + 1}`}
                          className="h-9 w-48 rounded-md border border-line bg-paper-soft px-2 text-sm text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
                        />
                      </td>
                      {showColumn("type") ? (
                        <td className="whitespace-nowrap px-3 py-2 text-ink-soft">
                          {detailText(detail?.type)}
                        </td>
                      ) : null}
                      {showColumn("subtype") ? (
                        <td className="whitespace-nowrap px-3 py-2 text-ink-soft">
                          {detailText(detail?.subtype)}
                        </td>
                      ) : null}
                      {showColumn("render") ? (
                        <td className="whitespace-nowrap px-3 py-2 text-ink-soft">
                          {detailText(detail?.render)}
                        </td>
                      ) : null}
                      {showColumn("gender") ? (
                        <td className="whitespace-nowrap px-3 py-2 text-ink-soft">
                          {detailText(detail?.gender)}
                        </td>
                      ) : null}
                      {showColumn("aliases") ? (
                        <td className="px-3 py-2 text-ink-soft">{detailText(aliases)}</td>
                      ) : null}
                      {showColumn("status") ? (
                        <td className="whitespace-nowrap px-3 py-2 text-ink-soft">
                          {detailText(detail?.status)}
                        </td>
                      ) : null}
                      {showColumn("notes") ? (
                        <td
                          className="max-w-48 truncate px-3 py-2 text-ink-soft"
                          title={detail?.notes}
                        >
                          {detailText(detail?.notes)}
                        </td>
                      ) : null}
                      {showColumn("pinyin_override") ? (
                        <td className="whitespace-nowrap px-3 py-2 text-ink-soft">
                          {detailText(detail?.pinyin_override)}
                        </td>
                      ) : null}
                      {showColumn("merged_into") ? (
                        <td className="whitespace-nowrap px-3 py-2 text-ink-soft">
                          {detailText(detail?.merged_into)}
                        </td>
                      ) : null}
                      {showColumn("locked") ? (
                        <td className="px-3 py-2">
                          <label
                            className="inline-flex items-center gap-1 text-[10px] text-ink-faint"
                            title={
                              isDirty
                                ? "Save or reload before changing a lock"
                                : "Locks protect this term from automatic changes"
                            }
                          >
                            <input
                              type="checkbox"
                              checked={locked}
                              onChange={() => toggleLock(row)}
                              disabled={
                                !terms[source] ||
                                isDirty ||
                                saveGlossary.isPending ||
                                lockGlossary.isPending
                              }
                              className="size-3 accent-rust"
                              aria-label={`${locked ? "Unlock" : "Lock"} ${source || "term"}`}
                            />
                            <Lock className="size-3" aria-hidden="true" />
                            {locked ? "Locked" : "Lock"}
                          </label>
                        </td>
                      ) : null}
                      {showColumn("freq") ? (
                        <td className="px-3 py-2 text-right tabular-nums text-ink-soft">
                          {detailText(detail?.freq)}
                        </td>
                      ) : null}
                      {showColumn("first_serial") ? (
                        <td className="px-3 py-2 text-right tabular-nums text-ink-soft">
                          {detailText(detail?.first_serial)}
                        </td>
                      ) : null}
                      {showColumn("last_serial") ? (
                        <td className="px-3 py-2 text-right tabular-nums text-ink-soft">
                          {detailText(detail?.last_serial)}
                        </td>
                      ) : null}
                      {showColumn("confidence") ? (
                        <td className="whitespace-nowrap px-3 py-2 text-ink-soft">
                          {detailText(detail?.confidence)}
                        </td>
                      ) : null}
                      {showColumn("pinyin") ? (
                        <td className="whitespace-nowrap px-3 py-2 text-ink-soft">
                          {detailText(pinyin)}
                        </td>
                      ) : null}
                      <td className="px-3 py-2">
                        <button
                          type="button"
                          onClick={() => removeTerm(row.key)}
                          className="inline-flex size-9 items-center justify-center rounded-md text-ink-faint transition-colors hover:bg-rust/10 hover:text-rust-deep"
                          aria-label={`Remove ${row.source || "term"}`}
                          title="Remove term"
                        >
                          <X className="size-4" aria-hidden="true" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line/80 pt-4">
          <Pager
            page={safePage}
            limit={pageSize}
            total={filteredRows.length}
            onPage={setTermPage}
          />
          <span className="text-[11px] text-ink-faint">
            {formatCount(termRows.length)} loaded
            {termFilter.trim() ? ` · ${formatCount(filteredRows.length)} matching` : ""}
            {" · "}
            {formatCount(termCount)} saved
          </span>
        </div>
      </section>
    </div>
  );
}
