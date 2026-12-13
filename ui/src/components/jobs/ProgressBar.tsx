import type { Job } from "@/api/jobs";
import { cn } from "@/lib/cn";
import { jobStatusMeta, progressPercent } from "@/lib/jobs";

export function ProgressBar({ job, className }: { job: Job; className?: string }) {
  const value = progressPercent(job);
  const meta = jobStatusMeta(job.status, job.failed);

  return (
    <div
      className={cn("h-1.5 overflow-hidden rounded-full bg-paper-deep", className)}
      role="progressbar"
      aria-label="Job progress"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(value)}
    >
      <div
        className={cn("h-full rounded-full transition-[width] duration-700", meta.bar)}
        style={{ width: `${value}%` }}
      />
    </div>
  );
}
