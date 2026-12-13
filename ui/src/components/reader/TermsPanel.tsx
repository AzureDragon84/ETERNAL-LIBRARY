import { Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { Spinner } from "@/components/ui/Spinner";
import type { GlossaryEntry } from "@/lib/glossary";

export function TermsPanel({
  entries,
  loading,
  error,
  highlighting,
  manageHref,
}: {
  entries: GlossaryEntry[];
  loading: boolean;
  error: string | null;
  highlighting: boolean;
  manageHref?: string;
}) {
  const [filter, setFilter] = useState("");
  const visible = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    if (!needle) return entries;
    return entries.filter(
      (entry) =>
        entry.term.toLowerCase().includes(needle) ||
        entry.translation.toLowerCase().includes(needle),
    );
  }, [entries, filter]);

  if (loading) {
    return (
      <p className="inline-flex items-center gap-2 text-xs text-ink-faint">
        <Spinner className="size-3.5" /> Loading glossary…
      </p>
    );
  }

  if (error) {
    return (
      <p className="rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs leading-relaxed text-rust-deep">
        {error}
      </p>
    );
  }

  if (!entries.length) {
    return (
      <div>
        <p className="text-sm leading-relaxed text-ink-faint">
          No glossary terms for this novel yet. Build a glossary from the novel workspace,
          then its terms will be highlighted in the prose.
        </p>
        {manageHref ? (
          <Link
            to={manageHref}
            className="mt-2 inline-flex text-xs font-medium text-rust-deep underline"
          >
            Manage glossary
          </Link>
        ) : null}
      </div>
    );
  }

  return (
    <div>
      <div className="relative">
        <Search
          className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-ink-faint"
          aria-hidden="true"
        />
        <input
          type="search"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
          placeholder="Filter terms"
          aria-label="Filter glossary terms"
          className="h-9 w-full rounded-md border border-line bg-paper pl-8 pr-3 text-sm text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
        />
      </div>

      <p className="mt-2 text-[11px] text-ink-faint">
        {entries.length} {entries.length === 1 ? "term" : "terms"}
        {filter.trim() ? ` · ${visible.length} matching` : ""} ·{" "}
        {highlighting ? "highlighted in the prose" : "highlighting is off in Display"}
      </p>
      {manageHref ? (
        <Link
          to={manageHref}
          className="mt-1 inline-flex text-[11px] font-medium text-rust-deep underline"
        >
          Manage glossary
        </Link>
      ) : null}

      <ul className="mt-3 space-y-1.5">
        {visible.map((entry) => (
          <li
            key={`${entry.term}:${entry.translation}`}
            className="rounded-md border border-line/70 bg-paper px-3 py-2"
          >
            <p className="text-sm font-medium text-ink">{entry.term}</p>
            <p className="mt-0.5 text-xs leading-relaxed text-ink-soft">
              {entry.translation || "No translation recorded"}
            </p>
          </li>
        ))}
        {!visible.length ? (
          <li className="px-1 py-2 text-xs text-ink-faint">No terms match this filter.</li>
        ) : null}
      </ul>
    </div>
  );
}
