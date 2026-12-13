import { Check, Plus, Search } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { useAddNovelToLibrary } from "@/api/libraries";
import type { Novel } from "@/api/novels";
import { useNovels } from "@/api/novels";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { novelAuthor, novelChapterCount, novelId, novelLanguage } from "@/lib/novels";

type NovelPickerProps = {
  libraryId: string;
};

export function NovelPicker({ libraryId }: NovelPickerProps) {
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [added, setAdded] = useState<Set<string>>(new Set());

  // The route reuses this component when the library changes; start clean so a
  // novel added to the previous library is not marked as added here.
  useEffect(() => {
    setInput("");
    setQuery("");
    setFormError(null);
    setAdded(new Set());
  }, [libraryId]);

  const search = useNovels(
    { search: query, limit: 8, sort: "updated" },
    query.trim().length >= 2,
  );
  const addNovel = useAddNovelToLibrary();

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = input.trim();
    if (text.length < 2) {
      setFormError("Type at least two characters of the title, author or synopsis.");
      return;
    }
    setFormError(null);
    setQuery(text);
  }

  function add(novel: Novel) {
    const id = novelId(novel);
    if (!id || pendingId) return;
    setPendingId(id);
    addNovel.mutate(
      { libraryId, novelId: id },
      {
        onSuccess: () => {
          setAdded((current) => new Set(current).add(id));
          toast.success(`Added ${novel.title}`);
        },
        onError: (cause) => toast.error(errorText(cause, "Could not add the novel")),
        onSettled: () => setPendingId(null),
      },
    );
  }

  const results = search.data?.items ?? [];

  return (
    <section className="rounded-lg border border-line bg-paper-soft/75 p-4 md:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-serif text-xl">Add from the catalogue</h2>
          <p className="mt-1 text-xs text-ink-soft">
            Search the whole catalogue, then add a novel to this collection.
          </p>
        </div>
      </div>

      <form className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-end" onSubmit={handleSubmit}>
        <div className="relative min-w-0 flex-1">
          <Search
            className="pointer-events-none absolute left-3 top-[2.15rem] size-4 text-ink-faint"
            aria-hidden="true"
          />
          <Input
            label="Find a novel"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="Title, author or synopsis"
            className="pl-9"
            autoComplete="off"
          />
        </div>
        <Button type="submit" className="h-11 shrink-0">
          <Search className="size-4" aria-hidden="true" />
          Search
        </Button>
      </form>

      {formError ? <p className="mt-2 text-xs text-rust-deep">{formError}</p> : null}

      {query.trim().length < 2 ? (
        <p className="mt-3 text-xs text-ink-faint">
          Results appear here after a search. The catalogue also has its own filters.
        </p>
      ) : search.isPending ? (
        <div className="flex items-center gap-2 py-5 text-xs text-ink-soft">
          <Spinner className="text-rust" />
          Searching…
        </div>
      ) : search.isError ? (
        <div className="mt-3 rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs text-rust-deep">
          {errorText(search.error, "Could not search the catalogue.")}
        </div>
      ) : results.length === 0 ? (
        <p className="mt-3 rounded-md border border-dashed border-line px-3 py-4 text-xs text-ink-soft">
          No novels matched “{query}”.
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-line/80">
          {results.map((novel) => {
            const id = novelId(novel);
            const isAdded = added.has(id);
            const pending = pendingId === id;
            return (
              <li key={id} className="flex items-center gap-3 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{novel.title}</p>
                  <p className="mt-0.5 truncate text-[11px] text-ink-faint">
                    {novelAuthor(novel) ?? "Unknown author"} · {novelLanguage(novel)} ·{" "}
                    {novelChapterCount(novel)}
                  </p>
                </div>
                <Button
                  variant={isAdded ? "quiet" : "primary"}
                  className="h-8 shrink-0 px-3 text-xs"
                  onClick={() => add(novel)}
                  disabled={isAdded || pending || pendingId !== null}
                  aria-label={
                    isAdded ? `${novel.title} added` : `Add ${novel.title} to this library`
                  }
                >
                  {pending ? <Spinner /> : isAdded ? <Check className="size-3.5" /> : <Plus className="size-3.5" />}
                  {isAdded ? "Added" : pending ? "Adding…" : "Add"}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
