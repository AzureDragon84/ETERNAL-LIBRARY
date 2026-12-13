import {
  ArrowLeft,
  BookMarked,
  Globe2,
  LockKeyhole,
  Pencil,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import type { Library } from "@/api/libraries";
import {
  useDeleteLibrary,
  useLibrary,
  useLibraryNovels,
  useRemoveNovelFromLibrary,
} from "@/api/libraries";
import type { Novel } from "@/api/novels";
import { useAuth } from "@/auth/store";
import { LibraryFormDialog } from "@/components/libraries/LibraryFormDialog";
import { NovelPicker } from "@/components/libraries/NovelPicker";
import { NovelCard } from "@/components/novels/NovelCard";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Pager } from "@/components/ui/Pager";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { relativeTime } from "@/lib/format";
import {
  canManageLibrary,
  libraryNovelCountLabel,
  libraryOwner,
} from "@/lib/libraries";
import { novelId } from "@/lib/novels";

const PAGE_SIZE = 24;

function parsePage(value: string | null): number {
  const number = Number(value ?? "0");
  return Number.isFinite(number) && number > 0 ? Math.floor(number) : 0;
}

export function LibraryDetailPage() {
  const { libraryId } = useParams<{ libraryId: string }>();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const page = parsePage(searchParams.get("page"));
  const [editOpen, setEditOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [removingId, setRemovingId] = useState<string | null>(null);

  const library = useLibrary(libraryId);
  const novels = useLibraryNovels(libraryId, {
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  });
  const deleteLibrary = useDeleteLibrary();
  const removeNovel = useRemoveNovelFromLibrary();

  useEffect(() => {
    if (!novels.data || page === 0) return;
    if (page * PAGE_SIZE < novels.data.total) return;
    const next = new URLSearchParams(searchParams);
    next.delete("page");
    setSearchParams(next, { replace: true });
  }, [novels.data, page, searchParams, setSearchParams]);

  function changePage(nextPage: number) {
    const next = new URLSearchParams(searchParams);
    if (nextPage > 0) next.set("page", String(nextPage));
    else next.delete("page");
    setSearchParams(next);
  }

  function confirmDelete() {
    if (!libraryId) return;
    deleteLibrary.mutate(libraryId, {
      onSuccess: () => {
        toast.success("Library deleted");
        navigate("/libraries");
      },
      onError: (cause) => {
        toast.error(errorText(cause, "Could not delete the library"));
        setDeleteOpen(false);
      },
    });
  }

  function remove(libraryData: Library, novel: Novel) {
    const id = novelId(novel);
    const targetLibraryId = libraryData.id;
    if (!id || !targetLibraryId || removingId) return;
    setRemovingId(id);
    removeNovel.mutate(
      { libraryId: targetLibraryId, novelId: id },
      {
        onSuccess: () => toast.success(`Removed ${novel.title}`),
        onError: (cause) => toast.error(errorText(cause, "Could not remove the novel")),
        onSettled: () => setRemovingId(null),
      },
    );
  }

  if (!libraryId) {
    return (
      <div className="mx-auto max-w-3xl rounded-lg border border-dashed border-line px-6 py-12 text-center">
        <p className="font-serif text-xl">Library not found</p>
        <Link to="/libraries" className="mt-3 inline-block text-sm text-rust-deep underline">
          Back to libraries
        </Link>
      </div>
    );
  }

  if (library.isPending) {
    return (
      <div className="mx-auto flex max-w-6xl items-center gap-2 py-12 text-sm text-ink-soft">
        <Spinner className="text-rust" />
        Loading library…
      </div>
    );
  }

  if (library.isError || !library.data) {
    return (
      <div className="mx-auto max-w-3xl">
        <Link
          to="/libraries"
          className="inline-flex items-center gap-1.5 text-xs text-ink-soft hover:text-ink"
        >
          <ArrowLeft className="size-3.5" aria-hidden="true" />
          All libraries
        </Link>
        <div className="mt-6 rounded-lg border border-rust/30 bg-rust/5 p-6">
          <h1 className="font-serif text-xl">This library is not available</h1>
          <p className="mt-2 text-sm leading-relaxed text-rust-deep">
            {errorText(library.error, "It may be private, deleted, or the link may be wrong.")}
          </p>
          <Button variant="quiet" className="mt-4 h-9 text-xs" onClick={() => library.refetch()}>
            Try again
          </Button>
        </div>
      </div>
    );
  }

  const data = library.data;
  const canManage = canManageLibrary(data, user);
  const owner = libraryOwner(data);
  const items = novels.data?.items ?? [];
  const total = novels.data?.total ?? 0;

  return (
    <div className="mx-auto max-w-6xl">
      <Link
        to="/libraries"
        className="inline-flex items-center gap-1.5 text-xs text-ink-soft hover:text-ink"
      >
        <ArrowLeft className="size-3.5" aria-hidden="true" />
        All libraries
      </Link>

      <header className="mt-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 rounded-full border border-line bg-paper-soft px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide text-ink-soft">
              {data.is_public ? (
                <Globe2 className="size-3" aria-hidden="true" />
              ) : (
                <LockKeyhole className="size-3" aria-hidden="true" />
              )}
              {data.is_public ? "Public" : "Private"}
            </span>
            <span className="text-[11px] text-ink-faint">
              {owner ? `by ${owner}` : "your collection"}
            </span>
          </div>

          <h1 className="mt-3 font-serif text-4xl leading-tight tracking-tight">{data.name}</h1>
          <p className="mt-3 max-w-2xl whitespace-pre-line text-sm leading-relaxed text-ink-soft">
            {data.description?.trim() || "No description yet."}
          </p>

          <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-ink-faint">
            <span>{libraryNovelCountLabel(data)}</span>
            {data.updated_at ? <span>updated {relativeTime(data.updated_at)}</span> : null}
          </div>

          {canManage ? (
            <div className="mt-5 flex flex-wrap gap-2">
              <Button variant="quiet" className="h-9 text-xs" onClick={() => setEditOpen(true)}>
                <Pencil className="size-3.5" aria-hidden="true" />
                Edit library
              </Button>
              <Button
                variant="ghost"
                className="h-9 px-2.5 text-xs text-rust-deep hover:bg-rust/10"
                onClick={() => setDeleteOpen(true)}
              >
                <Trash2 className="size-3.5" aria-hidden="true" />
                Delete
              </Button>
            </div>
          ) : null}
        </div>
      </header>

      {canManage ? (
        <div className="mt-8">
          <NovelPicker libraryId={libraryId} />
        </div>
      ) : null}

      <section className="mt-8">
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-3">
          <div className="flex items-center gap-2">
            <BookMarked className="size-4 text-rust" aria-hidden="true" />
            <h2 className="font-serif text-2xl">Novels</h2>
          </div>
          <span className="pb-1 text-[11px] text-ink-faint">
            {novels.isFetching && !novels.isPending ? "updating · " : null}
            {total} {total === 1 ? "novel" : "novels"}
          </span>
        </div>

        {novels.isError ? (
          <div className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-5">
            <p className="text-sm text-rust-deep">
              {errorText(novels.error, "Could not load this library's novels.")}
            </p>
            <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={() => novels.refetch()}>
              Try again
            </Button>
          </div>
        ) : novels.isPending ? (
          <div className="flex items-center gap-2 py-8 text-sm text-ink-soft">
            <Spinner className="text-rust" />
            Loading novels…
          </div>
        ) : items.length === 0 ? (
          <div className="mt-5 rounded-lg border border-dashed border-line px-6 py-10 text-center">
            <BookMarked className="mx-auto size-7 text-ink-faint" aria-hidden="true" />
            <p className="mt-3 font-serif text-xl">This library is empty</p>
            <p className="mx-auto mt-2 max-w-md text-sm text-ink-soft">
              {canManage
                ? "Search the catalogue above and add the first novel."
                : "The owner has not added any novels yet."}
            </p>
          </div>
        ) : (
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {items.map((novel) => (
              <NovelCard
                key={novel.id}
                novel={novel}
                action={
                  canManage ? (
                    <button
                      type="button"
                      onClick={() => remove(data, novel)}
                      disabled={removingId !== null}
                      className="inline-flex h-7 items-center gap-1 rounded-md border border-line bg-paper-soft/90 px-2 text-[10px] text-ink-soft backdrop-blur-sm transition-colors hover:border-rust/30 hover:text-rust-deep disabled:opacity-50"
                      aria-label={`Remove ${novel.title} from this library`}
                      title="Remove from library"
                    >
                      {removingId === novelId(novel) ? (
                        <Spinner className="size-3" />
                      ) : (
                        <X className="size-3" aria-hidden="true" />
                      )}
                      Remove
                    </button>
                  ) : null
                }
              />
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

      <LibraryFormDialog
        open={editOpen}
        library={data}
        onClose={() => setEditOpen(false)}
      />

      <ConfirmDialog
        open={deleteOpen}
        title="Delete library?"
        message={`“${data.name}” and its reading list will be removed. The novels themselves stay in the catalogue.`}
        pending={deleteLibrary.isPending}
        onConfirm={confirmDelete}
        onClose={() => setDeleteOpen(false)}
      />
    </div>
  );
}
