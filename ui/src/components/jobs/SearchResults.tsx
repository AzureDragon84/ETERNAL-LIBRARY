import { Download, ExternalLink, Search } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import type { Job } from "@/api/jobs";
import { useCreateFetchJob } from "@/api/jobs";
import { Button } from "@/components/ui/Button";
import { Pager } from "@/components/ui/Pager";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { isActiveJob, jobSearchResults, type JobSearchResult } from "@/lib/jobs";

const PAGE_SIZE = 10;

function hostOf(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}

export function SearchResults({ job }: { job: Job }) {
  const navigate = useNavigate();
  const createFetch = useCreateFetchJob();
  const [page, setPage] = useState(0);
  const [fetchingUrl, setFetchingUrl] = useState<string | null>(null);
  const results = jobSearchResults(job);
  const emptyMessage = isActiveJob(job)
    ? "Searching the enabled sources…"
    : job.status === 3
      ? "The search failed before returning any results."
      : job.status === 4
        ? "The search was canceled before returning any results."
        : "No matching novels were found.";

  const pages = Math.max(1, Math.ceil(results.length / PAGE_SIZE));
  const safePage = Math.min(page, pages - 1);
  const visible = results.slice(safePage * PAGE_SIZE, safePage * PAGE_SIZE + PAGE_SIZE);

  function fetchResult(result: JobSearchResult) {
    setFetchingUrl(result.url);
    createFetch.mutate(
      { urls: [result.url], full: false },
      {
        onSuccess: (next) => {
          toast.success("Fetch job started");
          if (next.id) navigate(`/job/${next.id}`);
        },
        onError: (cause) => toast.error(errorText(cause, "Could not start the fetch")),
        onSettled: () => setFetchingUrl(null),
      },
    );
  }

  if (results.length === 0) {
    return (
      <section className="rounded-lg border border-line bg-paper-soft/70 p-5">
        <div className="flex items-center gap-2">
          <Search className="size-4 text-ink-faint" aria-hidden="true" />
          <h2 className="font-serif text-xl">Search results</h2>
        </div>
        <p className="mt-3 text-sm text-ink-soft">{emptyMessage}</p>
      </section>
    );
  }

  return (
    <section className="rounded-lg border border-line bg-paper-soft/70 p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="flex items-center gap-2">
          <Search className="size-4 text-ink-faint" aria-hidden="true" />
          <h2 className="font-serif text-xl">Search results</h2>
        </div>
        <span className="text-xs text-ink-faint">
          {results.length} {results.length === 1 ? "novel" : "novels"} found
        </span>
      </div>

      <ul className="mt-4 divide-y divide-line/70">
        {visible.map((result) => (
          <li key={result.url} className="flex flex-wrap items-center gap-3 py-3 first:pt-0">
            <div className="min-w-0 flex-1">
              <a
                href={result.url}
                target="_blank"
                rel="noopener noreferrer"
                className="line-clamp-1 text-sm font-medium hover:text-rust-deep"
              >
                {result.title}
              </a>
              <p className="mt-0.5 flex items-center gap-1 truncate text-[11px] text-ink-faint">
                <ExternalLink className="size-3 shrink-0" aria-hidden="true" />
                {hostOf(result.url)}
              </p>
              {result.info ? (
                <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-ink-soft">
                  {result.info}
                </p>
              ) : null}
            </div>
            <Button
              variant="quiet"
              className="h-8 px-2.5 text-xs"
              onClick={() => fetchResult(result)}
              disabled={fetchingUrl !== null}
            >
              {fetchingUrl === result.url ? (
                <Spinner className="size-3.5" />
              ) : (
                <Download className="size-3.5" />
              )}
              Fetch
            </Button>
          </li>
        ))}
      </ul>

      <Pager
        page={safePage}
        limit={PAGE_SIZE}
        total={results.length}
        onPage={setPage}
        className="mt-4"
      />
    </section>
  );
}
