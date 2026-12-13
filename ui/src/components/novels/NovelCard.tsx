import { ArrowRight, BookPlus } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { Novel } from "@/api/novels";
import { cn } from "@/lib/cn";
import {
  novelAuthor,
  novelChapterCount,
  novelId,
  novelLanguage,
  novelTagOverflow,
  novelTags,
  novelUpdated,
  novelVolumeCount,
} from "@/lib/novels";

type NovelCardProps = {
  novel: Novel;
  layout?: "grid" | "list";
  onAdd?: (novel: Novel) => void;
  action?: ReactNode;
  className?: string;
};

function NovelLink({
  novel,
  className,
  children,
}: {
  novel: Novel;
  className?: string;
  children: ReactNode;
}) {
  const id = novelId(novel);
  if (!id) return <span className={className}>{children}</span>;
  return (
    <Link to={`/novel/${id}`} title="Open the novel workspace" className={className}>
      {children}
    </Link>
  );
}

function NovelTags({ novel }: { novel: Novel }) {
  const tags = novelTags(novel);
  const overflow = novelTagOverflow(novel);
  if (tags.length === 0) return null;

  return (
    <div className="flex flex-wrap gap-1.5">
      {tags.map((tag) => (
        <span
          key={tag}
          className="rounded-full border border-line bg-paper px-2 py-0.5 text-[10px] text-ink-faint"
        >
          {tag}
        </span>
      ))}
      {overflow > 0 ? (
        <span className="px-1 py-0.5 text-[10px] text-ink-faint">+{overflow}</span>
      ) : null}
    </div>
  );
}

function ActionSlot({
  novel,
  onAdd,
  action,
}: {
  novel: Novel;
  onAdd?: (novel: Novel) => void;
  action?: ReactNode;
}) {
  if (action) return <>{action}</>;
  if (!onAdd) return null;

  return (
    <button
      type="button"
      onClick={() => onAdd(novel)}
      className="inline-flex size-8 items-center justify-center rounded-md border border-line bg-paper-soft/90 text-ink-soft backdrop-blur-sm transition-colors hover:border-rust/40 hover:text-rust-deep"
      aria-label={`Add ${novel.title} to a library`}
      title="Add to a library"
    >
      <BookPlus className="size-4" aria-hidden="true" />
    </button>
  );
}

export function NovelCard({ novel, layout = "grid", onAdd, action, className }: NovelCardProps) {
  const author = novelAuthor(novel);
  const language = novelLanguage(novel);

  if (layout === "list") {
    return (
      <article
        className={cn(
          "flex min-w-0 items-center gap-3 rounded-lg border border-line bg-paper-soft/70 p-3",
          className,
        )}
      >
        <div className="min-w-0 flex-1">
          <NovelLink
            novel={novel}
            className="group inline-flex max-w-full items-center gap-1.5 font-serif text-lg leading-tight tracking-tight hover:text-rust-deep"
          >
            <span className="truncate">{novel.title}</span>
            <ArrowRight
              className="size-3 shrink-0 text-ink-faint opacity-0 transition-opacity group-hover:opacity-100"
              aria-hidden="true"
            />
          </NovelLink>
          <p className="mt-0.5 truncate text-xs text-ink-soft">
            {author ? `${author} · ` : ""}
            {language} · {novel.domain}
          </p>
          <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-ink-faint">
            <span>{novelChapterCount(novel)}</span>
            <span>{novelVolumeCount(novel)}</span>
            <span>updated {novelUpdated(novel)}</span>
          </div>
        </div>

        <div className="shrink-0 text-right">
          <div className="flex justify-end">
            <ActionSlot novel={novel} onAdd={onAdd} action={action} />
          </div>
          <p className="mt-2 hidden text-[10px] text-ink-faint sm:block">{novel.domain}</p>
        </div>
      </article>
    );
  }

  return (
    <article
      className={cn(
        "group flex min-w-0 flex-col overflow-hidden rounded-lg border border-line bg-paper-soft/75",
        className,
      )}
    >
      <div className="flex items-start justify-between gap-2 p-4 pb-0">
        <p className="text-[10px] uppercase tracking-[0.16em] text-ink-faint">{language}</p>
        <ActionSlot novel={novel} onAdd={onAdd} action={action} />
      </div>

      <div className="flex flex-1 flex-col p-4 pt-2">
        <NovelLink
          novel={novel}
          className="group/link mt-1 block font-serif text-xl leading-tight tracking-tight hover:text-rust-deep"
        >
          <span className="line-clamp-2">{novel.title}</span>
        </NovelLink>
        <p className="mt-1 truncate text-xs text-ink-soft">
          {author ?? "Unknown author"} · {novel.domain}
        </p>

        {novel.manga || novel.mtl ? (
          <div className="mt-2 flex gap-1">
            {novel.manga ? (
              <span className="rounded-full bg-ink/75 px-2 py-0.5 text-[9px] font-medium uppercase tracking-wide text-paper-soft">
                Manga
              </span>
            ) : null}
            {novel.mtl ? (
              <span className="rounded-full bg-ink/75 px-2 py-0.5 text-[9px] font-medium uppercase tracking-wide text-paper-soft">
                MTL
              </span>
            ) : null}
          </div>
        ) : null}

        <div className="mt-3">
          <NovelTags novel={novel} />
        </div>

        <div className="mt-auto flex items-end justify-between gap-3 pt-4 text-[11px] text-ink-faint">
          <span>{novelChapterCount(novel)}</span>
          <span>updated {novelUpdated(novel)}</span>
        </div>
      </div>
    </article>
  );
}
