import { RotateCcw, Save, Search } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import {
  useResetAllSourceRateLimits,
  useResetSourceRateLimit,
  useSetSourceRateLimit,
  useSourceRateLimits,
  type SourceRateLimit,
} from "@/api/sourceLimits";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";

const MIN_RPS = 0.1;
const MAX_RPS = 50;

function formatRps(value: number | null): string {
  if (value === null) return "—";
  return Number(value.toFixed(2)).toString();
}

function overrideValue(row: SourceRateLimit): string {
  return row.override_rps === null ? "" : String(row.override_rps);
}

function countLabel(count: number, singular: string, plural: string): string {
  return `${formatCount(count)} ${count === 1 ? singular : plural}`;
}

export function SourceRateLimitsPanel() {
  const limits = useSourceRateLimits();
  const setLimit = useSetSourceRateLimit();
  const resetLimit = useResetSourceRateLimit();
  const resetAll = useResetAllSourceRateLimits();

  const [search, setSearch] = useState("");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const rows = limits.data ?? [];
  const term = search.trim().toLowerCase();
  const visibleRows = rows.filter(
    (row) =>
      !term ||
      row.domain.toLowerCase().includes(term) ||
      row.url.toLowerCase().includes(term) ||
      row.language.toLowerCase().includes(term),
  );

  function valueFor(row: SourceRateLimit): string {
    return draft[row.domain] ?? overrideValue(row);
  }

  function isDirty(row: SourceRateLimit): boolean {
    const raw = draft[row.domain];
    if (raw === undefined) return false;
    const text = raw.trim();
    if (!text) return row.override_rps !== null;
    const value = Number(text);
    return !Number.isFinite(value) || value !== row.override_rps;
  }

  const dirtyRows = rows.filter(isDirty);
  const hasOverrides = rows.some((row) => row.override_rps !== null);
  const busy = saving || setLimit.isPending || resetLimit.isPending || resetAll.isPending;

  function setValue(domain: string, value: string): void {
    setDraft((current) => ({ ...current, [domain]: value }));
  }

  function clearDomain(domain: string): void {
    setDraft((current) => {
      if (!(domain in current)) return current;
      const next = { ...current };
      delete next[domain];
      return next;
    });
  }

  async function save(): Promise<void> {
    setFormError(null);
    if (dirtyRows.length === 0) return;

    const changes: Array<{ row: SourceRateLimit; value: number | null }> = [];
    for (const row of dirtyRows) {
      const text = valueFor(row).trim();
      if (!text) {
        changes.push({ row, value: null });
        continue;
      }
      const value = Number(text);
      if (!Number.isFinite(value) || value < MIN_RPS || value > MAX_RPS) {
        const message = `${row.domain} must be between ${MIN_RPS} and ${MAX_RPS} requests per second.`;
        setFormError(message);
        return;
      }
      changes.push({ row, value });
    }

    setSaving(true);
    try {
      for (const change of changes) {
        if (change.value === null) {
          await resetLimit.mutateAsync(change.row.domain);
        } else {
          await setLimit.mutateAsync({
            domain: change.row.domain,
            requestsPerSecond: change.value,
          });
        }
      }
      setDraft({});
      toast.success(`${countLabel(changes.length, "rate limit", "rate limits")} saved`);
    } catch (cause) {
      setFormError(errorText(cause, "Could not save the rate limits."));
    } finally {
      setSaving(false);
    }
  }

  function resetOne(row: SourceRateLimit): void {
    setFormError(null);
    resetLimit.mutate(row.domain, {
      onSuccess: () => {
        clearDomain(row.domain);
        toast.success(`${row.domain} reset to ${formatRps(row.default_rps)} RPS`);
      },
      onError: (cause) => setFormError(errorText(cause, "Could not reset the rate limit.")),
    });
  }

  function resetEvery(): void {
    if (!window.confirm("Reset every source to its declared request rate?")) return;
    setFormError(null);
    resetAll.mutate(undefined, {
      onSuccess: (count) => {
        setDraft({});
        toast.success(`${countLabel(count, "override", "overrides")} reset`);
      },
      onError: (cause) => setFormError(errorText(cause, "Could not reset the rate limits.")),
    });
  }

  return (
    <section className="min-w-0 rounded-lg border border-line bg-paper-soft/70">
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line px-5 py-5">
        <div>
          <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-rust">
            rate limits
          </p>
          <h2 className="mt-1 font-serif text-2xl tracking-tight">Rate limits</h2>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-soft">
            The request pace for each source. An override replaces the pace declared by the
            crawler. A higher value is faster and more likely to be blocked.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] text-ink-faint">
            {dirtyRows.length > 0
              ? `${formatCount(dirtyRows.length)} unsaved`
              : "No changes"}
          </span>
          <Button
            variant="quiet"
            className="h-9 px-3 text-xs"
            onClick={resetEvery}
            disabled={busy || (!hasOverrides && Object.keys(draft).length === 0)}
          >
            {resetAll.isPending ? <Spinner /> : <RotateCcw className="size-3.5" aria-hidden="true" />}
            Reset all
          </Button>
          <Button
            className="h-9 text-xs"
            onClick={save}
            disabled={busy || dirtyRows.length === 0}
          >
            {saving || setLimit.isPending || resetLimit.isPending ? (
              <Spinner />
            ) : (
              <Save className="size-3.5" aria-hidden="true" />
            )}
            Save changes
          </Button>
        </div>
      </header>

      {formError ? (
        <p
          role="alert"
          className="mx-5 mt-4 rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs text-rust-deep"
        >
          {formError}
        </p>
      ) : null}

      <div className="space-y-4 px-5 py-5">
        <label className="relative block max-w-md">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-ink-faint"
            aria-hidden="true"
          />
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search source or language"
            aria-label="Search sources"
            className="h-10 w-full rounded-md border border-line bg-paper-soft pl-8 pr-3 text-sm text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
          />
        </label>

        <p className="text-[11px] text-ink-soft">
          Changing a value affects new requests. The scraper can slow down again after a site
          refuses requests. The per-source job cap still uses the declared value.
        </p>

        {limits.isError ? (
          <div className="rounded-md border border-rust/30 bg-rust/5 p-4">
            <p className="text-sm text-rust-deep">
              {errorText(limits.error, "Could not load the source rate limits.")}
            </p>
            <Button
              variant="quiet"
              className="mt-3 h-8 text-xs"
              onClick={() => limits.refetch()}
            >
              Try again
            </Button>
          </div>
        ) : limits.isPending ? (
          <div className="flex items-center gap-2 py-6 text-sm text-ink-soft">
            <Spinner className="text-rust" />
            Loading sources…
          </div>
        ) : visibleRows.length === 0 ? (
          <p className="rounded-md border border-dashed border-line px-4 py-8 text-center text-sm text-ink-soft">
            No source matches this search.
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-line">
            <table className="w-full min-w-[40rem] border-collapse text-left text-sm">
              <thead className="bg-paper-deep/60 text-[10px] uppercase tracking-[0.14em] text-ink-faint">
                <tr>
                  <th className="px-3 py-2.5 font-medium">Source</th>
                  <th className="px-3 py-2.5 font-medium">Language</th>
                  <th className="px-3 py-2.5 text-right font-medium">Declared</th>
                  <th className="px-3 py-2.5 text-right font-medium">Override</th>
                  <th className="px-3 py-2.5 text-right font-medium">Effective</th>
                  <th className="px-3 py-2.5 text-right font-medium">Action</th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.map((row) => {
                  const text = valueFor(row).trim();
                  const typed = text ? Number(text) : null;
                  const effective =
                    typed !== null && Number.isFinite(typed) ? typed : row.effective_rps;
                  return (
                    <tr
                      key={row.domain}
                      className={`border-t border-line/80 ${row.disabled ? "opacity-60" : ""}`}
                    >
                      <td className="px-3 py-3">
                        <p className="font-medium text-ink">{row.domain}</p>
                        {row.disabled ? (
                          <p className="text-[10px] uppercase tracking-wide text-ink-faint">
                            disabled
                          </p>
                        ) : null}
                      </td>
                      <td className="px-3 py-3 text-xs uppercase text-ink-soft">
                        {row.language}
                      </td>
                      <td className="px-3 py-3 text-right tabular-nums text-ink-soft">
                        {formatRps(row.default_rps)}
                      </td>
                      <td className="px-3 py-3 text-right">
                        <input
                          type="number"
                          min={MIN_RPS}
                          max={MAX_RPS}
                          step="0.1"
                          value={valueFor(row)}
                          placeholder="default"
                          aria-label={`Override for ${row.domain}`}
                          disabled={busy}
                          onChange={(event) => setValue(row.domain, event.target.value)}
                          className="h-9 w-24 rounded-md border border-line bg-paper-soft px-2 text-right text-sm tabular-nums text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20 disabled:cursor-not-allowed disabled:opacity-60"
                        />
                      </td>
                      <td className="px-3 py-3 text-right font-medium tabular-nums text-ink">
                        {formatRps(effective)}
                      </td>
                      <td className="px-3 py-3 text-right">
                        <Button
                          variant="quiet"
                          className="h-8 px-2 text-xs"
                          onClick={() => resetOne(row)}
                          disabled={busy || row.override_rps === null}
                          title={`Reset ${row.domain} to its declared rate`}
                        >
                          Reset
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <footer className="border-t border-line px-5 py-3 text-[11px] text-ink-faint">
        Reset deletes the override. The source keeps the value declared in its crawler.
      </footer>
    </section>
  );
}
