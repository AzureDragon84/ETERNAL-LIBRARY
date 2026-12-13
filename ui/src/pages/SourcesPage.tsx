import { ChevronDown, ChevronUp, Compass, ExternalLink, RefreshCw, Search, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import { useSources, useUpdateSources } from "@/api/sources";
import { useAuth } from "@/auth/store";
import { SourceExpansion } from "@/components/sources/SourceExpansion";
import { SourceStatusBadge } from "@/components/sources/SourceStatusBadge";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Select } from "@/components/ui/Select";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";
import { languageLabel } from "@/lib/languages";

type SourceStatus = "active" | "disabled";

// A catalogue of novels in English. It is not a crawl source, so it opens in a new tab.
const NEXUS_URL = "https://wuxia.nexus/";

function parseStatus(value: string | null): SourceStatus | "" {
  return value === "active" || value === "disabled" ? value : "";
}

export function SourcesPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState(searchParams.get("q") ?? "");

  const query = searchParams.get("q") ?? "";
  const status = parseStatus(searchParams.get("status"));
  const language = searchParams.get("language") ?? "";
  const openDomain = searchParams.get("open") ?? "";

  const sources = useSources(true);
  const updateSources = useUpdateSources();

  useEffect(() => {
    setSearch(query);
  }, [query]);

  const all = sources.data ?? [];
  const normalizedQuery = query.trim().toLowerCase();
  const filtered = all
    .filter((source) => {
      if (status === "active" && source.is_disabled) return false;
      if (status === "disabled" && !source.is_disabled) return false;
      if (language && source.language !== language) return false;
      if (!normalizedQuery) return true;
      return [source.domain, source.url]
        .join(" ")
        .toLowerCase()
        .includes(normalizedQuery);
    })
    .sort((left, right) => left.domain.localeCompare(right.domain));

  const languages = [...new Set(all.map((source) => source.language))].sort();
  const activeCount = all.filter((source) => !source.is_disabled).length;
  const disabledCount = all.length - activeCount;
  const inUseCount = all.filter((source) => source.total_novels > 0).length;
  const novelCount = all.reduce((total, source) => total + source.total_novels, 0);
  const hasFilters = Boolean(query) || Boolean(status) || Boolean(language);

  function update(name: string, value: string | null) {
    const next = new URLSearchParams(searchParams);
    if (!value) next.delete(name);
    else next.set(name, value);
    next.delete("page");
    next.delete("open");
    setSearchParams(next);
  }

  function toggleDetails(domain: string) {
    const next = new URLSearchParams(searchParams);
    if (next.get("open") === domain) next.delete("open");
    else next.set("open", domain);
    setSearchParams(next, { replace: true });
  }

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    update("q", search.trim() || null);
  }

  function clearFilters() {
    setSearch("");
    setSearchParams(new URLSearchParams());
  }

  function refreshSources() {
    updateSources.mutate(undefined, {
      onSuccess: (version) => toast.success(`Sources updated to v${formatCount(version)}`),
      onError: (cause) => toast.error(errorText(cause, "Could not update the sources")),
    });
  }

  return (
    <div className="mx-auto max-w-7xl">
      <header className="flex flex-wrap items-end justify-between gap-5">
        <div>
          <h1 className="mt-3 font-serif text-4xl leading-tight tracking-tight">Sources</h1>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-soft">
            The crawlers this server can read. Open a source to see its catalogue,
            request pacing, and crawl health without leaving this page.
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          {isAdmin ? (
            <Button
              variant="quiet"
              className="h-9 text-xs"
              onClick={refreshSources}
              disabled={updateSources.isPending}
            >
              {updateSources.isPending ? (
                <Spinner />
              ) : (
                <RefreshCw className="size-3.5" aria-hidden="true" />
              )}
              Update sources
            </Button>
          ) : null}
          <a
            href={NEXUS_URL}
            target="_blank"
            rel="noreferrer noopener"
            className="inline-flex h-9 items-center gap-1.5 rounded-md border border-line px-3 text-xs text-ink-soft transition-colors hover:bg-paper-deep hover:text-ink"
          >
            <ExternalLink className="size-3.5" aria-hidden="true" />
            Search Nexus
          </a>
        </div>
      </header>

      <div className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border border-line bg-paper-soft/70 p-4">
          <p className="text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
            Active crawlers
          </p>
          <p className="mt-2 font-serif text-3xl">{formatCount(activeCount)}</p>
          <p className="mt-1 text-[11px] text-ink-faint">ready to fetch</p>
        </div>
        <div className="rounded-lg border border-line bg-paper-soft/70 p-4">
          <p className="text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
            Disabled
          </p>
          <p className="mt-2 font-serif text-3xl">{formatCount(disabledCount)}</p>
          <p className="mt-1 text-[11px] text-ink-faint">rejected or turned off</p>
        </div>
        <div className="rounded-lg border border-line bg-paper-soft/70 p-4">
          <p className="text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
            In the catalogue
          </p>
          <p className="mt-2 font-serif text-3xl">{formatCount(inUseCount)}</p>
          <p className="mt-1 text-[11px] text-ink-faint">sources with novels</p>
        </div>
        <div className="rounded-lg border border-line bg-paper-soft/70 p-4">
          <p className="text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
            Novels
          </p>
          <p className="mt-2 font-serif text-3xl">{formatCount(novelCount)}</p>
          <p className="mt-1 text-[11px] text-ink-faint">across every source</p>
        </div>
      </div>

      <section className="mt-4 rounded-lg border border-line bg-paper-soft/80 p-4 md:p-5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
          <form className="min-w-0 flex-1" onSubmit={submitSearch}>
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-3 top-[2.15rem] size-4 text-ink-faint"
                aria-hidden="true"
              />
              <Input
                label="Search sources"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Domain"
                className="pl-9"
                autoComplete="off"
              />
            </div>
          </form>
          <div className="grid gap-3 sm:grid-cols-2 lg:w-[20rem]">
            <Select
              label="Status"
              value={status}
              onChange={(event) => update("status", event.target.value)}
            >
              <option value="">Any status</option>
              <option value="active">Active</option>
              <option value="disabled">Disabled</option>
            </Select>
            <Select
              label="Language"
              value={language}
              onChange={(event) => update("language", event.target.value)}
            >
              <option value="">Any language</option>
              {languages.map((code) => (
                <option key={code} value={code}>
                  {languageLabel(code)}
                </option>
              ))}
            </Select>
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              className="h-10"
              onClick={() => update("q", search.trim() || null)}
            >
              <Search className="size-4" aria-hidden="true" />
              Search
            </Button>
            {hasFilters ? (
              <Button variant="ghost" className="h-10 px-2 text-xs" onClick={clearFilters}>
                <X className="size-3.5" aria-hidden="true" />
                Clear
              </Button>
            ) : null}
          </div>
        </div>
      </section>

      {sources.isError ? (
        <div className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-5">
          <p className="text-sm text-rust-deep">
            {errorText(sources.error, "Could not load the sources.")}
          </p>
          <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={() => sources.refetch()}>
            Try again
          </Button>
        </div>
      ) : sources.isPending ? (
        <div className="flex items-center gap-2 py-10 text-sm text-ink-soft">
          <Spinner className="text-rust" />
          Loading sources…
        </div>
      ) : filtered.length === 0 ? (
        <div className="mt-5 rounded-lg border border-dashed border-line px-6 py-12 text-center">
          <Compass className="mx-auto size-7 text-ink-faint" aria-hidden="true" />
          <h2 className="mt-3 font-serif text-xl">No sources in this view</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-ink-soft">
            {hasFilters
              ? "Nothing matches these filters. Clear them to see every crawler."
              : "No crawlers are installed. An administrator can update sources from the repository."}
          </p>
          {hasFilters ? (
            <Button variant="quiet" className="mt-4 h-8 text-xs" onClick={clearFilters}>
              Clear filters
            </Button>
          ) : null}
        </div>
      ) : (
        <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {filtered.map((source) => {
            const isOpen = openDomain === source.domain;
            const detailsId = `source-details-${source.domain.replace(/[^a-z0-9]+/gi, "-")}`;

            return (
              <article
                key={source.domain}
                className={cn(
                  "group flex min-w-0 flex-col rounded-lg border transition-colors",
                  isOpen
                    ? "border-rust/35 bg-paper-soft sm:col-span-2 xl:col-span-4"
                    : "border-line bg-paper-soft/70 hover:border-rust/40 hover:bg-paper-deep/30",
                )}
              >
                <div className="relative">
                  <button
                    type="button"
                    onClick={() => toggleDetails(source.domain)}
                    aria-expanded={isOpen}
                    aria-controls={detailsId}
                    aria-label={`${isOpen ? "Hide" : "Show"} details for ${source.domain}`}
                    className="absolute inset-0 z-0 cursor-pointer rounded-t-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rust/50"
                  />
                  <div className="pointer-events-none relative z-10 p-4">
                    <div className="flex min-w-0 items-center gap-2">
                      <h2
                        className="min-w-0 flex-1 truncate font-serif text-xl leading-tight tracking-tight"
                        title={source.domain}
                      >
                        {source.domain}
                      </h2>
                      <SourceStatusBadge disabled={source.is_disabled} />
                      <a
                        href={source.url}
                        target="_blank"
                        rel="noreferrer"
                        title={`Open ${source.url} in a new tab`}
                        aria-label={`Visit ${source.domain}`}
                        className="pointer-events-auto relative z-20 inline-flex size-8 shrink-0 items-center justify-center rounded-md text-ink-soft transition-colors hover:bg-paper-deep/60 hover:text-rust-deep"
                      >
                        <ExternalLink className="size-4" aria-hidden="true" />
                      </a>
                    </div>

                    {source.disable_reason ? (
                      <p
                        className="mt-3 line-clamp-2 rounded-md border border-rust/20 bg-rust/5 px-2.5 py-1.5 text-[11px] leading-relaxed text-rust-deep"
                        title={source.disable_reason}
                      >
                        {source.disable_reason}
                      </p>
                    ) : null}

                    <dl className="mt-5 grid grid-cols-3 gap-2 border-t border-line/70 pt-4">
                      <div>
                        <dt className="text-[10px] uppercase tracking-wide text-ink-faint">
                          Novels
                        </dt>
                        <dd className="mt-1 text-sm tabular-nums">
                          {formatCount(source.total_novels)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-[10px] uppercase tracking-wide text-ink-faint">
                          Language
                        </dt>
                        <dd className="mt-1 truncate text-sm">
                          {languageLabel(source.language)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-[10px] uppercase tracking-wide text-ink-faint">
                          Rate
                        </dt>
                        <dd className="mt-1 text-sm tabular-nums">
                          {source.request_rate_limit}/s
                        </dd>
                      </div>
                    </dl>

                    <p className="mt-3 flex items-center gap-1 text-[10px] uppercase tracking-wide text-rust-deep opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
                      {isOpen ? "Click to collapse" : "Click to expand"}
                      {isOpen ? (
                        <ChevronUp className="size-3" aria-hidden="true" />
                      ) : (
                        <ChevronDown className="size-3" aria-hidden="true" />
                      )}
                    </p>
                  </div>
                </div>

                {isOpen ? (
                  <div id={detailsId} className="border-t border-line/70 p-5">
                    <SourceExpansion domain={source.domain} isAdmin={isAdmin} />
                  </div>
                ) : null}
              </article>
            );
          })}
        </div>
      )}

    </div>
  );
}
