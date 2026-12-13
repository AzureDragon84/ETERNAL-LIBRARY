import { cn } from "@/lib/cn";
import { jobStatusMeta } from "@/lib/jobs";

export function StatusBadge({
  status,
  failed = 0,
  className,
}: {
  status: number;
  failed?: number;
  className?: string;
}) {
  const meta = jobStatusMeta(status, failed);
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[10px] font-medium uppercase tracking-wide",
        meta.badge,
        className,
      )}
    >
      <span className={cn("size-1.5 rounded-full", meta.dot)} aria-hidden="true" />
      {meta.label}
    </span>
  );
}
