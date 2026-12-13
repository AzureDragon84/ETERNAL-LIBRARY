import { AlertTriangle, Languages } from "lucide-react";

import type { GlossaryImpact } from "@/api/novelWorkspace";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { formatCount } from "@/lib/format";

export function GlossaryImpactBanner({
  impact,
  pending,
  onRetranslate,
}: {
  impact: GlossaryImpact | undefined;
  pending: boolean;
  onRetranslate: () => void;
}) {
  if (!impact || impact.total === 0) return null;
  const shown = impact.chapters.slice(0, 3);
  const remaining = impact.total - shown.length;

  return (
    <section className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-2 text-sm font-medium text-rust-deep">
            <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
            {formatCount(impact.total)} translated{" "}
            {impact.total === 1 ? "chapter uses" : "chapters use"} an old term.
          </p>
          <p className="mt-1 text-xs leading-relaxed text-ink-soft">
            {impact.terms.slice(0, 5).join(", ")}
            {impact.terms.length > 5 ? ` and ${impact.terms.length - 5} more` : ""} changed after
            these chapters were translated.
          </p>
          <p className="mt-1 text-[11px] text-ink-faint">
            {shown.map((chapter) => `#${chapter.serial} ${chapter.title}`).join(" · ")}
            {remaining > 0 ? ` · ${formatCount(remaining)} more` : ""}
          </p>
        </div>
        <Button
          variant="quiet"
          className="h-9 shrink-0 text-xs"
          onClick={onRetranslate}
          disabled={pending}
        >
          {pending ? <Spinner className="size-3.5" /> : <Languages className="size-3.5" />}
          Retranslate affected
        </Button>
      </div>
    </section>
  );
}
