import { cn } from "@/lib/cn";

type PagerProps = {
  page: number;
  limit: number;
  total: number;
  onPage: (page: number) => void;
  className?: string;
};

export function Pager({ page, limit, total, onPage, className }: PagerProps) {
  if (total <= limit) return null;
  const pages = Math.max(1, Math.ceil(total / limit));
  const first = total === 0 ? 0 : page * limit + 1;
  const last = Math.min(total, (page + 1) * limit);

  return (
    <div className={cn("flex flex-wrap items-center justify-between gap-3 text-xs", className)}>
      <p className="text-ink-faint">
        {first}–{last} of {total}
      </p>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => onPage(page - 1)}
          disabled={page <= 0}
          className="rounded-md border border-line px-3 py-1.5 text-ink-soft transition-colors hover:bg-paper-deep disabled:opacity-40"
        >
          Previous
        </button>
        <span className="px-1 text-ink-faint">
          {page + 1} / {pages}
        </span>
        <button
          type="button"
          onClick={() => onPage(page + 1)}
          disabled={page >= pages - 1}
          className="rounded-md border border-line px-3 py-1.5 text-ink-soft transition-colors hover:bg-paper-deep disabled:opacity-40"
        >
          Next
        </button>
      </div>
    </div>
  );
}
