import { Link } from "react-router-dom";

import { useActiveJobs } from "@/api/jobs";
import { useAuth } from "@/auth/store";
import { isActiveJob } from "@/lib/jobs";

export function RunningJobsPill() {
  const { user } = useAuth();
  const userId = user?.role === "admin" ? undefined : user?.id;
  const query = useActiveJobs(userId);
  const active = (query.data?.items ?? []).filter(isActiveJob);

  if (active.length === 0) return null;

  return (
    <Link
      to="/requests?status=running"
      className="inline-flex h-8 items-center gap-2 rounded-full border border-rust/25 bg-rust/5 px-3 text-[11px] font-medium text-rust-deep transition-colors hover:border-rust/40 hover:bg-rust/10"
      title="Open the job queue"
    >
      <span className="relative flex size-2" aria-hidden="true">
        <span className="absolute inline-flex size-full animate-ping rounded-full bg-rust opacity-60" />
        <span className="relative inline-flex size-2 rounded-full bg-rust" />
      </span>
      {active.length} active
    </Link>
  );
}
