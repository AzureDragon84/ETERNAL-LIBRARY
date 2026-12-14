import type { UseQueryResult } from "@tanstack/react-query";
import {
  AlertTriangle,
  Boxes,
  Calculator,
  CheckCircle2,
  Gauge,
  KeyRound,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  XCircle,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import {
  useAddLlmKeys,
  useDeleteLlmKey,
  useLlmKeys,
  useLlmLedger,
  useLlmModels,
  useLlmPool,
  useLlmThreads,
  useTestLlmKey,
  type LlmKey,
  type LlmKeysResponse,
  type LlmLedger,
  type LlmPoolUnit,
  type LlmTaskLimits,
  type LlmTaskUsage,
  type LlmWindow,
} from "@/api/llm";
import { AdminGate } from "@/components/admin/AdminGate";
import { TokenCalculator } from "@/components/llm/TokenCalculator";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Spinner } from "@/components/ui/Spinner";
import { Textarea } from "@/components/ui/Textarea";
import { errorText } from "@/lib/errors";
import { formatCount, formatDateTime, formatTokens } from "@/lib/format";

type KeysQuery = UseQueryResult<LlmKeysResponse, Error>;

type Notice = {
  tone: "warning" | "error" | "success" | "info";
  text: string;
};

const NOTICE_CLASSES: Record<Notice["tone"], string> = {
  warning: "border-rust/25 bg-rust/5 text-rust-deep",
  error: "border-rust/30 bg-rust/5 text-rust-deep",
  success: "border-sage/30 bg-sage-soft/60 text-sage",
  info: "border-line bg-paper-deep/40 text-ink-soft",
};

function NoticeLine({ notice }: { notice: Notice }) {
  return (
    <p
      role={notice.tone === "error" ? "alert" : undefined}
      className={`rounded-md border px-3 py-2 text-xs leading-relaxed ${NOTICE_CLASSES[notice.tone]}`}
    >
      {notice.text}
    </p>
  );
}

function Panel({
  title,
  description,
  actions,
  children,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="min-w-0 rounded-lg border border-line bg-paper-soft/70">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <h2 className="font-serif text-xl tracking-tight">{title}</h2>
          {description ? (
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-soft">{description}</p>
          ) : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </header>
      <div className="px-5 py-5">{children}</div>
    </section>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="rounded-md border border-line bg-paper px-4 py-3">
      <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">{label}</p>
      <p className="mt-1 text-lg font-semibold tabular-nums text-ink">{value}</p>
      {note ? <p className="mt-1 text-[11px] leading-relaxed text-ink-faint">{note}</p> : null}
    </div>
  );
}

function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-ink-soft">
      <Spinner className="text-rust" />
      {label}
    </div>
  );
}

function QueryError({ error, onRetry }: { error: Error; onRetry: () => void }) {
  return (
    <div className="rounded-md border border-rust/30 bg-rust/5 px-4 py-3">
      <div className="flex items-start gap-2 text-sm text-rust-deep">
        <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span>{errorText(error, "Could not load this data.")}</span>
      </div>
      <Button variant="quiet" className="mt-3 h-8 px-3 text-xs" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

function ProviderBadge({ provider }: { provider?: "gemini" | "fake" }) {
  const fake = provider === "fake";
  const neutral = !provider;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide ${
        fake
          ? "border-rust/30 bg-rust/5 text-rust-deep"
          : neutral
            ? "border-line bg-paper-deep text-ink-soft"
            : "border-sage/30 bg-sage-soft text-sage"
      }`}
    >
      <ShieldCheck className="size-3" aria-hidden="true" />
      {provider ? (fake ? "Fake provider" : "Gemini pool") : "Loading provider"}
    </span>
  );
}

function limitNote(limits?: LlmTaskLimits): string {
  if (!limits) return "No limits reported";
  return `${formatCount(limits.rpm)} RPM · ${formatTokens(limits.tpm)} TPM · ${formatCount(
    limits.rpd,
  )} RPD per project`;
}

function useNow(intervalMs = 30_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(timer);
  }, [intervalMs]);
  return now;
}

/** A live countdown to an ISO deadline, e.g. "7h 12m". */
function formatRemaining(until: string, now: number): string {
  const at = Date.parse(until);
  if (Number.isNaN(at)) return "";
  const left = Math.max(0, Math.round((at - now) / 1000));
  if (left <= 0) return "resuming";
  const hours = Math.floor(left / 3600);
  const minutes = Math.floor((left % 3600) / 60);
  if (hours) return `${hours}h ${minutes}m`;
  if (minutes) return `${minutes}m ${left % 60}s`;
  return `${left}s`;
}

function formatWait(seconds: number): string {
  if (seconds < 90) return `${seconds}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  return `${Math.floor(seconds / 3600)}h ${Math.round((seconds % 3600) / 60)}m`;
}

function Meter({ used, cap }: { used: number; cap: number }) {
  const percent = cap > 0 ? Math.min(100, (100 * used) / cap) : 0;
  return (
    <div className="min-w-28 space-y-1">
      <div className="h-1.5 overflow-hidden rounded-full bg-paper-deep">
        <div
          className={`h-full rounded-full ${percent >= 90 ? "bg-rust" : "bg-sage"}`}
          style={{ width: `${percent}%` }}
        />
      </div>
      <span className="block text-[11px] tabular-nums text-ink-faint">
        {formatCount(used)} / {formatCount(cap)}
      </span>
    </div>
  );
}

function RequestStatus({ status }: { status: string }) {
  const tone =
    status === "ok"
      ? "border-sage/30 bg-sage-soft text-sage"
      : status === "error"
        ? "border-rust/30 bg-rust/5 text-rust-deep"
        : "border-line bg-paper-deep text-ink-soft";
  return (
    <span className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-medium ${tone}`}>
      {status || "—"}
    </span>
  );
}

function KeysPanel({
  keysQuery,
  disabledKeys,
  pausedKeys,
}: {
  keysQuery: KeysQuery;
  disabledKeys: Set<string>;
  pausedKeys: Map<string, { until: string; note: string }>;
}) {
  const now = useNow();
  const addKeys = useAddLlmKeys();
  const deleteKey = useDeleteLlmKey();
  const testKey = useTestLlmKey();
  const [text, setText] = useState("");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [tests, setTests] = useState<
    Record<string, { status: "pending" | "ok" | "error"; message: string }>
  >({});

  const data = keysQuery.data;
  const sharedProjects = Object.entries(data?.projects ?? {}).filter(
    ([, names]) => names.length > 1,
  );

  async function add() {
    if (!text.trim() || addKeys.isPending) return;
    setNotice(null);
    try {
      const result = await addKeys.mutateAsync(text);
      const parts = [
        `Added ${formatCount(result.added.length)} key${result.added.length === 1 ? "" : "s"}`,
      ];
      if (result.retired)
        parts.push(`${formatCount(result.retired)} AIza ${result.retired === 1 ? "key" : "keys"} skipped`);
      if (result.duplicates) parts.push(`${formatCount(result.duplicates)} duplicate`);
      if (result.invalid) parts.push(`${formatCount(result.invalid)} invalid`);
      parts.push(`${formatCount(result.total)} total`);
      setNotice({
        tone: result.added.length ? (result.invalid ? "warning" : "success") : "warning",
        text: parts.join(" · "),
      });
      setText("");
      if (result.added.length) toast.success("Key pool updated");
      else toast.warning("No new keys were added");
    } catch (cause) {
      const message = errorText(cause, "Could not add these keys.");
      setNotice({ tone: "error", text: message });
      toast.error(message);
    }
  }

  async function test(key: LlmKey) {
    setTests((current) => ({
      ...current,
      [key.name]: { status: "pending", message: "Testing…" },
    }));
    try {
      const result = await testKey.mutateAsync(key.name);
      setTests((current) => ({
        ...current,
        [key.name]: result.ok
          ? {
              status: "ok",
              message: `OK · ${result.model ?? "connected"}${result.fake ? " (fake)" : ""}`,
            }
          : { status: "error", message: result.error || "Test failed" },
      }));
    } catch (cause) {
      setTests((current) => ({
        ...current,
        [key.name]: { status: "error", message: errorText(cause, "Test failed") },
      }));
    }
  }

  async function remove() {
    if (!deleting) return;
    try {
      const result = await deleteKey.mutateAsync(deleting);
      if (result.removed) {
        setNotice(null);
        toast.success(`Removed ${deleting}`);
      } else {
        toast.error(`No stored key named ${deleting}`);
      }
      setDeleting(null);
    } catch (cause) {
      toast.error(errorText(cause, "Could not remove this key."));
    }
  }

  return (
    <>
      <Panel
        title="API keys"
        description="One key per line: AQ.Ab8…, AQ.Ab8…,project-a, or NAME=AQ.Ab8…,project-a. Google stopped issuing AIza… keys, so this panel rejects them. Keys in the same GCP project share one quota."
      >
        <Textarea
          label="Add keys"
          value={text}
          onChange={(event) => setText(event.target.value)}
          rows={5}
          placeholder={"key1=AQ.Ab8…,project-a\nAQ.Ab8…,project-b"}
          spellCheck={false}
          className="font-mono text-xs"
          disabled={addKeys.isPending}
        />
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button
            className="h-9 text-xs"
            onClick={() => void add()}
            disabled={!text.trim() || addKeys.isPending}
          >
            {addKeys.isPending ? <Spinner /> : <Plus className="size-3.5" aria-hidden="true" />}
            Add keys
          </Button>
        </div>

        {notice ? <div className="mt-4"><NoticeLine notice={notice} /></div> : null}

        {sharedProjects.map(([project, names]) => (
          <div key={project} className="mt-3">
            <NoticeLine
              notice={{
                tone: "warning",
                text: `${project} holds ${formatCount(names.length)} keys; keys in one GCP project share one quota.`,
              }}
            />
          </div>
        ))}

        <div className="mt-5">
          {keysQuery.isPending ? (
            <Loading label="Loading keys…" />
          ) : keysQuery.isError ? (
            <QueryError error={keysQuery.error} onRetry={() => void keysQuery.refetch()} />
          ) : !data?.keys.length ? (
            <NoticeLine notice={{ tone: "info", text: "No keys yet. Paste one above to create a project." }} />
          ) : (
            <>
              {data.keys.some((key) => key.source === "env") ? (
                <div className="mb-3">
                  <NoticeLine
                    notice={{
                      tone: "info",
                      text: "Keys marked environment are read-only. Change GEMINI_KEYS or GEMINI_API_KEY in the deployment to remove them.",
                    }}
                  />
                </div>
              ) : null}
              <div className="overflow-x-auto rounded-md border border-line">
                <table className="w-full min-w-[46rem] border-collapse text-left text-sm">
                  <thead className="bg-paper-deep/60 text-[10px] uppercase tracking-[0.12em] text-ink-faint">
                    <tr>
                      <th className="px-3 py-2.5 font-medium">Name</th>
                      <th className="px-3 py-2.5 font-medium">Project</th>
                      <th className="px-3 py-2.5 font-medium">Key</th>
                      <th className="px-3 py-2.5 font-medium">Source</th>
                      <th className="px-3 py-2.5 font-medium">Check</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {data.keys.map((key) => {
                      const check = tests[key.name];
                      return (
                        <tr key={key.name} className="align-top">
                          <td className="px-3 py-3 font-medium">
                            {key.name}
                            {pausedKeys.has(key.name) ? (
                              <span
                                className="ml-2 inline-flex rounded-full border border-line bg-paper-deep px-1.5 py-0.5 text-[9px] uppercase tracking-wide text-ink-soft"
                                title={pausedKeys.get(key.name)?.note || "No quota for this project"}
                              >
                                paused · {formatRemaining(pausedKeys.get(key.name)?.until ?? "", now)}
                              </span>
                            ) : disabledKeys.has(key.name) ? (
                              <span className="ml-2 rounded-full border border-rust/30 bg-rust/5 px-1.5 py-0.5 text-[9px] uppercase tracking-wide text-rust-deep">
                                disabled
                              </span>
                            ) : key.retired ? (
                              <span
                                className="ml-2 rounded-full border border-rust/30 bg-rust/5 px-1.5 py-0.5 text-[9px] uppercase tracking-wide text-rust-deep"
                                title="Google stopped issuing AIza keys; the pool ignores this one."
                              >
                                retired
                              </span>
                            ) : null}
                          </td>
                          <td className="px-3 py-3 text-ink-soft">{key.project}</td>
                          <td className="px-3 py-3 font-mono text-xs text-ink-soft">{key.key}</td>
                          <td className="px-3 py-3">
                            <span className="rounded-full border border-line bg-paper px-2 py-0.5 text-[10px] text-ink-faint">
                              {key.source === "env" ? "environment" : "file"}
                            </span>
                          </td>
                          <td className="px-3 py-3">
                            <div className="flex flex-wrap items-center gap-2">
                              <Button
                                variant="quiet"
                                className="h-8 px-2.5 text-xs"
                                onClick={() => void test(key)}
                                disabled={check?.status === "pending"}
                              >
                                {check?.status === "pending" ? (
                                  <Spinner />
                                ) : check?.status === "ok" ? (
                                  <CheckCircle2 className="size-3.5 text-sage" aria-hidden="true" />
                                ) : check?.status === "error" ? (
                                  <XCircle className="size-3.5 text-rust-deep" aria-hidden="true" />
                                ) : null}
                                Test
                              </Button>
                              {key.source === "env" ? (
                                <span className="text-[11px] text-ink-faint">managed by env</span>
                              ) : (
                                <Button
                                  variant="ghost"
                                  className="h-8 px-2 text-xs text-rust-deep hover:bg-rust/10"
                                  onClick={() => setDeleting(key.name)}
                                >
                                  <Trash2 className="size-3.5" aria-hidden="true" />
                                  Delete
                                </Button>
                              )}
                              {check ? (
                                <span
                                  className={`text-[11px] ${
                                    check.status === "ok"
                                      ? "text-sage"
                                      : check.status === "error"
                                        ? "text-rust-deep"
                                        : "text-ink-faint"
                                  }`}
                                >
                                  {check.message}
                                </span>
                              ) : null}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      </Panel>

      <ConfirmDialog
        open={Boolean(deleting)}
        title="Remove API key?"
        message={`Remove ${deleting ?? "this key"} from the stored key pool? Jobs will stop using it immediately.`}
        confirmLabel="Remove key"
        pending={deleteKey.isPending}
        onConfirm={() => void remove()}
        onClose={() => {
          if (!deleteKey.isPending) setDeleting(null);
        }}
      />
    </>
  );
}

function CapacityPanel() {
  const poolQuery = useLlmPool();
  const ledgerQuery = useLlmLedger("day");
  const pool = poolQuery.data;
  const aggregate = ledgerQuery.data?.aggregate;
  const translate = pool?.limits.translate;
  const summary = pool?.limits.summary;
  const projects = pool?.units.length ?? aggregate?.projects ?? 0;
  const poolKeys = pool?.units.flatMap((unit) => unit.keys) ?? [];
  const usableKeys = poolKeys.filter((key) => !key.disabled).length;
  const tpmCaps = [
    ...new Set(
      [translate?.tpm, summary?.tpm].filter((value): value is number => Boolean(value)),
    ),
  ];
  const tpm = tpmCaps.length === 1 ? formatTokens(tpmCaps[0]) : tpmCaps.length ? "varies" : "—";

  return (
    <Panel
      title="Capacity"
      description="RPM and RPD multiply by distinct GCP projects. TPM is a per-project ceiling and is never pooled."
    >
      {poolQuery.isError ? (
        <QueryError error={poolQuery.error} onRetry={() => void poolQuery.refetch()} />
      ) : poolQuery.isPending ? (
        <Loading label="Loading capacity…" />
      ) : (
        <>
          {ledgerQuery.isError ? (
            <div className="mb-4">
              <QueryError
                error={ledgerQuery.error}
                onRetry={() => void ledgerQuery.refetch()}
              />
            </div>
          ) : null}

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Stat
              label="Projects"
              value={formatCount(projects)}
              note="distinct GCP quota units"
            />
            <Stat
              label="Usable keys"
              value={`${formatCount(usableKeys)} / ${formatCount(poolKeys.length)}`}
              note="registered keys not disabled"
            />
            <Stat
              label="Translate model"
              value={translate?.model ?? "—"}
              note={limitNote(translate)}
            />
            <Stat
              label="Summary model"
              value={summary?.model ?? "—"}
              note={limitNote(summary)}
            />
            <Stat
              label="RPM cap sum"
              value={aggregate ? formatCount(aggregate.rpm.cap) : "…"}
              note="sum of per-project caps"
            />
            <Stat
              label="RPD cap sum"
              value={aggregate ? formatCount(aggregate.rpd.cap) : "…"}
              note="sum of per-project caps"
            />
            <Stat
              label="TPM per project"
              value={tpm}
              note="each project has its own limit; never pooled"
            />
          </div>

          {!poolQuery.isPending && projects === 0 ? (
            <div className="mt-4">
              <NoticeLine
                notice={{
                  tone: "warning",
                  text: "No distinct projects yet, so no quota is available. Add a key above.",
                }}
              />
            </div>
          ) : null}

          {poolKeys.length > 0 && usableKeys === 0 ? (
            <div className="mt-4">
              <NoticeLine
                notice={{
                  tone: "warning",
                  text: "All keys are disabled. New requests will fail until a key passes a test or is replaced.",
                }}
              />
            </div>
          ) : null}
        </>
      )}
    </Panel>
  );
}

function ThreadsPanel() {
  const threadsQuery = useLlmThreads();
  const data = threadsQuery.data;
  const jobs = data ? Object.entries(data.jobs.by_type) : [];
  const tasks = data ? Object.entries(data.requests.by_task) : [];

  return (
    <Panel
      title="Live threads"
      description="Running jobs per type and model requests in flight. Read-only; it refreshes every 3 seconds."
      actions={
        <Button
          variant="quiet"
          className="h-8 px-3 text-xs"
          onClick={() => void threadsQuery.refetch()}
          disabled={threadsQuery.isFetching}
        >
          <RefreshCw
            className={`size-3.5 ${threadsQuery.isFetching ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          Refresh
        </Button>
      }
    >
      {threadsQuery.isPending ? (
        <Loading label="Reading the thread use…" />
      ) : threadsQuery.isError ? (
        <QueryError
          error={threadsQuery.error}
          onRetry={() => void threadsQuery.refetch()}
        />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat
              label="Jobs running"
              value={`${formatCount(data?.jobs.running ?? 0)} / ${formatCount(
                data?.workers.active ?? 0,
              )}`}
              note={`crawl setting ${formatCount(
                data?.workers.configured ?? 0,
              )}; the LLM worker setting can raise it`}
            />
            <Stat
              label="Model requests in flight"
              value={formatCount(data?.requests.in_flight ?? 0)}
              note={
                data?.requests.waiting
                  ? `sending now; ${formatCount(data.requests.waiting)} waiting for a free slot`
                  : "sending to the provider now"
              }
            />
            <Stat
              label="Peak requests"
              value={formatCount(data?.requests.peak ?? 0)}
              note="since the app started"
            />
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <div className="rounded-md border border-line bg-paper px-4 py-3">
              <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
                Jobs per type
              </p>
              {jobs.length === 0 ? (
                <p className="mt-2 text-xs text-ink-faint">No job is running.</p>
              ) : (
                <ul className="mt-2 space-y-1 text-sm tabular-nums">
                  {jobs.map(([name, count]) => (
                    <li key={name} className="flex items-baseline justify-between gap-3">
                      <span className="text-xs text-ink-soft">
                        {name.replace(/_/g, " ").toLowerCase()}
                      </span>
                      <span className="font-medium">
                        {formatCount(count)}
                        {data?.jobs.caps?.[name]
                          ? ` / ${formatCount(data.jobs.caps[name])}`
                          : ""}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="rounded-md border border-line bg-paper px-4 py-3">
              <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
                Requests per task
              </p>
              {tasks.length === 0 ? (
                <p className="mt-2 text-xs text-ink-faint">No request is in flight.</p>
              ) : (
                <ul className="mt-2 space-y-1 text-sm tabular-nums">
                  {tasks.map(([name, count]) => (
                    <li key={name} className="flex items-baseline justify-between gap-3">
                      <span className="text-xs text-ink-soft">{name}</span>
                      <span className="font-medium">{formatCount(count)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </>
      )}
    </Panel>
  );
}

function PoolPanel() {
  const poolQuery = useLlmPool();
  const units: LlmPoolUnit[] = poolQuery.data?.units ?? [];
  // One row per (project, model). Tasks that share a model share one bucket,
  // so translate and summary would otherwise repeat the same meter twice.
  const rows = units.flatMap((unit) => {
    const byModel = new Map<
      string,
      { model: string; usage: LlmTaskUsage; tasks: string[] }
    >();
    for (const [task, usage] of Object.entries(unit.tasks)) {
      const row = byModel.get(usage.model);
      if (row) row.tasks.push(task);
      else byModel.set(usage.model, { model: usage.model, usage, tasks: [task] });
    }
    return Array.from(byModel.values()).map((row) => ({ unit, ...row }));
  });
  // One meter per (project, model); tasks that share a model share one bucket.
  const meters = units.flatMap((unit) =>
    unit.buckets.length
      ? unit.buckets
      : Array.from(
          new Map(Object.values(unit.tasks).map((usage) => [usage.model, usage])).values(),
        ),
  );
  const usedToday = meters.reduce((sum, usage) => sum + usage.used_today, 0);
  const dailyCap = meters.reduce((sum, usage) => sum + usage.rpd, 0);
  const percent = dailyCap > 0 ? Math.min(100, Math.round((100 * usedToday) / dailyCap)) : 0;

  return (
    <Panel
      title="Pool usage"
      description="Live per-project meters. Translation and summaries share a bucket when they use the same model."
      actions={
        <Button
          variant="quiet"
          className="h-8 px-3 text-xs"
          onClick={() => void poolQuery.refetch()}
          disabled={poolQuery.isFetching}
        >
          <RefreshCw className={`size-3.5 ${poolQuery.isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </Button>
      }
    >
      {poolQuery.isPending ? (
        <Loading label="Loading pool…" />
      ) : poolQuery.isError ? (
        <QueryError error={poolQuery.error} onRetry={() => void poolQuery.refetch()} />
      ) : rows.length === 0 ? (
        <NoticeLine
          notice={{ tone: "info", text: "No projects yet. Add a key above." }}
        />
      ) : (
        <>
          <div className="mb-4 rounded-md border border-line bg-paper px-4 py-3">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
              <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
                Requests used today
              </p>
              <p className="text-sm tabular-nums text-ink">
                <span className="font-semibold">{formatCount(usedToday)}</span>
                <span className="text-ink-faint">
                  {" "}
                  / {formatCount(dailyCap)} · {percent}%
                </span>
              </p>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-paper-deep">
              <div
                className={`h-full rounded-full ${percent >= 90 ? "bg-rust" : "bg-sage"}`}
                style={{ width: `${percent}%` }}
              />
            </div>
            <p className="mt-1.5 text-[11px] leading-relaxed text-ink-faint">
              Daily counters reset at midnight Pacific. TPM is never pooled.
            </p>
          </div>

          <div className="overflow-x-auto rounded-md border border-line">
              <table className="w-full min-w-[54rem] border-collapse text-left text-sm">
              <thead className="bg-paper-deep/60 text-[10px] uppercase tracking-[0.12em] text-ink-faint">
                <tr>
                  <th className="px-3 py-2.5 font-medium">Project</th>
                  <th className="px-3 py-2.5 font-medium">Keys</th>
                  <th className="px-3 py-2.5 font-medium">Task</th>
                  <th className="px-3 py-2.5 font-medium">Today</th>
                  <th className="px-3 py-2.5 font-medium">Last minute</th>
                  <th className="px-3 py-2.5 font-medium">Cooldown</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {rows.map(({ unit, model, usage, tasks }) => (
                  <tr key={`${unit.project}-${model}`}>
                    <td className="px-3 py-3 font-medium">{unit.project}</td>
                    <td className="max-w-56 px-3 py-3 text-xs text-ink-soft">
                                              <span className="block truncate" title={unit.keys.map((key) => key.name).join(", ")}>
                        {unit.keys
                          .map((key) => (key.disabled ? `${key.name} (paused)` : key.name))
                          .join(", ") || "—"}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-xs">
                      <span className="font-medium">{tasks.join(" + ")}</span>
                      <span className="ml-1 text-ink-faint">
                        · {model}
                        {tasks.length > 1 ? " · one bucket" : ""}
                      </span>
                    </td>
                    <td className="px-3 py-3">
                      <Meter used={usage.used_today} cap={usage.rpd} />
                    </td>
                    <td className="px-3 py-3 tabular-nums text-xs">
                      {formatCount(usage.requests_last_minute)} / {formatCount(usage.rpm)} req
                      <span className="mx-1 text-ink-faint">·</span>
                      {formatTokens(usage.tokens_last_minute)} / {formatTokens(usage.tpm)} tok
                    </td>
                    <td className="px-3 py-3 text-xs text-ink-soft">
                      {usage.cooldown_seconds ? (
                        <span className="rounded-full border border-rust/30 bg-rust/5 px-2 py-0.5 text-[10px] text-rust-deep">
                          {formatWait(usage.cooldown_seconds)}
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Panel>
  );
}

const LEDGER_WINDOWS: Array<{ value: LlmWindow; label: string }> = [
  { value: "minute", label: "Last minute" },
  { value: "hour", label: "Last hour" },
  { value: "day", label: "Today (PT)" },
  { value: "week", label: "Last 7 days" },
];

function LedgerPanel({
  selectedWindow,
  onWindowChange,
}: {
  selectedWindow: LlmWindow;
  onWindowChange: (window: LlmWindow) => void;
}) {
  const ledgerQuery = useLlmLedger(selectedWindow);
  const data: LlmLedger | undefined = ledgerQuery.data;
  const aggregate = data?.aggregate;
  const tpmCaps = [
    ...new Set((data?.buckets ?? []).map((bucket) => bucket.tpm.cap).filter(Boolean)),
  ];
  const tpmEach =
    tpmCaps.length === 1
      ? `${formatTokens(tpmCaps[0])} each`
      : tpmCaps.length
        ? "varies by model"
        : "not reported";
  const windowLabel =
    LEDGER_WINDOWS.find((option) => option.value === data?.window)?.label ?? data?.window ?? "";
  const requestTotal = data?.buckets.reduce((sum, bucket) => sum + bucket.requests, 0) ?? 0;
  const errorRate = requestTotal > 0 ? (100 * (aggregate?.errors ?? 0)) / requestTotal : 0;

  return (
    <div className="mt-6 space-y-5">
      <Panel
        title="Quota ledger"
        description="Live meters and the durable request history, bucketed by project and model."
        actions={
          <label className="flex items-center gap-2 text-xs text-ink-soft">
            Window
            <select
              className="h-8 rounded-md border border-line bg-paper px-2 text-xs text-ink focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
              value={selectedWindow}
              onChange={(event) => onWindowChange(event.target.value as LlmWindow)}
            >
              {LEDGER_WINDOWS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
        }
      >
        {ledgerQuery.isPending ? (
          <Loading label="Loading ledger…" />
        ) : ledgerQuery.isError ? (
          <QueryError error={ledgerQuery.error} onRetry={() => void ledgerQuery.refetch()} />
        ) : !data || !aggregate ? null : (
          <>
            <p className="text-[11px] leading-relaxed text-ink-faint">
              Day {data.day} (Pacific) · {formatCount(aggregate.projects)} project
              {aggregate.projects === 1 ? "" : "s"} · {windowLabel} · refreshed{" "}
              {new Date(ledgerQuery.dataUpdatedAt).toLocaleTimeString()}
            </p>

            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
              <Stat label="Requests" value={formatCount(requestTotal)} note={windowLabel} />
              <Stat
                label="Tokens"
                value={formatTokens(aggregate.total_tokens)}
                note={windowLabel}
              />
              <Stat
                label="Errors"
                value={formatCount(aggregate.errors)}
                note={requestTotal > 0 ? `${errorRate.toFixed(1)}% of requests` : "failed requests"}
              />
              <Stat
                label="RPD today"
                value={`${formatCount(aggregate.rpd.used)} / ${formatCount(aggregate.rpd.cap)}`}
                note={`${aggregate.rpd.note}; resets at midnight PT`}
              />
              <Stat
                label="RPM now"
                value={`${formatCount(aggregate.rpm.used)} / ${formatCount(aggregate.rpm.cap)}`}
                note={aggregate.rpm.note}
              />
              <Stat
                label="TPM / project"
                value={formatTokens(aggregate.tpm.used)}
                note={`used now · ${tpmEach}; never pooled`}
              />
            </div>

            <h3 className="mt-6 text-[11px] font-semibold uppercase tracking-[0.14em] text-rust-deep">
              Quota buckets
            </h3>
            {data.buckets.length === 0 ? (
              <p className="mt-3 text-sm text-ink-faint">
                No quota buckets yet. Add a key to create one.
              </p>
            ) : (
              <div className="mt-3 overflow-x-auto rounded-md border border-line">
                <table className="w-full min-w-[62rem] border-collapse text-left text-sm">
                  <thead className="bg-paper-deep/60 text-[10px] uppercase tracking-[0.12em] text-ink-faint">
                    <tr>
                      <th className="px-3 py-2.5 font-medium">Project</th>
                      <th className="px-3 py-2.5 font-medium">Model</th>
                      <th className="px-3 py-2.5 font-medium">RPM</th>
                      <th className="px-3 py-2.5 font-medium">TPM</th>
                      <th className="px-3 py-2.5 font-medium">RPD</th>
                      <th className="px-3 py-2.5 font-medium">Requests</th>
                      <th className="px-3 py-2.5 font-medium">Tokens</th>
                      <th className="px-3 py-2.5 font-medium">Errors</th>
                      <th className="px-3 py-2.5 font-medium">p95</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {[...data.buckets]
                      .sort(
                        (a, b) =>
                          a.project.localeCompare(b.project) ||
                          a.model.localeCompare(b.model),
                      )
                      .map((bucket) => (
                      <tr key={`${bucket.project}-${bucket.model}`}>
                        <td className="px-3 py-3 font-medium">{bucket.project}</td>
                        <td className="px-3 py-3 text-xs text-ink-soft">
                          <span className="block">{bucket.model}</span>
                          {bucket.tasks.length ? (
                            <span className="block text-[10px] text-ink-faint">
                              {bucket.tasks.join(" · ")}
                            </span>
                          ) : null}
                        </td>
                        <td className="px-3 py-3">
                          <Meter used={bucket.rpm.used} cap={bucket.rpm.cap} />
                        </td>
                        <td className="px-3 py-3">
                          <Meter used={bucket.tpm.used} cap={bucket.tpm.cap} />
                        </td>
                        <td className="px-3 py-3">
                          <Meter used={bucket.rpd.used} cap={bucket.rpd.cap} />
                        </td>
                        <td className="px-3 py-3 tabular-nums text-xs">
                          {formatCount(bucket.requests)}
                        </td>
                        <td className="px-3 py-3 tabular-nums text-xs">
                          {formatTokens(bucket.total_tokens)}
                        </td>
                        <td className="px-3 py-3 tabular-nums text-xs">
                          {formatCount(bucket.errors)}
                        </td>
                        <td className="px-3 py-3 tabular-nums text-xs text-ink-soft">
                          {bucket.p95_latency_ms ? `${formatCount(bucket.p95_latency_ms)} ms` : "—"}
                        </td>
                      </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </Panel>

      <Panel
        title="Recent requests"
        description="The latest 20 provider calls recorded in the durable ledger."
      >
        {ledgerQuery.isPending ? (
          <Loading label="Loading requests…" />
        ) : ledgerQuery.isError ? (
          <QueryError error={ledgerQuery.error} onRetry={() => void ledgerQuery.refetch()} />
        ) : !data?.recent.length ? (
          <p className="text-sm text-ink-faint">No requests logged yet.</p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-line">
            <table className="w-full min-w-[58rem] border-collapse text-left text-sm">
              <thead className="bg-paper-deep/60 text-[10px] uppercase tracking-[0.12em] text-ink-faint">
                <tr>
                  <th className="px-3 py-2.5 font-medium">Time</th>
                  <th className="px-3 py-2.5 font-medium">Project / model</th>
                  <th className="px-3 py-2.5 font-medium">Task</th>
                  <th className="px-3 py-2.5 font-medium">Chapter</th>
                  <th className="px-3 py-2.5 font-medium">Status</th>
                  <th className="px-3 py-2.5 font-medium">Latency</th>
                  <th className="px-3 py-2.5 font-medium">Tokens</th>
                  <th className="px-3 py-2.5 font-medium">Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.recent.slice(0, 20).map((row, index) => (
                  <tr
                    key={`${row.ts}-${row.project}-${row.model}-${row.task}-${row.chapter_serial}-${index}`}
                  >
                    <td className="whitespace-nowrap px-3 py-3 text-xs text-ink-soft">
                      {formatDateTime(row.ts)}
                    </td>
                    <td className="px-3 py-3 text-xs">
                      <span className="font-medium">{row.project}</span>
                      <span className="ml-1 text-ink-faint">· {row.model}</span>
                    </td>
                    <td className="px-3 py-3 text-xs text-ink-soft">{row.task}</td>
                    <td className="px-3 py-3 tabular-nums text-xs text-ink-soft">
                      {row.chapter_serial || "—"}
                    </td>
                    <td className="px-3 py-3">
                      <RequestStatus status={row.status} />
                    </td>
                    <td className="px-3 py-3 tabular-nums text-xs text-ink-soft">
                      {row.latency_ms ? `${formatCount(row.latency_ms)} ms` : "—"}
                    </td>
                    <td
                      className="px-3 py-3 tabular-nums text-xs"
                      title={`reserved ${formatTokens(row.reserved_tokens)}`}
                    >
                      <span className="block">{formatTokens(row.total_tokens)}</span>
                      <span className="block text-[10px] text-ink-faint">
                        in {formatTokens(row.prompt_tokens)} · out {formatTokens(row.output_tokens)}
                      </span>
                    </td>
                    <td
                      className="max-w-40 truncate px-3 py-3 text-xs text-rust-deep"
                      title={row.error_class || undefined}
                    >
                      {row.error_class || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}

function ModelsPanel() {
  const modelsQuery = useLlmModels();
  const data = modelsQuery.data;
  const translateModel = data?.selected.translate || data?.defaults.translate || "—";
  const summaryModel = data?.selected.summary || data?.defaults.summary || "—";

  return (
    <Panel
      title="Model catalog"
      description="Model ids, safe limits, and the model each task uses. Safe limits are per Google Cloud project; TPM is never pooled."
    >
      {modelsQuery.isPending ? (
        <Loading label="Loading models…" />
      ) : modelsQuery.isError ? (
        <QueryError error={modelsQuery.error} onRetry={() => void modelsQuery.refetch()} />
      ) : !data ? null : (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            {[
              { label: "Translate model", value: translateModel, note: "default for translation" },
              { label: "Summary model", value: summaryModel, note: "default for summaries" },
            ].map((item) => (
              <div
                key={item.label}
                className="rounded-md border border-line bg-paper px-4 py-3"
              >
                <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
                  {item.label}
                </p>
                <p className="mt-1 break-words font-mono text-sm font-medium text-ink">
                  {item.value}
                </p>
                <p className="mt-1 text-[11px] leading-relaxed text-ink-faint">{item.note}</p>
              </div>
            ))}
          </div>

          {data.models.length === 0 ? (
            <p className="mt-4 text-sm text-ink-faint">No models are configured.</p>
          ) : (
            <div className="mt-4 overflow-x-auto rounded-md border border-line">
              <table className="w-full min-w-[54rem] border-collapse text-left text-sm">
                <thead className="bg-paper-deep/60 text-[10px] uppercase tracking-[0.12em] text-ink-faint">
                  <tr>
                    <th className="px-3 py-2.5 font-medium">Model</th>
                    <th className="px-3 py-2.5 font-medium">Default task</th>
                    <th className="px-3 py-2.5 font-medium">RPM</th>
                    <th className="px-3 py-2.5 font-medium">TPM</th>
                    <th className="px-3 py-2.5 font-medium">RPD</th>
                    <th className="px-3 py-2.5 font-medium">Context</th>
                    <th className="px-3 py-2.5 font-medium">Max output</th>
                    <th className="px-3 py-2.5 font-medium">Thinking</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {data.models.map((model) => (
                    <tr key={model.id}>
                      <td className="px-3 py-3">
                        <span className="block font-medium">{model.label}</span>
                        <span className="block font-mono text-[11px] text-ink-faint">
                          {model.id}
                        </span>
                      </td>
                      <td className="px-3 py-3 text-xs text-ink-soft">
                        {model.default_for.length
                          ? model.default_for
                              .map((task) => task.charAt(0).toUpperCase() + task.slice(1))
                              .join(", ")
                          : "—"}
                      </td>
                      <td className="px-3 py-3 tabular-nums text-xs">
                        {formatCount(model.safe.rpm)}
                      </td>
                      <td className="px-3 py-3 tabular-nums text-xs">
                        {formatTokens(model.safe.tpm)}
                      </td>
                      <td className="px-3 py-3 tabular-nums text-xs">
                        {formatCount(model.safe.rpd)}
                      </td>
                      <td className="px-3 py-3 tabular-nums text-xs">
                        {formatTokens(model.context)}
                      </td>
                      <td className="px-3 py-3 tabular-nums text-xs">
                        {formatTokens(model.max_output)}
                      </td>
                      <td className="px-3 py-3 text-xs text-ink-soft">
                        {model.thinking
                          ? model.thinking_budget_zero
                            ? "Yes · zero budget"
                            : "Yes"
                          : "No"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </Panel>
  );
}

type LlmTab = "usage" | "models" | "ledger" | "calculator";

function LlmPageContent() {
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get("tab");
  const tab: LlmTab =
    tabParam === "models" || tabParam === "ledger" || tabParam === "calculator"
      ? tabParam
      : "usage";
  const [ledgerWindow, setLedgerWindow] = useState<LlmWindow>("day");
  const keysQuery = useLlmKeys();
  const poolQuery = useLlmPool();
  const provider = keysQuery.data?.provider;
  const poolKeys = poolQuery.data?.units.flatMap((unit) => unit.keys) ?? [];
  const usableKeys = poolKeys.filter((key) => !key.disabled).length;
  const disabledKeyNames = new Set(
    poolKeys.filter((key) => key.disabled).map((key) => key.name),
  );
  const pausedKeyNames = new Map(
    poolKeys
      .filter((key) => key.disabled_until)
      .map((key) => [
        key.name,
        { until: key.disabled_until ?? "", note: key.note ?? "" },
      ] as const),
  );
  const keySummary = keysQuery.isError
    ? "Key pool unavailable"
    : keysQuery.data
      ? `${formatCount(keysQuery.data.keys.length)} keys${
          poolQuery.data ? ` · ${formatCount(usableKeys)} usable` : ""
        } · ${formatCount(Object.keys(keysQuery.data.projects).length)} projects`
      : "Loading key pool";

  function selectTab(next: LlmTab) {
    const params = new URLSearchParams(searchParams);
    if (next === "usage") params.delete("tab");
    else params.set("tab", next);
    setSearchParams(params, { replace: true });
  }

  return (
    <div className="mx-auto max-w-7xl">
      <header className="flex flex-wrap items-end justify-between gap-5">
        <div>
          <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-rust">
            Administration
          </p>
          <h1 className="mt-3 font-serif text-4xl leading-tight tracking-tight">LLM</h1>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-soft">
            API keys, project capacity, the durable request ledger and token planning for
            translation, summaries and audio.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ProviderBadge provider={provider} />
        </div>
      </header>

      <div
        role="tablist"
        aria-label="LLM views"
        className="mt-6 flex flex-wrap items-center gap-2 border-b border-line pb-3"
      >
        <button
          type="button"
          role="tab"
          aria-selected={tab === "usage"}
          onClick={() => selectTab("usage")}
          className={`inline-flex h-9 items-center gap-2 rounded-md px-3 text-sm transition-colors ${
            tab === "usage"
              ? "bg-ink text-paper-soft"
              : "text-ink-soft hover:bg-paper-deep hover:text-ink"
          }`}
        >
          <KeyRound className="size-3.5" aria-hidden="true" />
          Usage
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "models"}
          onClick={() => selectTab("models")}
          className={`inline-flex h-9 items-center gap-2 rounded-md px-3 text-sm transition-colors ${
            tab === "models"
              ? "bg-ink text-paper-soft"
              : "text-ink-soft hover:bg-paper-deep hover:text-ink"
          }`}
        >
          <Boxes className="size-3.5" aria-hidden="true" />
          Models
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "ledger"}
          onClick={() => selectTab("ledger")}
          className={`inline-flex h-9 items-center gap-2 rounded-md px-3 text-sm transition-colors ${
            tab === "ledger"
              ? "bg-ink text-paper-soft"
              : "text-ink-soft hover:bg-paper-deep hover:text-ink"
          }`}
        >
          <Gauge className="size-3.5" aria-hidden="true" />
          Ledger
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "calculator"}
          onClick={() => selectTab("calculator")}
          className={`inline-flex h-9 items-center gap-2 rounded-md px-3 text-sm transition-colors ${
            tab === "calculator"
              ? "bg-ink text-paper-soft"
              : "text-ink-soft hover:bg-paper-deep hover:text-ink"
          }`}
        >
          <Calculator className="size-3.5" aria-hidden="true" />
          Calculator
        </button>
        <span className="ml-auto text-[11px] text-ink-faint">{keySummary}</span>
      </div>

      {provider === "fake" ? (
        <div className="mt-4">
          <NoticeLine
            notice={{
              tone: "warning",
              text: "Fake provider: key and quota checks are bypassed.",
            }}
          />
        </div>
      ) : null}

      {tab === "usage" ? (
        <div role="tabpanel" aria-label="Usage" className="mt-6 space-y-5">
          <KeysPanel
            keysQuery={keysQuery}
            disabledKeys={disabledKeyNames}
            pausedKeys={pausedKeyNames}
          />
          <CapacityPanel />
          <ThreadsPanel />
          <PoolPanel />
        </div>
      ) : tab === "models" ? (
        <div role="tabpanel" aria-label="Models" className="mt-6">
          <ModelsPanel />
        </div>
      ) : tab === "ledger" ? (
        <div role="tabpanel" aria-label="Ledger">
          <LedgerPanel selectedWindow={ledgerWindow} onWindowChange={setLedgerWindow} />
        </div>
      ) : (
        <div role="tabpanel" aria-label="Calculator" className="mt-6">
          <TokenCalculator />
        </div>
      )}
    </div>
  );
}

export function LlmPage() {
  return (
    <AdminGate>
      <LlmPageContent />
    </AdminGate>
  );
}
