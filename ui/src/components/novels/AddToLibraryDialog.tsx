import { Library as LibraryIcon, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";

import type { Library } from "@/api/libraries";
import {
  useAddNovelToLibrary,
  useMyLibraries,
} from "@/api/libraries";
import type { Novel } from "@/api/novels";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { libraryId, libraryNovelCountLabel } from "@/lib/libraries";
import { novelId } from "@/lib/novels";

type AddToLibraryDialogProps = {
  novel: Novel | null;
  open: boolean;
  onClose: () => void;
};

export function AddToLibraryDialog({ novel, open, onClose }: AddToLibraryDialogProps) {
  const libraries = useMyLibraries(open);
  const addNovel = useAddNovelToLibrary();
  const [pendingId, setPendingId] = useState<string | null>(null);

  useEffect(() => {
    if (open) setPendingId(null);
  }, [open, novel?.id]);

  function addTo(library: Library) {
    if (!novel) return;
    const id = libraryId(library);
    setPendingId(id);
    addNovel.mutate(
      { libraryId: id, novelId: novelId(novel) },
      {
        onSuccess: () => {
          toast.success(`Added to ${library.name}`);
          onClose();
        },
        onError: (cause) => toast.error(errorText(cause, "Could not add the novel")),
        onSettled: () => setPendingId(null),
      },
    );
  }

  const items = libraries.data ?? [];

  return (
    <Dialog
      open={open}
      title="Add to a library"
      description={novel ? novel.title : undefined}
      onClose={onClose}
      footer={
        <Button variant="quiet" onClick={onClose}>
          Close
        </Button>
      }
    >
      {libraries.isPending ? (
        <div className="flex items-center gap-2 py-8 text-sm text-ink-soft">
          <Spinner className="text-rust" />
          Loading libraries…
        </div>
      ) : libraries.isError ? (
        <div className="rounded-md border border-rust/30 bg-rust/5 p-4">
          <p className="text-sm text-rust-deep">
            {errorText(libraries.error, "Could not load your libraries.")}
          </p>
          <Button
            variant="quiet"
            className="mt-3 h-8 text-xs"
            onClick={() => libraries.refetch()}
          >
            Try again
          </Button>
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-md border border-dashed border-line px-5 py-8 text-center">
          <LibraryIcon className="mx-auto size-6 text-ink-faint" aria-hidden="true" />
          <p className="mt-2 font-serif text-lg">No libraries yet</p>
          <p className="mt-1 text-xs text-ink-soft">
            Create a collection here, then add this novel to it.
          </p>
          <Link
            to="/libraries?new=1"
            onClick={onClose}
            className="mt-4 inline-flex h-9 items-center gap-1.5 rounded-md bg-ink px-3 text-xs font-medium text-paper-soft hover:bg-rust-deep"
          >
            <Plus className="size-3.5" aria-hidden="true" />
            Create a library
          </Link>
        </div>
      ) : (
        <ul className="space-y-2">
          {items.map((library) => {
            const id = libraryId(library);
            const pending = pendingId === id;
            return (
              <li key={id}>
                <button
                  type="button"
                  onClick={() => addTo(library)}
                  disabled={pendingId !== null}
                  className="flex w-full items-center gap-3 rounded-md border border-line bg-paper px-3 py-3 text-left transition-colors hover:border-rust/35 hover:bg-paper-deep disabled:opacity-60"
                >
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-paper-deep text-ink-soft">
                    {pending ? (
                      <Spinner className="size-4 text-rust" />
                    ) : (
                      <LibraryIcon className="size-4" aria-hidden="true" />
                    )}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{library.name}</span>
                    <span className="mt-0.5 block text-[11px] text-ink-faint">
                      {libraryNovelCountLabel(library)}
                      {library.is_public ? " · public" : ""}
                    </span>
                  </span>
                  <Plus className="size-4 shrink-0 text-ink-faint" aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Dialog>
  );
}
