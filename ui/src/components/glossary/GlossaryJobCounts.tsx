import type { Job } from "@/api/jobs";
import { formatCount } from "@/lib/format";

const COUNTS = [
  { key: "glossary_added", label: "Added" },
  { key: "glossary_remaining", label: "Remaining" },
  { key: "glossary_selected", label: "Selected" },
  { key: "glossary_rejected", label: "Rejected" },
  { key: "glossary_error_count", label: "Errors" },
  { key: "glossary_note_count", label: "Notes" },
] as const;

function numberExtra(job: Job, key: string): number | null {
  const value = job.extra?.[key];
  return typeof value === "number" ? value : null;
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function MessageList({ label, messages }: { label: string; messages: string[] }) {
  if (!messages.length) return null;
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-[11px] text-ink-faint">
        {label} ({messages.length} shown)
      </summary>
      <ul className="mt-1.5 space-y-1">
        {messages.map((message, index) => (
          <li
            key={`${index}-${message}`}
            className="break-words text-[11px] leading-relaxed text-ink-soft"
          >
            {message}
          </li>
        ))}
      </ul>
    </details>
  );
}

/**
 * The build counts written to a glossary job. Shown on the Build tab and on the
 * job page, so a finished run says what it added and what it left behind.
 * Errors are refused rows. Notes are harmless normalizations, such as a cleared
 * gender or a duplicate English rendering.
 */
export function GlossaryJobCounts({ job, className = "" }: { job: Job; className?: string }) {
  if (job.type !== 90) return null;
  const errors = stringList(job.extra?.glossary_errors);
  const notes = stringList(job.extra?.glossary_notes);
  // A run from before the split stored notes and refused rows in one list. Its
  // count cannot be split now, so do not label the mixed count as errors.
  const legacy = numberExtra(job, "glossary_note_count") === null && errors.length > 0;
  const counts = COUNTS.flatMap(({ key, label }) => {
    const value = numberExtra(job, key);
    if (value === null) return [];
    return [{ key, label: key === "glossary_error_count" && legacy ? "Messages" : label, value }];
  });
  if (!counts.length) return null;

  return (
    <div className={`rounded-md border border-line/70 bg-paper px-3 py-2.5 ${className}`}>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
        {counts.map((count) => (
          <div key={count.key}>
            <p className="text-[10px] uppercase tracking-[0.14em] text-ink-faint">{count.label}</p>
            <p className="mt-0.5 font-serif text-lg leading-none">{formatCount(count.value)}</p>
          </div>
        ))}
      </div>
      <MessageList label={legacy ? "Validator messages" : "Errors"} messages={errors} />
      <MessageList label="Notes" messages={notes} />
      {legacy ? (
        <p className="mt-2 text-[11px] leading-relaxed text-ink-faint">
          This older run stored harmless notes and refused rows in one list, so the count cannot be
          split. A new run reports them separately.
        </p>
      ) : null}
    </div>
  );
}
