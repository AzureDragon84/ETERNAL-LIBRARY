import { Inbox, Link2, RefreshCw, Search, Send } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import type { Job, JobListParams, JobStatusValue, JobTypeValue } from "@/api/jobs";
import { useCreateFetchJob, useCreateSearchJob, useJobs } from "@/api/jobs";
import { useSources, type SourceItem } from "@/api/sources";
import { ExportBuilder } from "@/components/exports/ExportBuilder";
import { JobCard } from "@/components/jobs/JobCard";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Pager } from "@/components/ui/Pager";
import { Select } from "@/components/ui/Select";
import { Spinner } from "@/components/ui/Spinner";
import { Textarea } from "@/components/ui/Textarea";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { JOB_TYPE_GROUPS, JOB_TYPE_LABELS } from "@/lib/jobs";

const PAGE_SIZE = 20;
const MAX_URLS = 200;

// One paste can hold many links, separated by newlines, spaces or commas. Anything that
// is not an http(s) URL comes back as invalid instead of being silently dropped.
function parseLinks(text: string): { urls: string[]; invalid: string[] } {
  const urls: string[] = [];
  const invalid: string[] = [];
  const seen = new Set<string>();
  for (const item of text.split(/[\s,]+/)) {
    if (!item) continue;
    let parsed: URL;
    try {
      parsed = new URL(item);
    } catch {
      invalid.push(item);
      continue;
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      invalid.push(item);
      continue;
    }
    const normalized = parsed.toString();
    if (seen.has(normalized)) continue;
    seen.add(normalized);
    urls.push(normalized);
  }
  return { urls, invalid };
}

type DroppedLink = { url: string; reason: string };

// The server keys a source by its hostname with `www.` removed (and keeps a
// non-default port), so pasted links are matched the same way. Every value here
// has already been parsed by `parseLinks`, so this cannot throw.
function linkHost(url: string): string {
  return new URL(url).host.toLowerCase().replace(/^www\./, "");
}

// Split a paste into links this install can fetch and links it cannot, so one
// unsupported entry never takes the rest of the batch down with it.
function partitionLinks(
  urls: string[],
  invalid: string[],
  registry: SourceItem[] | null,
): { ready: string[]; dropped: DroppedLink[] } {
  const dropped: DroppedLink[] = invalid.map((url) => ({ url, reason: "not a page URL" }));
  if (!registry || registry.length === 0) return { ready: urls, dropped };

  const known = new Map<string, SourceItem>();
  for (const source of registry) {
    if (source.domain) known.set(source.domain, source);
  }

  const ready: string[] = [];
  for (const url of urls) {
    const host = linkHost(url);
    const source = known.get(host);
    if (!source) {
      dropped.push({ url, reason: `no source supports ${host}` });
    } else if (source.is_disabled) {
      dropped.push({
        url,
        reason: `source is disabled${source.disable_reason ? ` — ${source.disable_reason}` : ""}`,
      });
    } else {
      ready.push(url);
    }
  }
  return { ready, dropped };
}

type RequestMode = "url" | "search";
type StatusFilter = "" | "queued" | "running" | "done" | "failed" | "canceled" | "paused";

// Mirrors the server's JobStatus enum, in the order a job moves through it.
const STATUS_FILTERS: Array<{ value: StatusFilter; label: string; status?: JobStatusValue }> = [
  { value: "", label: "All" },
  { value: "queued", label: "Queued", status: 0 },
  { value: "running", label: "Running", status: 1 },
  { value: "done", label: "Done", status: 2 },
  { value: "failed", label: "Failed", status: 3 },
  { value: "canceled", label: "Canceled", status: 4 },
  { value: "paused", label: "Paused", status: 5 },
];

function parseStatusFilter(value: string | null): StatusFilter {
  return STATUS_FILTERS.some((filter) => filter.value === value) ? (value as StatusFilter) : "";
}

function parseType(value: string | null): number | undefined {
  if (value === null || value === "") return undefined;
  const number = Number(value);
  return Number.isInteger(number) && number in JOB_TYPE_LABELS ? number : undefined;
}

export function RequestsPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const pageValue = Number(searchParams.get("page") ?? "0");
  const page = Number.isFinite(pageValue) && pageValue > 0 ? Math.floor(pageValue) : 0;
  const statusFilter = parseStatusFilter(searchParams.get("status"));
  const type = parseType(searchParams.get("type")) as JobTypeValue | undefined;

  const [mode, setMode] = useState<RequestMode>("url");
  const [value, setValue] = useState("");
  const [full, setFull] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [skipReport, setSkipReport] = useState<{
    dropped: DroppedLink[];
    queued: number;
    jobId: string;
  } | null>(null);

  const sources = useSources();
  const createFetch = useCreateFetchJob();
  const createSearch = useCreateSearchJob();
  const submitting = createFetch.isPending || createSearch.isPending;
  const linkCount = useMemo(() => parseLinks(value).urls.length, [value]);

  const params: JobListParams = {
    status: STATUS_FILTERS.find((filter) => filter.value === statusFilter)?.status,
    type,
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  };
  const jobs = useJobs(params);

  // A shrinking queue must not strand an old deep link on an empty page.
  useEffect(() => {
    if (!jobs.data || page === 0) return;
    if (page * PAGE_SIZE < jobs.data.total) return;
    const next = new URLSearchParams(searchParams);
    next.delete("page");
    setSearchParams(next, { replace: true });
  }, [jobs.data, page, searchParams, setSearchParams]);

  function changePage(next: number) {
    const nextParams = new URLSearchParams(searchParams);
    if (next > 0) nextParams.set("page", String(next));
    else nextParams.delete("page");
    setSearchParams(nextParams);
  }

  function changeType(next: string) {
    const nextParams = new URLSearchParams(searchParams);
    if (next) nextParams.set("type", next);
    else nextParams.delete("type");
    nextParams.delete("page");
    setSearchParams(nextParams);
  }

  function changeStatus(next: StatusFilter) {
    const nextParams = new URLSearchParams(searchParams);
    if (next) nextParams.set("status", next);
    else nextParams.delete("status");
    nextParams.delete("page");
    setSearchParams(nextParams);
  }

  function changeMode(next: RequestMode) {
    setMode(next);
    setValue("");
    setFormError(null);
    setSkipReport(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    const text = value.trim();
    setFormError(null);
    setSkipReport(null);

    if (!text) {
      setFormError(
        mode === "url" ? "Paste one or more novel page URLs." : "Enter a title to search.",
      );
      return;
    }

    try {
      let job: Job;
      let queued = 1;
      let skipped: DroppedLink[] = [];

      if (mode === "url") {
        const { urls, invalid } = parseLinks(text);
        if (urls.length > MAX_URLS) {
          setFormError(`Too many links (${urls.length}). Paste at most ${MAX_URLS} at a time.`);
          return;
        }
        if (urls.length === 0) {
          setSkipReport(
            invalid.length > 0
              ? {
                  dropped: invalid.map((url) => ({ url, reason: "not a page URL" })),
                  queued: 0,
                  jobId: "",
                }
              : null,
          );
          setFormError("Paste at least one novel page URL, starting with http:// or https://.");
          return;
        }

        // Check the paste against the sources this install can actually fetch.
        const registry = sources.data ?? (await sources.refetch()).data ?? null;
        const { ready, dropped } = partitionLinks(urls, invalid, registry);
        skipped = dropped;
        if (ready.length === 0) {
          setSkipReport({ dropped, queued: 0, jobId: "" });
          setFormError("None of those links can be fetched. See the skipped links below.");
          return;
        }

        queued = ready.length;
        job = await createFetch.mutateAsync({ urls: ready, full });
      } else {
        if (text.length < 4) {
          setFormError("Enter at least 4 characters of the title.");
          return;
        }
        job = await createSearch.mutateAsync(text);
      }

      if (!job.id) throw new Error("The server did not return a job id.");

      if (mode === "url" && skipped.length > 0) {
        // Stay on the page so the exact dropped links stay visible.
        setSkipReport({ dropped: skipped, queued, jobId: job.id });
        setValue("");
        toast.success(
          `Queued ${queued} ${queued === 1 ? "request" : "requests"} · skipped ${skipped.length}`,
        );
        return;
      }

      toast.success(
        mode === "url"
          ? queued === 1
            ? "Fetch job queued"
            : `Batch of ${queued} queued`
          : "Search job queued",
      );
      navigate(`/job/${job.id}`);
    } catch (cause) {
      setFormError(
        errorText(cause, mode === "url" ? "Could not submit the request." : "Search failed."),
      );
    }
  }

  const items = jobs.data?.items ?? [];
  const total = jobs.data?.total ?? 0;

  return (
    <div className="mx-auto max-w-5xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-serif text-4xl leading-tight tracking-tight">Requests</h1>
          <p className="mt-3 max-w-xl text-sm leading-relaxed text-ink-soft">
            Paste one link or a whole batch, or search by title. The queue below refreshes while
            jobs run, so progress, failures and cancellations land without a reload.
          </p>
        </div>
      </header>

      <section className="mt-8 rounded-lg border border-line bg-paper-soft/80 p-5 md:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-serif text-xl">Request a novel</h2>
            <p className="mt-1 text-xs text-ink-soft">
              Paste one or many page URLs, or search the sources that support title search.
            </p>
          </div>
          <div
            role="tablist"
            aria-label="Request mode"
            className="flex rounded-md border border-line bg-paper p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === "url"}
              onClick={() => changeMode("url")}
              className={cn(
                "inline-flex h-8 items-center gap-1.5 rounded px-2.5 text-xs font-medium transition-colors",
                mode === "url" ? "bg-ink text-paper-soft" : "text-ink-soft hover:bg-paper-deep",
              )}
            >
              <Link2 className="size-3.5" aria-hidden="true" />
              By URL
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "search"}
              onClick={() => changeMode("search")}
              className={cn(
                "inline-flex h-8 items-center gap-1.5 rounded px-2.5 text-xs font-medium transition-colors",
                mode === "search" ? "bg-ink text-paper-soft" : "text-ink-soft hover:bg-paper-deep",
              )}
            >
              <Search className="size-3.5" aria-hidden="true" />
              By title
            </button>
          </div>
        </div>

        <form className="mt-5" onSubmit={handleSubmit}>
          <div className="flex flex-col gap-3 md:flex-row md:items-end">
            <div className="min-w-0 flex-1">
              {mode === "url" ? (
                <Textarea
                  label="Novel page URLs"
                  name="urls"
                  autoComplete="off"
                  spellCheck={false}
                  rows={5}
                  className="min-h-32"
                  placeholder={
                    "https://source.example/novel/…\nhttps://other.example/novel/…\nOne link per line — spaces or commas work too."
                  }
                  value={value}
                  onChange={(event) => {
                    setValue(event.target.value);
                    setSkipReport(null);
                  }}
                  required
                />
              ) : (
                <Input
                  label="Novel title"
                  type="text"
                  name="query"
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={50}
                  placeholder="At least 4 characters of the title"
                  value={value}
                  onChange={(event) => setValue(event.target.value)}
                  required
                />
              )}
            </div>
            <Button type="submit" className="h-11 shrink-0" disabled={submitting}>
              {submitting ? (
                <Spinner />
              ) : mode === "url" ? (
                <Send className="size-4" />
              ) : (
                <Search className="size-4" />
              )}
              {submitting
                ? "Submitting…"
                : mode === "url"
                  ? linkCount > 1
                    ? `Submit ${linkCount} requests`
                    : "Submit request"
                  : "Search"}
            </Button>
          </div>

          {mode === "url" ? (
            <>
              <p className="mt-2 text-xs text-ink-faint">
                Paste up to {MAX_URLS} links at once — newlines, spaces or commas all separate
                them. Links from sources this app cannot fetch are skipped and listed.
                {linkCount > 0
                  ? ` ${linkCount} ${linkCount === 1 ? "link" : "links"} detected.`
                  : ""}
              </p>
              <label className="mt-3 flex items-start gap-2 text-xs leading-relaxed text-ink-soft">
                <input
                  type="checkbox"
                  checked={full}
                  onChange={(event) => setFull(event.target.checked)}
                  className="mt-0.5 size-4 accent-rust"
                />
                <span>
                  <span className="font-medium text-ink">Download chapters now</span> — turn this
                  off to fetch metadata only and queue chapter downloads later.
                </span>
              </label>
            </>
          ) : (
            <p className="mt-3 text-xs text-ink-faint">
              Only sources with search enabled appear in results. For the best match, submit the
              exact novel URL instead.
            </p>
          )}

          {formError ? (
            <p
              role="alert"
              className="mt-3 rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs text-rust-deep"
            >
              {formError}
            </p>
          ) : null}

          {skipReport && skipReport.dropped.length > 0 ? (
            <div className="mt-3 rounded-md border border-line bg-paper px-3 py-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-medium text-ink">
                  {skipReport.dropped.length === 1
                    ? "1 link was skipped"
                    : `${skipReport.dropped.length} links were skipped`}
                  {skipReport.queued > 0
                    ? ` — ${skipReport.queued} ${skipReport.queued === 1 ? "request was" : "requests were"} queued.`
                    : "."}
                </p>
                {skipReport.jobId ? (
                  <Button
                    variant="quiet"
                    className="h-7 px-2 text-[11px]"
                    onClick={() => navigate(`/job/${skipReport.jobId}`)}
                  >
                    Open batch
                  </Button>
                ) : null}
              </div>
              <ul className="mt-2 max-h-48 space-y-1 overflow-auto pr-1">
                {skipReport.dropped.map((item, index) => (
                  <li
                    key={`${index}-${item.url}`}
                    className="text-[11px] leading-relaxed text-ink-soft"
                  >
                    <span className="break-all font-mono text-ink">{item.url}</span>
                    <span className="text-ink-faint"> — {item.reason}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </form>
      </section>

      <ExportBuilder
        collapsible
        className="mt-8"
        onQueued={(job) => {
          if (job.id) navigate(`/job/${job.id}`);
        }}
      />

      <section className="mt-8">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div
            className="flex flex-wrap items-center gap-2"
            role="group"
            aria-label="Filter requests by status"
          >
            {STATUS_FILTERS.map((filter) => (
              <button
                key={filter.value || "all"}
                type="button"
                aria-pressed={statusFilter === filter.value}
                onClick={() => changeStatus(filter.value)}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs transition-colors",
                  statusFilter === filter.value
                    ? "border-ink bg-ink text-paper-soft"
                    : "border-line bg-paper-soft text-ink-soft hover:border-ink/40 hover:text-ink",
                )}
              >
                {filter.label}
              </button>
            ))}
          </div>
          <div className="flex items-end gap-3">
            <Select
              label="Type"
              value={type ?? ""}
              onChange={(event) => changeType(event.target.value)}
              className="h-8 w-44 text-xs"
            >
              <option value="">All types</option>
              {JOB_TYPE_GROUPS.map((group) => (
                <optgroup key={group.label} label={group.label}>
                  {group.types.map((value) => (
                    <option key={value} value={value}>
                      {JOB_TYPE_LABELS[value]}
                    </option>
                  ))}
                </optgroup>
              ))}
            </Select>
            <Button
              variant="ghost"
              className="h-8 px-2 text-xs"
              onClick={() => jobs.refetch()}
              disabled={jobs.isFetching}
              aria-label="Refresh requests"
            >
              <RefreshCw
                className={cn("size-3.5", jobs.isFetching && "animate-spin")}
                aria-hidden="true"
              />
              Refresh
            </Button>
            <span className="pb-1.5 text-[11px] text-ink-faint">
              {jobs.isFetching && !jobs.isPending ? "updating · " : null}
              {total} {total === 1 ? "request" : "requests"}
            </span>
          </div>
        </div>

        {jobs.isError ? (
          <div className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-5">
            <p className="text-sm text-rust-deep">{errorText(jobs.error, "Could not load jobs.")}</p>
            <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={() => jobs.refetch()}>
              Try again
            </Button>
          </div>
        ) : jobs.isPending ? (
          <div className="flex items-center gap-2 py-10 text-sm text-ink-soft">
            <Spinner className="text-rust" />
            Loading requests…
          </div>
        ) : items.length === 0 ? (
          <div className="mt-5 rounded-lg border border-dashed border-line px-6 py-12 text-center">
            <Inbox className="mx-auto size-7 text-ink-faint" aria-hidden="true" />
            <h2 className="mt-3 font-serif text-xl">No requests yet</h2>
            <p className="mx-auto mt-2 max-w-sm text-sm text-ink-soft">
              {statusFilter
                ? "No requests with this status. Pick another filter to see the rest."
                : "Paste novel URLs above, or search by title to find one."}
            </p>
          </div>
        ) : (
          <div className="mt-4 space-y-3">
            {items.map((job) => (
              <JobCard key={job.id} job={job} />
            ))}
          </div>
        )}

        <Pager
          page={page}
          limit={PAGE_SIZE}
          total={total}
          onPage={changePage}
          className="mt-5"
        />
      </section>
    </div>
  );
}
