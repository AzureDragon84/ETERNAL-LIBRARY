import { BookOpen, LayoutGrid, List, Search, X } from "lucide-react";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import type { Novel, NovelListParams, NovelSort } from "@/api/novels";
import { useNovelDomains, useNovelTags, useNovels } from "@/api/novels";
import { AddToLibraryDialog } from "@/components/novels/AddToLibraryDialog";
import { ContinueReading } from "@/components/novels/ContinueReading";
import { NovelCard } from "@/components/novels/NovelCard";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Pager } from "@/components/ui/Pager";
import { Select } from "@/components/ui/Select";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { LANGUAGES } from "@/lib/languages";
import { loadMetadataLanguage, saveMetadataLanguage } from "@/lib/metadataLanguage";
import {
  isNovelSort,
  NOVEL_MIN_CHAPTERS,
  NOVEL_PAGE_SIZE,
  NOVEL_SORTS,
} from "@/lib/novels";

type NovelView = "grid" | "list";

const TAG_PREVIEW_LIMIT = 16;
const CATALOGUE_LANGUAGES = LANGUAGES.filter((option) =>
  ["en", "zh", "zh-cn", "zh-tw"].includes(option.code),
);

function parsePage(value: string | null): number {
  const number = Number(value ?? "0");
  return Number.isFinite(number) && number > 0 ? Math.floor(number) : 0;
}

function parseMinChapters(value: string | null): number {
  const number = Number(value ?? "0");
  return NOVEL_MIN_CHAPTERS.some((option) => option.value === number) ? number : 0;
}

function FilterChip({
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
      aria-pressed={active}
      className={cn(
        "inline-flex h-7 items-center rounded-full border px-2.5 text-[11px] transition-colors",
        active
          ? "border-ink bg-ink text-paper-soft"
          : "border-line bg-paper text-ink-soft hover:border-ink/30 hover:text-ink",
      )}
    >
      {children}
    </button>
  );
}

export function NovelsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState(searchParams.get("q") ?? "");
  const [selectedNovel, setSelectedNovel] = useState<Novel | null>(null);
  const [showAllTags, setShowAllTags] = useState(false);
  const [titlesPreference, setTitlesPreference] = useState(loadMetadataLanguage);

  const urlSearch = searchParams.get("q") ?? "";
  const domain = searchParams.get("domain") ?? "";
  const language = searchParams.get("language") ?? "";
  const titlesParam = searchParams.get("titles");
  const translatedTitles = titlesParam
    ? titlesParam !== "original"
    : titlesPreference === "en";
  const selectedTags = searchParams.getAll("tag");
  const manga = searchParams.get("manga") === "1";
  const mtl = searchParams.get("mtl") === "1";
  const minChapters = parseMinChapters(searchParams.get("min"));
  const sortValue = searchParams.get("sort");
  const sort: NovelSort = isNovelSort(sortValue) ? sortValue : "updated";
  const view: NovelView = searchParams.get("view") === "list" ? "list" : "grid";
  const page = parsePage(searchParams.get("page"));

  const params: NovelListParams = {
    search: urlSearch,
    domain: domain || undefined,
    language: language || undefined,
    displayLanguage: translatedTitles ? "en" : undefined,
    tags: selectedTags,
    manga,
    mtl,
    minChapters,
    sort,
    limit: NOVEL_PAGE_SIZE,
    offset: page * NOVEL_PAGE_SIZE,
  };

  const novels = useNovels(params);
  const domains = useNovelDomains();
  const tags = useNovelTags();

  useEffect(() => {
    setSearch(urlSearch);
  }, [urlSearch]);

  // A shrinking catalogue must not strand the URL on an empty page.
  useEffect(() => {
    if (!novels.data || page === 0) return;
    if (page * NOVEL_PAGE_SIZE < novels.data.total) return;
    const next = new URLSearchParams(searchParams);
    next.delete("page");
    setSearchParams(next, { replace: true });
  }, [novels.data, page, searchParams, setSearchParams]);

  const domainEntries = Object.entries(domains.data ?? {}).sort((a, b) => b[1] - a[1]);
  const tagEntries = Object.entries(tags.data ?? {}).sort((a, b) => b[1] - a[1]);
  const visibleTags = showAllTags ? tagEntries : tagEntries.slice(0, TAG_PREVIEW_LIMIT);
  const extraSelectedTags: Array<[string, number]> = selectedTags
    .filter((tag) => !visibleTags.some(([name]) => name === tag))
    .map((tag) => [tag, tags.data?.[tag] ?? 0]);
  const tagChoices = [...visibleTags, ...extraSelectedTags];
  const hasFilters =
    Boolean(urlSearch) ||
    Boolean(domain) ||
    Boolean(language) ||
    !translatedTitles ||
    selectedTags.length > 0 ||
    manga ||
    mtl ||
    minChapters > 0 ||
    sort !== "updated";

  function update(name: string, value: string | null, resetPage = true) {
    const next = new URLSearchParams(searchParams);
    if (!value) next.delete(name);
    else next.set(name, value);
    if (resetPage) next.delete("page");
    setSearchParams(next);
  }

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    update("q", search.trim() || null);
  }

  function toggleTag(tag: string) {
    const next = new URLSearchParams(searchParams);
    const nextTags = selectedTags.includes(tag)
      ? selectedTags.filter((current) => current !== tag)
      : [...selectedTags, tag];
    next.delete("tag");
    for (const value of nextTags) next.append("tag", value);
    next.delete("page");
    setSearchParams(next);
  }

  function toggleTranslatedTitles() {
    const next = !translatedTitles;
    saveMetadataLanguage(next ? "en" : "original");
    setTitlesPreference(next ? "en" : "original");
    update("titles", next ? null : "original");
  }

  function clearFilters() {
    const next = new URLSearchParams();
    if (view === "list") next.set("view", "list");
    setSearchParams(next);
    setSearch("");
  }

  function changeView(nextView: NovelView) {
    const next = new URLSearchParams(searchParams);
    if (nextView === "list") next.set("view", "list");
    else next.delete("view");
    setSearchParams(next);
  }

  const items = novels.data?.items ?? [];
  const total = novels.data?.total ?? 0;

  return (
    <div className="mx-auto max-w-7xl">
      <header className="flex flex-wrap items-end justify-between gap-5">
        <div>
          <h1 className="mt-3 font-serif text-4xl leading-tight tracking-tight">Novels</h1>
          <p className="mt-3 max-w-xl text-sm leading-relaxed text-ink-soft">
            Browse what the crawler has collected. Narrow by source, language, tags and
            length, then keep the novels you want in a library.
          </p>
        </div>
        <div className="text-right text-[11px] text-ink-faint">
          <p>
            {novels.isFetching && !novels.isPending ? "updating · " : null}
            {total} {total === 1 ? "novel" : "novels"}
          </p>
          <p className="mt-1">{hasFilters ? "filtered" : "whole catalogue"}</p>
        </div>
      </header>

      <ContinueReading />

      <section className="mt-7 rounded-lg border border-line bg-paper-soft/80 p-4 md:p-5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
          <form className="min-w-0 flex-1" onSubmit={submitSearch}>
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-3 top-[2.15rem] size-4 text-ink-faint"
                aria-hidden="true"
              />
              <Input
                label="Search the catalogue"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Title, author or synopsis"
                className="pl-9"
                autoComplete="off"
              />
            </div>
          </form>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              onClick={() => update("q", search.trim() || null)}
              className="h-11"
            >
              <Search className="size-4" aria-hidden="true" />
              Search
            </Button>
            {hasFilters ? (
              <Button variant="ghost" className="h-11 px-2 text-xs" onClick={clearFilters}>
                <X className="size-3.5" aria-hidden="true" />
                Clear
              </Button>
            ) : null}
          </div>
          <div
            role="group"
            aria-label="Result layout"
            className="flex shrink-0 rounded-md border border-line bg-paper p-1"
          >
            <button
              type="button"
              onClick={() => changeView("grid")}
              aria-pressed={view === "grid"}
              className={cn(
                "inline-flex size-8 items-center justify-center rounded transition-colors",
                view === "grid" ? "bg-ink text-paper-soft" : "text-ink-soft hover:bg-paper-deep",
              )}
              title="Grid view"
              aria-label="Grid view"
            >
              <LayoutGrid className="size-4" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={() => changeView("list")}
              aria-pressed={view === "list"}
              className={cn(
                "inline-flex size-8 items-center justify-center rounded transition-colors",
                view === "list" ? "bg-ink text-paper-soft" : "text-ink-soft hover:bg-paper-deep",
              )}
              title="List view"
              aria-label="List view"
            >
              <List className="size-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Select
            label="Source"
            value={domain}
            onChange={(event) => update("domain", event.target.value)}
          >
            <option value="">All sources</option>
            {domainEntries.map(([name, count]) => (
              <option key={name} value={name}>
                {name} ({count})
              </option>
            ))}
          </Select>
          <Select
            label="Language"
            value={language}
            onChange={(event) => update("language", event.target.value)}
          >
            <option value="">All languages</option>
            {CATALOGUE_LANGUAGES.map((option) => (
              <option key={option.code} value={option.code}>
                {option.label}
              </option>
            ))}
          </Select>
          <Select
            label="Length"
            value={String(minChapters)}
            onChange={(event) => update("min", event.target.value === "0" ? null : event.target.value)}
          >
            {NOVEL_MIN_CHAPTERS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
          <Select
            label="Sort"
            value={sort}
            onChange={(event) => update("sort", event.target.value === "updated" ? null : event.target.value)}
          >
            {NOVEL_SORTS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="mr-1 text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
            Titles
          </span>
          <FilterChip active={translatedTitles} onClick={toggleTranslatedTitles}>
            English first
          </FilterChip>
          <span className="ml-3 mr-1 text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
            Format
          </span>
          <FilterChip active={manga} onClick={() => update("manga", manga ? null : "1")}>
            Manga only
          </FilterChip>
          <FilterChip active={mtl} onClick={() => update("mtl", mtl ? null : "1")}>
            Machine translated
          </FilterChip>
          {sort !== "updated" ? (
            <span className="ml-auto text-[11px] text-ink-faint">
              Sorted by {NOVEL_SORTS.find((option) => option.value === sort)?.label.toLowerCase()}
            </span>
          ) : null}
        </div>

        {tags.isPending ? (
          <p className="mt-4 text-[11px] text-ink-faint">Loading tags…</p>
        ) : tagChoices.length > 0 ? (
          <div className="mt-4 border-t border-line/70 pt-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-[10px] font-medium uppercase tracking-[0.16em] text-ink-faint">
                Tags
              </span>
              {tagChoices.map(([tag, count]) => (
                <FilterChip key={tag} active={selectedTags.includes(tag)} onClick={() => toggleTag(tag)}>
                  {tag}
                  {count > 0 ? <span className="ml-1 opacity-60">{count}</span> : null}
                </FilterChip>
              ))}
              {tagEntries.length > TAG_PREVIEW_LIMIT ? (
                <button
                  type="button"
                  onClick={() => setShowAllTags((current) => !current)}
                  aria-expanded={showAllTags}
                  className="inline-flex h-7 items-center rounded-full border border-dashed border-line px-2.5 text-[11px] text-ink-soft transition-colors hover:border-ink/30 hover:text-ink"
                >
                  {showAllTags ? "Show fewer tags" : `Show all ${tagEntries.length} tags`}
                </button>
              ) : null}
            </div>
          </div>
        ) : null}
      </section>

      {novels.isError ? (
        <div className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-5">
          <p className="text-sm text-rust-deep">
            {errorText(novels.error, "Could not load the catalogue.")}
          </p>
          <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={() => novels.refetch()}>
            Try again
          </Button>
        </div>
      ) : novels.isPending ? (
        <div className="flex items-center gap-2 py-10 text-sm text-ink-soft">
          <Spinner className="text-rust" />
          Loading the catalogue…
        </div>
      ) : items.length === 0 ? (
        <div className="mt-5 rounded-lg border border-dashed border-line px-6 py-12 text-center">
          <BookOpen className="mx-auto size-7 text-ink-faint" aria-hidden="true" />
          <h2 className="mt-3 font-serif text-xl">No novels in this view</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-ink-soft">
            {hasFilters
              ? "Nothing matches these filters. Clear them to see the rest of the catalogue."
              : "The catalogue is empty. Fetch a novel from Requests and it will appear here."}
          </p>
          {hasFilters ? (
            <Button variant="quiet" className="mt-4 h-8 text-xs" onClick={clearFilters}>
              Clear filters
            </Button>
          ) : null}
        </div>
      ) : view === "list" ? (
        <div className="mt-4 space-y-2">
          {items.map((novel) => (
            <NovelCard
              key={novel.id}
              novel={novel}
              layout="list"
              onAdd={setSelectedNovel}
            />
          ))}
        </div>
      ) : (
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {items.map((novel) => (
            <NovelCard key={novel.id} novel={novel} onAdd={setSelectedNovel} />
          ))}
        </div>
      )}

      <Pager
        page={page}
        limit={NOVEL_PAGE_SIZE}
        total={total}
        onPage={(next) => update("page", next === 0 ? null : String(next), false)}
        className="mt-6"
      />

      <AddToLibraryDialog
        novel={selectedNovel}
        open={selectedNovel !== null}
        onClose={() => setSelectedNovel(null)}
      />
    </div>
  );
}
