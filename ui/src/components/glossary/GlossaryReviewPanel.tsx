import { RotateCcw } from "lucide-react";
import { toast } from "sonner";

import type { GlossarySnapshot } from "@/api/novelWorkspace";
import { useAllowRejectedGlossary } from "@/api/novelWorkspace";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";

export function GlossaryReviewPanel({
  novelId,
  language,
  snapshot,
  isPending,
  isError,
  error,
  onReload,
}: {
  novelId: string;
  language: string;
  snapshot: GlossarySnapshot | undefined;
  isPending: boolean;
  isError: boolean;
  error: unknown;
  onReload: () => void;
}) {
  const allowRejected = useAllowRejectedGlossary(novelId);
  const rejected = snapshot?.rejected ?? [];
  const revision = snapshot?.revision ?? 0;

  function restore(term: string) {
    allowRejected.mutate(
      { language, term, revision },
      {
        onSuccess: () => toast.success(`${term} can be proposed again`),
        onError: (cause) => toast.error(errorText(cause, "Could not restore the term")),
      },
    );
  }

  return (
    <div role="tabpanel" aria-label="Review" className="mt-5">
      <section className="rounded-lg border border-line bg-paper-soft/60 p-5">
        <div>
          <h2 className="font-serif text-2xl tracking-tight">Rejected terms</h2>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-soft">
            Builds skip these terms. Restore one to let a later build propose it again. A build
            records why it dropped a term when it has a reason.
          </p>
        </div>

        {isPending ? (
          <div className="flex items-center gap-2 py-8 text-sm text-ink-soft">
            <Spinner className="text-rust" />
            Loading rejected terms…
          </div>
        ) : isError ? (
          <div className="mt-5 rounded-md border border-rust/30 bg-rust/5 p-4">
            <p className="text-sm text-rust-deep">
              {errorText(error, "Could not load the rejected terms.")}
            </p>
            <Button variant="quiet" className="mt-3 h-8 text-xs" onClick={onReload}>
              Try again
            </Button>
          </div>
        ) : (
          <div className="mt-4 space-y-2">
            {rejected.map((term) => (
              <div
                key={term}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line/70 bg-paper-soft/50 px-3 py-2.5"
              >
                <div className="min-w-0">
                  <p className="break-words text-sm font-medium text-ink">{term}</p>
                  <p className="mt-0.5 break-words text-xs leading-relaxed text-ink-faint">
                    {snapshot?.rejections?.[term] || "No reason recorded"}
                  </p>
                </div>
                <Button
                  variant="quiet"
                  className="h-8 text-xs"
                  onClick={() => restore(term)}
                  disabled={allowRejected.isPending}
                >
                  {allowRejected.isPending ? (
                    <Spinner className="size-3" />
                  ) : (
                    <RotateCcw className="size-3.5" aria-hidden="true" />
                  )}
                  Restore
                </Button>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
