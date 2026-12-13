import { ArrowRight, Gauge } from "lucide-react";
import { Link } from "react-router-dom";

import { useLlmKeys, useLlmLedger } from "@/api/llm";
import { Spinner } from "@/components/ui/Spinner";
import { formatCount, formatTokens } from "@/lib/format";

function Metric({
  label,
  value,
  note,
  alert = false,
}: {
  label: string;
  value: string;
  note?: string;
  alert?: boolean;
}) {
  return (
    <div>
      <dt className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">{label}</dt>
      <dd className={`mt-1 text-lg font-semibold tabular-nums ${alert ? "text-rust-deep" : ""}`}>
        {value}
      </dd>
      {note ? <p className="mt-0.5 text-[11px] text-ink-faint">{note}</p> : null}
    </div>
  );
}

export function LlmSummaryCard() {
  const keys = useLlmKeys({ refetchInterval: 30_000 });
  const ledger = useLlmLedger("day", { refetchInterval: 30_000 });

  const provider = keys.data?.provider;
  const keyCount = keys.data?.keys.length;
  const projectCount = keys.data ? Object.keys(keys.data.projects).length : undefined;
  const aggregate = ledger.data?.aggregate;
  const requestsToday = ledger.data?.buckets.reduce(
    (total, bucket) => total + bucket.requests,
    0,
  );
  const pending = keys.isPending || ledger.isPending;
  const usageUnavailable = ledger.isError;
  const providerLabel = keys.isPending
    ? "Loading provider"
    : provider === "fake"
      ? "Fake provider"
      : provider
        ? "Gemini pool"
        : "Provider unknown";
  const metricValue = (value: string) => (usageUnavailable ? "—" : pending ? "…" : value);

  return (
    <section className="mt-4 rounded-lg border border-line bg-paper-soft/70 px-5 py-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-md border border-rust/20 bg-rust/5 text-rust-deep">
            <Gauge className="size-4" aria-hidden="true" />
          </span>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-serif text-xl tracking-tight">LLM</h2>
              <span
                className={`rounded-full border px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide ${
                  provider === "fake"
                    ? "border-rust/30 bg-rust/5 text-rust-deep"
                    : provider
                      ? "border-sage/30 bg-sage-soft text-sage"
                      : "border-line bg-paper-deep text-ink-soft"
                }`}
              >
                {providerLabel}
              </span>
            </div>
            <p className="mt-1 text-xs text-ink-faint">
              {pending ? (
                <span className="inline-flex items-center gap-1.5">
                  <Spinner className="size-3" /> Loading key pool…
                </span>
              ) : keys.isError ? (
                "Key pool unavailable"
              ) : keyCount === 0 ? (
                "No API keys configured"
              ) : (
                `${formatCount(keyCount ?? 0)} keys · ${formatCount(projectCount ?? 0)} projects`
              )}
            </p>
          </div>
        </div>
        <Link
          to="/admin/llm"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-rust-deep underline-offset-4 hover:underline"
        >
          Open LLM
          <ArrowRight className="size-3.5" aria-hidden="true" />
        </Link>
      </div>

      <dl className="mt-4 grid grid-cols-3 gap-4 border-t border-line/80 pt-3">
        <Metric
          label="Requests today"
          value={metricValue(formatCount(requestsToday ?? 0))}
          note="Pacific day"
        />
        <Metric
          label="Tokens today"
          value={metricValue(formatTokens(aggregate?.total_tokens))}
          note="Pacific day"
        />
        <Metric
          label="Errors"
          value={metricValue(formatCount(aggregate?.errors ?? 0))}
          note="failed requests"
          alert={Boolean(aggregate?.errors)}
        />
      </dl>
    </section>
  );
}
