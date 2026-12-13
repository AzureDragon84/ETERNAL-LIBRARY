import { languageLabel } from "@/lib/languages";

type SummaryWithSource = {
  language: string;
  extra?: {
    source_language?: string;
    translated?: boolean;
  } | null;
};

/** Mark a summary made from the original text instead of a translation. */
export function SummarySourceBadge({ summary }: { summary: SummaryWithSource }) {
  const source = summary.extra?.source_language;
  if (summary.extra?.translated !== false || !source) return null;
  if (source.split("-")[0].toLowerCase() === summary.language.split("-")[0].toLowerCase()) {
    return null;
  }
  return (
    <span className="rounded-full border border-line bg-paper px-2 py-0.5 text-[10px] text-ink-soft">
      from {languageLabel(source)} source
    </span>
  );
}
