import { ArrowLeft, Ban, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";

import { useCancelJob, useJob, useReplayJob } from "@/api/jobs";
import { useAuth } from "@/auth/store";
import { JobDetails } from "@/components/jobs/JobDetails";
import { StatusBadge } from "@/components/jobs/StatusBadge";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { formatDateTime, relativeTime } from "@/lib/format";
import { isActiveJob, jobDomain, jobNovelTitle, jobTypeLabel, replayConfirmCopy } from "@/lib/jobs";

export function JobDetailPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const query = useJob(jobId);
  const job = query.data;
  const active = job ? isActiveJob(job) : false;
  // The API's get-by-id route does not scope reads yet (F-016), so the UI must
  // not render another account's job when the id is typed in.
  const allowed = job && user ? user.role === "admin" || job.user_id === user.id : false;
  const cancel = useCancelJob();
  const replay = useReplayJob();
  const [confirmReplay, setConfirmReplay] = useState(false);

  if (query.isPending) {
    return (
      <div className="mx-auto flex max-w-3xl items-center gap-2 py-16 text-sm text-ink-soft">
        <Spinner className="text-rust" />
        Loading job…
      </div>
    );
  }

  if (query.isError || !job || !allowed) {
    return (
      <div className="mx-auto max-w-3xl py-12">
        <Link
          to="/requests"
          className="inline-flex items-center gap-1.5 text-xs text-ink-soft hover:text-ink"
        >
          <ArrowLeft className="size-3.5" aria-hidden="true" />
          Back to requests
        </Link>
        <h1 className="mt-5 font-serif text-3xl">Job not found</h1>
        <p className="mt-3 text-sm text-ink-soft">
          {query.error
            ? errorText(query.error, "This job may have been deleted.")
            : "This job may have been deleted, or it belongs to another account."}
        </p>
        <div className="mt-5 flex gap-2">
          <Button variant="quiet" onClick={() => query.refetch()}>
            Try again
          </Button>
          <Button variant="ghost" onClick={() => navigate("/requests")}>
            See all jobs
          </Button>
        </div>
      </div>
    );
  }

  const backTo = job.parent_job_id ? `/job/${job.parent_job_id}` : "/requests";
  const replayCopy = replayConfirmCopy(job);
  const novelTitle = jobNovelTitle(job);
  const domain = jobDomain(job);

  function handleCancel() {
    if (!job?.id) return;
    cancel.mutate(job.id, {
      onSuccess: () => toast.success("Cancellation requested"),
      onError: (cause) => toast.error(errorText(cause, "Could not cancel this job")),
    });
  }

  function handleReplay() {
    if (!job?.id) return;
    replay.mutate(job.id, {
      onSuccess: (next) => {
        toast.success("Job replayed");
        if (next.id) navigate(`/job/${next.id}`);
      },
      onError: (cause) => toast.error(errorText(cause, "Could not replay this job")),
    });
  }

  return (
    <div className="mx-auto max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link
          to={backTo}
          className="inline-flex items-center gap-1.5 text-xs text-ink-soft hover:text-ink"
        >
          <ArrowLeft className="size-3.5" aria-hidden="true" />
          {job.parent_job_id ? "Parent request" : "Back to requests"}
        </Link>
        <span className="text-[11px] text-ink-faint" title={formatDateTime(job.created_at)}>
          Created {relativeTime(job.created_at)} · updated {relativeTime(job.updated_at)}
        </span>
      </div>

      <header className="mt-5">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={job.status} failed={job.failed} />
          <span className="rounded-full border border-line px-2 py-0.5 text-[10px] uppercase tracking-wide text-ink-faint">
            {jobTypeLabel(job.type)}
          </span>
          {active ? (
            <span className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wide text-rust-deep">
              <span className="size-1.5 animate-pulse rounded-full bg-rust" aria-hidden="true" />
              live
            </span>
          ) : null}
        </div>
        <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
          <h1 className="max-w-3xl break-words font-serif text-3xl leading-tight tracking-tight md:text-4xl">
            {job.job_title || `Job ${job.id}`}
          </h1>
          <div className="flex shrink-0 flex-wrap gap-2">
            {active ? (
              <Button variant="quiet" onClick={handleCancel} disabled={cancel.isPending}>
                {cancel.isPending ? <Spinner /> : <Ban />}
                Cancel job
              </Button>
            ) : (
              <Button
                variant={job.status === 3 ? "primary" : "quiet"}
                onClick={job.status === 3 ? handleReplay : () => setConfirmReplay(true)}
                disabled={replay.isPending}
                aria-label={`${job.status === 3 ? "Retry" : "Run again"} ${job.job_title ?? job.id ?? "this job"}`}
              >
                {replay.isPending ? <Spinner /> : <RotateCcw />}
                {job.status === 3 ? "Retry job" : "Run again"}
              </Button>
            )}
          </div>
        </div>
        <p className="mt-2 text-xs text-ink-faint">
          {job.id ? <span className="font-mono">{job.id}</span> : null}
          {novelTitle ? <span> · {novelTitle}</span> : null}
          {domain ? <span> · {domain}</span> : null}
        </p>
      </header>

      <div className="mt-5">
        <JobDetails job={job} />
      </div>

      <ConfirmDialog
        open={confirmReplay}
        title={replayCopy.title}
        message={replayCopy.message}
        confirmLabel={replayCopy.confirmLabel}
        confirmVariant="primary"
        pending={replay.isPending}
        onConfirm={() => {
          setConfirmReplay(false);
          handleReplay();
        }}
        onClose={() => setConfirmReplay(false)}
      />
    </div>
  );
}
