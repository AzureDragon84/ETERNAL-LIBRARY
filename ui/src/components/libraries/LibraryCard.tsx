import { Globe2, LockKeyhole, Pencil, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";

import type { Library } from "@/api/libraries";
import { useAuth } from "@/auth/store";
import {
  canManageLibrary,
  libraryId,
  libraryNovelCountLabel,
  libraryOwner,
} from "@/lib/libraries";

type LibraryCardProps = {
  library: Library;
  onEdit: (library: Library) => void;
  onDelete: (library: Library) => void;
};

export function LibraryCard({ library, onEdit, onDelete }: LibraryCardProps) {
  const { user } = useAuth();
  const id = libraryId(library);
  const owner = libraryOwner(library);
  const canManage = canManageLibrary(library, user);

  return (
    <article className="group flex min-w-0 flex-col overflow-hidden rounded-lg border border-line bg-paper-soft/75">
      <div className="flex items-center p-4 pb-0">
        <span className="inline-flex items-center gap-1 rounded-full bg-ink/75 px-2 py-1 text-[9px] font-medium uppercase tracking-wide text-paper-soft">
          {library.is_public ? (
            <Globe2 className="size-3" aria-hidden="true" />
          ) : (
            <LockKeyhole className="size-3" aria-hidden="true" />
          )}
          {library.is_public ? "Public" : "Private"}
        </span>
      </div>

      <div className="flex flex-1 flex-col p-4 pt-2">
        <Link
          to={`/library/${id}`}
          className="font-serif text-xl leading-tight tracking-tight hover:text-rust-deep"
        >
          {library.name}
        </Link>
        <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-ink-soft">
          {library.description?.trim() || "No description yet."}
        </p>

        <div className="mt-auto flex items-end justify-between gap-3 pt-4">
          <div className="text-[11px] text-ink-faint">
            <p>{libraryNovelCountLabel(library)}</p>
            {owner ? <p className="mt-0.5 truncate">by {owner}</p> : null}
          </div>
          {canManage ? (
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => onEdit(library)}
                className="rounded-md p-1.5 text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
                aria-label={`Edit ${library.name}`}
                title="Edit library"
              >
                <Pencil className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={() => onDelete(library)}
                className="rounded-md p-1.5 text-ink-faint transition-colors hover:bg-rust/10 hover:text-rust-deep"
                aria-label={`Delete ${library.name}`}
                title="Delete library"
              >
                <Trash2 className="size-3.5" />
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </article>
  );
}
