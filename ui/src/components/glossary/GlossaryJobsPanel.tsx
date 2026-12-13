import { Clock3, RefreshCw } from "lucide-react";
import { useMemo } from "react";

import type { Job } from "@/api/jobs";
import { JobCard } from "@/components/jobs/JobCard";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { languageLabel } from "@/lib/languages";

function jobLanguage(job: Job): string {
  const value = job.extra?.language ?? job.extra?.target_language;
  return typeof value === "string" ? value : "";
}

export function GlossaryJobsPanel({
  novelId,
  language,
  jobs,
  isPending,
  isError,
  error,
  onRefresh,
}: {
  novelId: string;
  language: string;
  jobs: Job[];
  isPending: boolean;
  isError: boolean;
  error: unknown;
  onRefresh: () => void;
}) {
  const glossaryJobs = useMemo(
    () =>
      jobs
        .filter(
          (job) =>
            job.type === 90 &&
            job.extra?.novel_id === novelId &&
            (!jobLanguage(job) || jobLanguage(job) === language),
        )
        .sort((left, right) => (right.created_at ?? 0) - (left.created_at ?? 0)),
    [jobs, language, novelId],
  );

  return (
    <div role="tabpanel" aria-label="Jobs" className="mt-5">
      <section>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="font-serif text-2xl tracking-tight">Glossary jobs</h2>
            <p className="mt-1 text-xs text-ink-soft">
              Active and finished runs for this novel and {languageLabel(language)}.
            </p>
          </div>
          <Button variant="quiet" className="h-9 text-xs" onClick={onRefresh}>
            <RefreshCw className="size-3.5" aria-hidden="true" />
            Refresh
          </Button>
        </div>

        {isPending ? (
          <div className="mt-5 flex items-center gap-2 py-8 text-sm text-ink-soft">
            <Spinner className="text-rust" />
            Loading jobs…
          </div>
        ) : isError ? (
          <div className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-5">
            <p className="text-sm text-rust-deep">
              {errorText(error, "Could not load glossary jobs.")}
            </p>
            <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={onRefresh}>
              Try again
            </Button>
          </div>
        ) : glossaryJobs.length === 0 ? (
          <div className="mt-5 rounded-lg border border-dashed border-line px-6 py-12 text-center">
            <Clock3 className="mx-auto size-7 text-ink-faint" aria-hidden="true" />
            <h3 className="mt-3 font-serif text-xl">No glossary jobs yet</h3>
            <p className="mx-auto mt-2 max-w-md text-sm text-ink-soft">
              Start a build or a details backfill from the Build tab. Finished runs stay here.
            </p>
          </div>
        ) : (
          <div className="mt-5 space-y-3">
            {glossaryJobs.map((job) => (
              <JobCard key={job.id} job={job} compact />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
