import { Download, FileSpreadsheet, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import type { GlossaryImportResult, GlossarySnapshot } from "@/api/novelWorkspace";
import { useExportGlossary, useImportGlossary, useMergeGlossary } from "@/api/novelWorkspace";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";
import { languageLabel } from "@/lib/languages";

const COLUMNS =
  "zh, en, type, subtype, render, gender, aliases, status, notes, pinyin_override, " +
  "merged_into, locked, freebuff_verdict, freebuff_reason, confidence, pinyin, freq, " +
  "first_serial, last_serial";

export function GlossaryDataPanel({
  novelId,
  language,
  snapshot,
  onImported,
}: {
  novelId: string;
  language: string;
  snapshot: GlossarySnapshot | undefined;
  onImported: () => void;
}) {
  const exportGlossary = useExportGlossary(novelId);
  const importGlossary = useImportGlossary(novelId);
  const mergeGlossary = useMergeGlossary(novelId);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<GlossaryImportResult | null>(null);
  const [mergeSource, setMergeSource] = useState("");
  const [mergeTarget, setMergeTarget] = useState("");
  const [mergeOpen, setMergeOpen] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const revision = snapshot?.revision ?? 0;
  const terms = snapshot?.terms ?? {};
  const liveTerms = Object.keys(terms).sort((left, right) => left.localeCompare(right));
  const canMerge =
    Boolean(terms[mergeSource]) && Boolean(terms[mergeTarget]) && mergeSource !== mergeTarget;

  function exportCsv() {
    exportGlossary.mutate(
      { language },
      {
        onSuccess: () => toast.success("Glossary exported"),
        onError: (cause) => toast.error(errorText(cause, "Could not export the glossary")),
      },
    );
  }

  async function importCsv() {
    if (!file) return;
    const csv = await file.text();
    importGlossary.mutate(
      { language, csv, revision },
      {
        onSuccess: (data) => {
          setResult(data);
          setFile(null);
          if (fileInput.current) fileInput.current.value = "";
          onImported();
          toast.success(
            `Imported: ${formatCount(data.added)} added, ${formatCount(
              data.updated,
            )} updated, ${formatCount(data.unchanged)} unchanged` +
              (data.review_updated ? `, ${formatCount(data.review_updated)} review rows` : ""),
          );
        },
        onError: (cause) => toast.error(errorText(cause, "Could not import the glossary")),
      },
    );
  }

  function runMerge() {
    mergeGlossary.mutate(
      { language, source: mergeSource, target: mergeTarget, revision },
      {
        onSuccess: (entry) => {
          setMergeOpen(false);
          setMergeSource("");
          setMergeTarget("");
          onImported();
          toast.success(`Merged into ${mergeTarget}`, {
            description:
              entry.usage_moved > 0
                ? `${formatCount(entry.usage_moved)} saved ${
                    entry.usage_moved === 1 ? "translation" : "translations"
                  } now point at the surviving term.`
                : undefined,
          });
        },
        onError: (cause) => {
          setMergeOpen(false);
          toast.error(errorText(cause, "Could not merge the glossary terms"));
        },
      },
    );
  }

  const busy = exportGlossary.isPending || importGlossary.isPending || mergeGlossary.isPending;

  return (
    <div role="tabpanel" aria-label="Data" className="mt-5">
      <section className="rounded-lg border border-line bg-paper-soft/60 p-5">
        <div>
          <h2 className="font-serif text-2xl tracking-tight">CSV data</h2>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-soft">
            Export the glossary for review in a spreadsheet, then import it back. The file uses
            UTF-8 with a byte-order mark, LF line endings, and one row per term.
          </p>
        </div>

        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          <section className="rounded-md border border-line/70 bg-paper-soft/50 p-4">
            <h3 className="flex items-center gap-2 text-sm font-medium text-ink">
              <Download className="size-4 text-ink-faint" aria-hidden="true" />
              Export
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-ink-soft">
              One row for every saved term in {languageLabel(language)}, plus the rejected terms.
              Pinyin-override, merge, lock, freebuff verdict, freebuff reason, confidence and
              build statistics are included.
            </p>
            <Button
              variant="quiet"
              className="mt-3 h-9 text-xs"
              onClick={exportCsv}
              disabled={busy || !snapshot}
            >
              {exportGlossary.isPending ? (
                <Spinner className="size-3" />
              ) : (
                <Download className="size-3.5" aria-hidden="true" />
              )}
              Download CSV
            </Button>
          </section>

          <section className="rounded-md border border-line/70 bg-paper-soft/50 p-4">
            <h3 className="flex items-center gap-2 text-sm font-medium text-ink">
              <Upload className="size-4 text-ink-faint" aria-hidden="true" />
              Import
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-ink-soft">
              Columns are read by name, so order and extra columns do not matter. Locked terms are
              skipped. A rejected row needs <code>status=rejected</code> and an empty{" "}
              <code>en</code>. The <code>source</code> and <code>translation</code> headers are
              accepted in place of <code>zh</code> and <code>en</code>, so a review file loads
              directly. A row whose term is not saved becomes a new term. Other reviewers'
              columns, such as <code>claude_verdict</code>, are ignored and are not written back
              by export.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <input
                ref={fileInput}
                type="file"
                accept=".csv,text/csv"
                className="sr-only"
                aria-label="Glossary CSV file"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
              <Button
                variant="quiet"
                className="h-9 text-xs"
                onClick={() => fileInput.current?.click()}
                disabled={busy || !snapshot}
              >
                <FileSpreadsheet className="size-3.5" aria-hidden="true" />
                Choose CSV
              </Button>
              {file ? (
                <span className="max-w-56 truncate text-xs text-ink-soft" title={file.name}>
                  {file.name}
                </span>
              ) : null}
              <Button
                className="h-9 text-xs"
                onClick={() => void importCsv()}
                disabled={busy || !file || !snapshot}
              >
                {importGlossary.isPending ? (
                  <Spinner className="size-3" />
                ) : (
                  <Upload className="size-3.5" aria-hidden="true" />
                )}
                Import CSV
              </Button>
            </div>
            <p className="mt-2 text-[11px] text-ink-faint">
              Import checks revision {formatCount(revision)} first. A stale revision stops the
              import.
            </p>
          </section>
        </div>

        <section className="mt-4 rounded-md border border-line/70 bg-paper-soft/50 p-4">
          <h3 className="text-sm font-medium text-ink">Manual merge</h3>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-soft">
            Join one term into another. The dropped term becomes an alias of the survivor and goes
            to Rejected. The survivor takes any missing detail. Saved chapter usage moves only when
            both renderings match; other chapters stay stale. A lock does not block a manual merge.
          </p>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <label className="block text-xs text-ink-soft">
              <span className="mb-1 block font-medium">Term to drop</span>
              <input
                list="glossary-merge-terms"
                value={mergeSource}
                onChange={(event) => setMergeSource(event.target.value)}
                placeholder="Source term"
                className="h-10 w-full rounded-md border border-line bg-paper-soft px-3 text-sm text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
              />
              {mergeSource && !terms[mergeSource] ? (
                <span className="mt-1 block text-[11px] text-rust-deep">This term is not saved.</span>
              ) : null}
            </label>
            <label className="block text-xs text-ink-soft">
              <span className="mb-1 block font-medium">Surviving term</span>
              <input
                list="glossary-merge-terms"
                value={mergeTarget}
                onChange={(event) => setMergeTarget(event.target.value)}
                placeholder="Source term"
                className="h-10 w-full rounded-md border border-line bg-paper-soft px-3 text-sm text-ink placeholder:text-ink-faint focus:border-rust focus:outline-none focus:ring-2 focus:ring-rust/20"
              />
              {mergeTarget && !terms[mergeTarget] ? (
                <span className="mt-1 block text-[11px] text-rust-deep">This term is not saved.</span>
              ) : null}
            </label>
          </div>
          <datalist id="glossary-merge-terms">
            {liveTerms.map((term) => (
              <option key={term} value={term} />
            ))}
          </datalist>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button
              variant="quiet"
              className="h-9 text-xs"
              onClick={() => setMergeOpen(true)}
              disabled={!canMerge || busy || !snapshot}
            >
              {mergeGlossary.isPending ? <Spinner className="size-3" /> : null}
              Merge terms
            </Button>
            <span className="text-[11px] text-ink-faint">
              Import and merge check revision {formatCount(revision)} first.
            </span>
          </div>
        </section>

        <div className="mt-4 rounded-md border border-line/70 bg-paper px-4 py-3">
          <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
            Columns
          </p>
          <p className="mt-1 break-words font-mono text-[11px] leading-relaxed text-ink-soft">
            {COLUMNS}
          </p>
          <p className="mt-2 text-xs leading-relaxed text-ink-soft">
            Separate aliases with <code>|</code>. The last row for a duplicate source term wins.
          </p>
          <p className="mt-2 text-xs leading-relaxed text-ink-soft">
            <code>freebuff_verdict</code> and <code>freebuff_reason</code> are this app's review.
            Import writes them, and a blank verdict clears the review of that term. The old
            <code>call</code> and <code>reason</code> headers still load.
          </p>
          <p className="mt-2 text-xs leading-relaxed text-ink-soft">
            The last five columns are report-only. Import ignores them because a CSV cannot set
            frequency or chapter numbers; those come from the mined chapter text.
          </p>
        </div>

        {result ? (
          <div className="mt-4 rounded-md border border-line/70 bg-paper-soft/50 p-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-7">
              {(
                [
                  ["Added", result.added],
                  ["Updated", result.updated],
                  ["Unchanged", result.unchanged],
                  ["Skipped locked", result.skipped_locked],
                  ["Rejected", result.rejected],
                  ["Review rows", result.review_updated],
                  ["Warnings", result.warnings.length],
                ] as const
              ).map(([label, value]) => (
                <div key={label}>
                  <p className="text-[10px] font-medium uppercase tracking-[0.14em] text-ink-faint">
                    {label}
                  </p>
                  <p className="mt-1 font-serif text-xl">{formatCount(value)}</p>
                </div>
              ))}
            </div>
            {result.warnings.length > 0 ? (
              <ul className="mt-3 space-y-1 border-t border-line/70 pt-3">
                {result.warnings.map((warning) => (
                  <li key={warning} className="text-xs leading-relaxed text-ink-soft">
                    {warning}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </section>

      <ConfirmDialog
        open={mergeOpen}
        title="Merge glossary terms?"
        message={`Drop “${mergeSource}” and keep “${mergeTarget}”. “${mergeSource}” becomes an alias of the survivor and goes to Rejected. Chapter usage moves only when the renderings match; other chapters stay stale. This changes the live glossary.`}
        confirmLabel="Merge terms"
        pending={mergeGlossary.isPending}
        onConfirm={runMerge}
        onClose={() => setMergeOpen(false)}
      />
    </div>
  );
}
