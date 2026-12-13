import { ArrowLeft, Check, Copy } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";

import { sourcePath, useSource, useSourceCode } from "@/api/sources";
import { SourceStatusBadge } from "@/components/sources/SourceStatusBadge";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";
import { languageLabel } from "@/lib/languages";

export function SourceCodePage() {
  const { domain = "" } = useParams<{ domain: string }>();
  const sourceQuery = useSource(domain);
  const codeQuery = useSourceCode(domain);
  const source = sourceQuery.data;
  const code = codeQuery.data ?? "";
  const lines = code ? code.split(/\r?\n/) : [];
  const lineNumberWidth = Math.max(2, String(lines.length).length);

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(code);
      toast.success("Crawler source copied");
    } catch {
      toast.error("Could not copy the source to the clipboard");
    }
  }

  return (
    <div className="mx-auto max-w-7xl">
      <Link
        to={sourcePath(domain)}
        className="inline-flex items-center gap-1.5 text-xs text-ink-soft transition-colors hover:text-ink"
      >
        <ArrowLeft className="size-3.5" aria-hidden="true" />
        Back to {domain}
      </Link>

      <header className="mt-4 flex flex-wrap items-end justify-between gap-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            {source ? <SourceStatusBadge disabled={source.is_disabled} /> : null}
            <span className="text-[11px] text-ink-faint">
              {source ? languageLabel(source.language) : "Python source"}
            </span>
          </div>
          <h1 className="mt-3 break-words font-serif text-4xl leading-tight tracking-tight">
            {domain}
            <span className="ml-2 text-ink-faint">/ crawler</span>
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-soft">
            Read-only in the workbench. The crawler is loaded from this server.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="quiet"
            className="h-9 text-xs"
            onClick={copyCode}
            disabled={!code}
          >
            <Copy className="size-3.5" aria-hidden="true" />
            Copy
          </Button>
        </div>
      </header>

      <div className="mt-6 flex items-center justify-end border-y border-line py-3 text-[11px] text-ink-faint">
        <span>
          {codeQuery.isSuccess
            ? `${formatCount(lines.length)} lines`
            : "source file"}
        </span>
      </div>

      {codeQuery.isError ? (
        <div className="mt-5 rounded-lg border border-rust/30 bg-rust/5 p-5">
          <h2 className="font-serif text-xl">Could not load the crawler</h2>
          <p className="mt-2 text-sm text-rust-deep">
            {errorText(codeQuery.error, "The source file could not be read.")}
          </p>
          <Button variant="quiet" className="mt-4 h-8 text-xs" onClick={() => codeQuery.refetch()}>
            Try again
          </Button>
        </div>
      ) : codeQuery.isPending ? (
        <div className="mt-5 flex items-center gap-2 py-10 text-sm text-ink-soft">
          <Spinner className="text-rust" />
          Loading the crawler source…
        </div>
      ) : (
        <div className="mt-5 overflow-hidden rounded-lg border border-line bg-[#1e1b18]">
          <div className="flex items-center justify-between gap-3 border-b border-white/10 px-4 py-2 text-[10px] uppercase tracking-[0.16em] text-white/45">
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-[#d97757]" aria-hidden="true" />
              <span className="size-2 rounded-full bg-[#c4a45a]" aria-hidden="true" />
              <span className="size-2 rounded-full bg-[#7c8f70]" aria-hidden="true" />
              <span className="ml-1">read-only</span>
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Check className="size-3" aria-hidden="true" />
              loaded from disk
            </span>
          </div>
          <div className="max-h-[calc(100dvh-18rem)] overflow-auto">
            <div className="flex min-w-full">
              <pre
                aria-hidden="true"
                className="select-none border-r border-white/10 px-3 py-4 text-right font-mono text-[12px] leading-5 text-white/25"
                style={{ minWidth: `${lineNumberWidth + 1.5}ch` }}
              >
                {lines.map((_, index) => `${index + 1}\n`).join("")}
              </pre>
              <pre
                tabIndex={0}
                aria-label={`${domain} crawler source code`}
                className="min-w-full flex-1 overflow-visible px-4 py-4 font-mono text-[12px] leading-5 text-[#e9e2d6] outline-none focus-visible:ring-2 focus-visible:ring-rust/60"
              >
                <code>{code}</code>
              </pre>
            </div>
          </div>
        </div>
      )}

      <p className="mt-4 text-[11px] text-ink-faint">
        Reading a source does not edit it. This view is read-only.
      </p>
    </div>
  );
}
