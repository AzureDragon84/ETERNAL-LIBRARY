import { BookOpen } from "lucide-react";
import { Link } from "react-router-dom";

import { useReadHistory } from "@/api/history";
import { relativeTime } from "@/lib/format";
import { novelId } from "@/lib/novels";
import { readerPath } from "@/lib/reader";

const STRIP_LIMIT = 4;

/** The last few novels opened in the reader, linking straight back into them. */
export function ContinueReading() {
  const history = useReadHistory({ limit: STRIP_LIMIT, offset: 0 });
  const items = (history.data?.items ?? []).filter((item) => novelId(item.novel));

  if (history.isError || items.length === 0) return null;

  return (
    <section className="mt-7">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-serif text-2xl">Continue reading</h2>
        <span className="text-[11px] text-ink-faint">most recently read first</span>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {items.map((item) => {
          const id = novelId(item.novel) as string;
          const href = item.last_chapter_id
            ? `${readerPath(id)}?chapter=${encodeURIComponent(item.last_chapter_id)}`
            : readerPath(id);
          return (
            <Link
              key={id}
              to={href}
              className="flex min-w-0 items-center gap-3 rounded-lg border border-line bg-paper-soft/70 p-3 transition-colors hover:border-rust/40 hover:bg-paper-soft"
            >
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium" title={item.novel.title}>
                  {item.novel.title}
                </p>
                <p className="mt-0.5 truncate text-[11px] text-ink-faint">
                  {item.read_count} {item.read_count === 1 ? "chapter" : "chapters"} ·{" "}
                  {relativeTime(item.last_read_at)}
                </p>
              </div>
              <BookOpen className="size-4 shrink-0 text-ink-faint" aria-hidden="true" />
            </Link>
          );
        })}
      </div>
    </section>
  );
}
