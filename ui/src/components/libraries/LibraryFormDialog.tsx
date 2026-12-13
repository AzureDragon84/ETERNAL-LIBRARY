import { useEffect, useId, useState, type FormEvent } from "react";
import { toast } from "sonner";

import type { Library } from "@/api/libraries";
import { useCreateLibrary, useUpdateLibrary } from "@/api/libraries";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Input } from "@/components/ui/Input";
import { Spinner } from "@/components/ui/Spinner";
import { Textarea } from "@/components/ui/Textarea";
import { errorText } from "@/lib/errors";
import { libraryId } from "@/lib/libraries";

type LibraryFormDialogProps = {
  open: boolean;
  library: Library | null;
  onClose: () => void;
  onSaved?: (library: Library) => void;
};

export function LibraryFormDialog({ open, library, onClose, onSaved }: LibraryFormDialogProps) {
  const formId = useId();
  const createLibrary = useCreateLibrary();
  const updateLibrary = useUpdateLibrary();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [isPublic, setIsPublic] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saving = createLibrary.isPending || updateLibrary.isPending;
  const editing = Boolean(library);
  // Refetches replace the library object; reset the fields only when the
  // dialog opens or targets a different library, never mid-edit.
  const editingId = library ? libraryId(library) : null;

  useEffect(() => {
    if (!open) return;
    setName(library?.name ?? "");
    setDescription(library?.description ?? "");
    setIsPublic(library?.is_public ?? false);
    setError(null);
  }, [open, editingId]);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("Give the library a name.");
      return;
    }
    setError(null);

    const vars = {
      name: trimmed,
      description: description.trim() || null,
      is_public: isPublic,
    };

    if (library) {
      updateLibrary.mutate(
        { ...vars, libraryId: libraryId(library) },
        {
          onSuccess: (saved) => {
            toast.success("Library updated");
            onSaved?.(saved);
            onClose();
          },
          onError: (cause) => setError(errorText(cause, "Could not update the library.")),
        },
      );
      return;
    }

    createLibrary.mutate(vars, {
      onSuccess: (saved) => {
        toast.success("Library created");
        onSaved?.(saved);
        onClose();
      },
      onError: (cause) => setError(errorText(cause, "Could not create the library.")),
    });
  }

  return (
    <Dialog
      open={open}
      title={editing ? "Edit library" : "New library"}
      description={
        editing
          ? "Update the collection details. Visibility only affects who can open it."
          : "Collections group novels without duplicating them."
      }
      onClose={onClose}
      footer={
        <>
          <Button variant="quiet" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" form={formId} disabled={saving}>
            {saving ? <Spinner /> : null}
            {editing ? "Save changes" : "Create library"}
          </Button>
        </>
      }
    >
      <form id={formId} className="space-y-4" onSubmit={handleSubmit}>
        <Input
          label="Name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={80}
          placeholder="e.g. Winter reading"
          required
          autoFocus
        />
        <Textarea
          label="Description"
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          maxLength={500}
          placeholder="What belongs in this collection?"
        />
        <label className="flex items-start gap-3 rounded-md border border-line bg-paper px-3 py-3 text-sm">
          <input
            type="checkbox"
            checked={isPublic}
            onChange={(event) => setIsPublic(event.target.checked)}
            className="mt-0.5 size-4 accent-rust"
          />
          <span>
            <span className="block font-medium">Public collection</span>
            <span className="mt-0.5 block text-xs leading-relaxed text-ink-soft">
              Anyone signed in can view it. Only you and admins can change it.
            </span>
          </span>
        </label>
        {error ? (
          <p
            role="alert"
            className="rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs text-rust-deep"
          >
            {error}
          </p>
        ) : null}
      </form>
    </Dialog>
  );
}
