import { LibraryBig, Plus, Search, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import type { Library, LibraryScope } from "@/api/libraries";
import { useDeleteLibrary, useLibraries } from "@/api/libraries";
import { useAuth } from "@/auth/store";
import { LibraryCard } from "@/components/libraries/LibraryCard";
import { LibraryFormDialog } from "@/components/libraries/LibraryFormDialog";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import { Pager } from "@/components/ui/Pager";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { libraryId } from "@/lib/libraries";

const PAGE_SIZE = 20;

function parsePage(value: string | null): number {
  const number = Number(value ?? "0");
  return Number.isFinite(number) && number > 0 ? Math.floor(number) : 0;
}

export function LibrariesPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState(searchParams.get("q") ?? "");
  const [formOpen, setFormOpen] = useState(false);
  const [formLibrary, setFormLibrary] = useState<Library | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Library | null>(null);

  const requestedScope = searchParams.get("scope");
  const scope: LibraryScope =
    requestedScope === "public" || (isAdmin && requestedScope === "all")
      ? requestedScope
      : "mine";
  const queryText = searchParams.get("q") ?? "";
  const page = parsePage(searchParams.get("page"));

  const libraries = useLibraries(scope, {
    query: queryText,
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  });
  const deleteLibrary = useDeleteLibrary();

  useEffect(() => {
    setSearch(queryText);
  }, [queryText]);

  useEffect(() => {
    if (searchParams.get("new") !== "1") return;
    setFormLibrary(null);
    setFormOpen(true);
    const next = new URLSearchParams(searchParams);
    next.delete("new");
    setSearchParams(next, { replace: true });
  }, [searchParams, setSearchParams]);

  // A shrinking list must not strand the URL on an empty page.
  useEffect(() => {
    if (!libraries.data || page === 0) return;
    if (page * PAGE_SIZE < libraries.data.total) return;
    const next = new URLSearchParams(searchParams);
    next.delete("page");
    setSearchParams(next, { replace: true });
  }, [libraries.data, page, searchParams, setSearchParams]);

  function update(name: string, value: string | null) {
    const next = new URLSearchParams(searchParams);
    if (!value) next.delete(name);
    else next.set(name, value);
    if (name !== "page") next.delete("page");
    setSearchParams(next);
  }

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    update("q", search.trim() || null);
  }

  function changeScope(nextScope: LibraryScope) {
    const next = new URLSearchParams(searchParams);
    if (nextScope === "mine") next.delete("scope");
    else next.set("scope", nextScope);
    next.delete("page");
    setSearchParams(next);
  }

  function openCreate() {
    setFormLibrary(null);
    setFormOpen(true);
  }

  function openEdit(library: Library) {
    setFormLibrary(library);
    setFormOpen(true);
  }

  function confirmDelete() {
    if (!deleteTarget) return;
    const target = deleteTarget;
    deleteLibrary.mutate(libraryId(target), {
      onSuccess: () => {
        toast.success("Library deleted");
        setDeleteTarget(null);
      },
      onError: (cause) => {
        toast.error(errorText(cause, "Could not delete the library"));
        setDeleteTarget(null);
      },
    });
  }

  const items = libraries.data?.items ?? [];
  const total = libraries.data?.total ?? 0;
  const hasQuery = Boolean(queryText);

  return (
    <div className="mx-auto max-w-6xl">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="mt-3 font-serif text-4xl leading-tight tracking-tight">Libraries</h1>
          <p className="mt-3 max-w-xl text-sm leading-relaxed text-ink-soft">
            Keep private shelves or publish a reading list. Libraries point at catalogue
            novels, so the same novel can live in as many collections as you like.
          </p>
        </div>
        <Button onClick={openCreate}>
          <Plus className="size-4" aria-hidden="true" />
          New library
        </Button>
      </header>

      <section className="mt-8">
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-3">
          <div role="tablist" aria-label="Library scope" className="flex items-center gap-5">
            <button
              type="button"
              role="tab"
              aria-selected={scope === "mine"}
              onClick={() => changeScope("mine")}
              className={cn(
                "relative pb-2 font-serif text-xl transition-colors",
                scope === "mine" ? "text-ink" : "text-ink-faint hover:text-ink-soft",
              )}
            >
              My libraries
              {scope === "mine" ? (
                <span className="absolute inset-x-0 bottom-0 h-0.5 rounded bg-rust" />
              ) : null}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={scope === "public"}
              onClick={() => changeScope("public")}
              className={cn(
                "relative pb-2 font-serif text-xl transition-colors",
                scope === "public" ? "text-ink" : "text-ink-faint hover:text-ink-soft",
              )}
            >
              Public
              {scope === "public" ? (
                <span className="absolute inset-x-0 bottom-0 h-0.5 rounded bg-rust" />
              ) : null}
            </button>
            {isAdmin ? (
              <button
                type="button"
                role="tab"
                aria-selected={scope === "all"}
                onClick={() => changeScope("all")}
                className={cn(
                  "relative pb-2 font-serif text-xl transition-colors",
                  scope === "all" ? "text-ink" : "text-ink-faint hover:text-ink-soft",
                )}
              >
                All
                {scope === "all" ? (
                  <span className="absolute inset-x-0 bottom-0 h-0.5 rounded bg-rust" />
                ) : null}
              </button>
            ) : null}
          </div>
          <span className="pb-2 text-[11px] text-ink-faint">
            {libraries.isFetching && !libraries.isPending ? "updating · " : null}
            {total} {total === 1 ? "library" : "libraries"}
          </span>
        </div>

        <form className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-end" onSubmit={submitSearch}>
          <div className="relative min-w-0 flex-1">
            <Search
              className="pointer-events-none absolute left-3 top-[2.15rem] size-4 text-ink-faint"
              aria-hidden="true"
            />
            <Input
              label="Search libraries"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Library name"
              className="pl-9"
              autoComplete="off"
            />
          </div>
          <Button type="submit" className="h-11 shrink-0">
            <Search className="size-4" aria-hidden="true" />
            Search
          </Button>
          {hasQuery ? (
            <Button
              variant="ghost"
              className="h-11 shrink-0 px-2 text-xs"
              onClick={() => update("q", null)}
            >
              <X className="size-3.5" aria-hidden="true" />
              Clear
            </Button>
          ) : null}
        </form>

        {libraries.isError ? (
          <div className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-5">
            <p className="text-sm text-rust-deep">
              {errorText(libraries.error, "Could not load libraries.")}
            </p>
            <Button
              variant="quiet"
              className="mt-3 h-8 text-xs"
              onClick={() => libraries.refetch()}
            >
              Try again
            </Button>
          </div>
        ) : libraries.isPending ? (
          <div className="flex items-center gap-2 py-10 text-sm text-ink-soft">
            <Spinner className="text-rust" />
            Loading libraries…
          </div>
        ) : items.length === 0 ? (
          <div className="mt-5 rounded-lg border border-dashed border-line px-6 py-12 text-center">
            <LibraryBig className="mx-auto size-7 text-ink-faint" aria-hidden="true" />
            <h2 className="mt-3 font-serif text-xl">
              {scope === "mine"
                ? "No libraries yet"
                : scope === "public"
                  ? "No public libraries yet"
                  : "No libraries yet"}
            </h2>
            <p className="mx-auto mt-2 max-w-md text-sm text-ink-soft">
              {scope === "mine"
                ? hasQuery
                  ? "No collection matches that search."
                  : "Create a collection, then add novels from the catalogue or a library page."
                : scope === "public"
                  ? hasQuery
                    ? "No public collection matches that search."
                    : "Nobody has published a collection yet. Yours can be the first."
                  : "No library has been created in this workspace."}
            </p>
            {scope === "mine" && !hasQuery ? (
              <Button className="mt-4" onClick={openCreate}>
                <Plus className="size-4" aria-hidden="true" />
                New library
              </Button>
            ) : hasQuery ? (
              <Button variant="quiet" className="mt-4 h-8 text-xs" onClick={() => update("q", null)}>
                Clear search
              </Button>
            ) : null}
          </div>
        ) : (
          <div className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {items.map((library) => (
              <LibraryCard
                key={library.id}
                library={library}
                onEdit={openEdit}
                onDelete={setDeleteTarget}
              />
            ))}
          </div>
        )}

        <Pager
          page={page}
          limit={PAGE_SIZE}
          total={total}
          onPage={(next) => update("page", next === 0 ? null : String(next))}
          className="mt-5"
        />
      </section>

      <LibraryFormDialog
        open={formOpen}
        library={formLibrary}
        onClose={() => {
          setFormOpen(false);
          setFormLibrary(null);
        }}
      />

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete library?"
        message={
          deleteTarget
            ? `“${deleteTarget.name}” will be removed. The novels themselves stay in the catalogue.`
            : ""
        }
        pending={deleteLibrary.isPending}
        onConfirm={confirmDelete}
        onClose={() => setDeleteTarget(null)}
      />
    </div>
  );
}
