import { BookOpen } from "lucide-react";
import { Link } from "react-router-dom";

import { useNovels } from "@/api/novels";
import { useSourceDiagnosis } from "@/api/sources";
import { NovelCard } from "@/components/novels/NovelCard";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";

function SourceDiagnosis({ domain }: { domain: string }) {
  const diagnosis = useSourceDiagnosis(domain, true);
  const data = diagnosis.data;

  return (
    <section className="rounded-md border border-line bg-paper p-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-rust">
            Admin only
          </p>
          <h3 className="mt-1 font-serif text-xl tracking-tight">Diagnosis</h3>
          <p className="mt-1 max-w-xl text-xs leading-relaxed text-ink-soft">
            What the scraper has learned about this origin and what the crawl observed.
          </p>
        </div>
        <Button
          variant="ghost"
          className="h-8 px-2 text-xs"
          onClick={() => diagnosis.refetch()}
          disabled={diagnosis.isFetching}
        >
          {diagnosis.isFetching ? <Spinner /> : null}
          Refresh
        </Button>
      </div>

      {diagnosis.isError ? (
        <p className="mt-4 text-sm text-rust-deep">
          {errorText(diagnosis.error, "Could not load the diagnosis.")}
        </p>
      ) : diagnosis.isPending ? (
        <div className="mt-4 flex items-center gap-2 text-sm text-ink-soft">
          <Spinner className="text-rust" />
          Reading the source profile…
        </div>
      ) : data ? (
        <div className="mt-5 space-y-5">
          {data.known ? (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-md border border-line bg-paper-soft p-3">
                <p className="text-[10px] uppercase tracking-wide text-ink-faint">Successes</p>
                <p className="mt-1 text-sm font-medium">{formatCount(data.successes)}</p>
              </div>
              <div className="rounded-md border border-line bg-paper-soft p-3">
                <p className="text-[10px] uppercase tracking-wide text-ink-faint">Failures</p>
                <p className="mt-1 text-sm font-medium">{formatCount(data.failures)}</p>
              </div>
              <div className="rounded-md border border-line bg-paper-soft p-3">
                <p className="text-[10px] uppercase tracking-wide text-ink-faint">
                  Learned interval
                </p>
                <p className="mt-1 text-sm font-medium">{data.interval.toFixed(2)}s</p>
              </div>
              <div className="rounded-md border border-line bg-paper-soft p-3">
                <p className="text-[10px] uppercase tracking-wide text-ink-faint">
                  Consecutive failures
                </p>
                <p className="mt-1 text-sm font-medium">
                  {formatCount(data.consecutive_failures)}
                </p>
              </div>
            </div>
          ) : (
            <p className="rounded-md border border-line bg-paper-soft p-3 text-sm text-ink-soft">
              No crawl history for this origin yet.
            </p>
          )}

          {data.summary ? (
            <p className="rounded-md border border-line bg-paper-soft p-3 text-sm leading-relaxed text-ink-soft">
              {data.summary}
            </p>
          ) : null}

          {Object.keys(data.health ?? {}).length > 0 ? (
            <div>
              <h4 className="text-xs font-medium uppercase tracking-wide text-ink-faint">
                Crawl health
              </h4>
              <div className="mt-2 flex flex-wrap gap-2">
                {Object.entries(data.health ?? {}).map(([reason, count]) => (
                  <span
                    key={reason}
                    className="rounded-full border border-line bg-paper-soft px-2.5 py-1 text-[11px] text-ink-soft"
                  >
                    {reason}: {formatCount(count)}
                  </span>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function SourceNovels({ domain }: { domain: string }) {
  const novels = useNovels({ domain, limit: 6, sort: "updated" }, true);
  const allNovels = novels.data?.items ?? [];

  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h3 className="font-serif text-xl tracking-tight">Novels from this source</h3>
          <p className="mt-1 text-xs text-ink-soft">
            {formatCount(novels.data?.total ?? 0)} in the catalogue
            {allNovels.length > 0 ? ` · showing ${allNovels.length}` : ""}
          </p>
        </div>
        {(novels.data?.total ?? 0) > 0 ? (
          <Link
            to={`/novels?domain=${encodeURIComponent(domain)}`}
            className="text-xs text-rust-deep underline-offset-4 hover:underline"
          >
            See all in the catalogue
          </Link>
        ) : null}
      </div>

      {novels.isError ? (
        <p className="mt-4 text-sm text-rust-deep">
          {errorText(novels.error, "Could not load novels from this source.")}
        </p>
      ) : novels.isPending ? (
        <div className="mt-4 flex items-center gap-2 text-sm text-ink-soft">
          <Spinner className="text-rust" />
          Loading novels…
        </div>
      ) : allNovels.length === 0 ? (
        <div className="mt-4 rounded-lg border border-dashed border-line px-6 py-8 text-center">
          <BookOpen className="mx-auto size-6 text-ink-faint" aria-hidden="true" />
          <p className="mt-3 font-serif text-lg">No novels from this source yet</p>
          <p className="mx-auto mt-2 max-w-md text-sm text-ink-soft">
            Fetch a novel from this domain and it will appear here and in the catalogue.
          </p>
        </div>
      ) : (
        <div className="mt-4 space-y-2">
          {allNovels.map((novel) => (
            <NovelCard key={novel.id} novel={novel} layout="list" />
          ))}
        </div>
      )}
    </section>
  );
}

export function SourceExpansion({
  domain,
  isAdmin,
}: {
  domain: string;
  isAdmin: boolean;
}) {
  return (
    <div className="space-y-7">
      {isAdmin ? <SourceDiagnosis domain={domain} /> : null}
      <SourceNovels domain={domain} />
    </div>
  );
}
