import { Archive, ChevronDown, Download } from "lucide-react";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { toast } from "sonner";

import type { Job } from "@/api/jobs";
import { useCreateExportJob, type ExportContent } from "@/api/jobs";
import { useNovels } from "@/api/novels";
import {
  useNovelCoverage,
  useNovelLanguages,
  useNovelToc,
} from "@/api/novelWorkspace";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Select } from "@/components/ui/Select";
import { Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { languageLabel } from "@/lib/languages";

const FILE_TYPES: Array<{ value: ExportContent; label: string; hint: string }> = [
  { value: "original", label: "Original text", hint: "Stored chapter text" },
  { value: "translation", label: "Translation", hint: "Target-language text" },
  { value: "summaries", label: "Summaries", hint: "By configured profile" },
  { value: "audio", label: "Narration MP3", hint: "Stored audio files" },
  { value: "captions", label: "SRT captions", hint: "Stored subtitle files" },
  { value: "artifacts", label: "Built artifacts", hint: "EPUB, TXT and JSON" },
];

export type ExportBuilderProps = {
  /** Preselected on the Novel page; omit to show the global picker. */
  novelId?: string;
  novelTitle?: string;
  initialRanges?: string;
  className?: string;
  /** Render the builder as a collapsed header that opens on click. */
  collapsible?: boolean;
  onQueued?: (job: Job) => void;
};

export function ExportBuilder({
  novelId,
  novelTitle,
  initialRanges,
  className,
  collapsible = false,
  onQueued,
}: ExportBuilderProps) {
  const novelsQuery = useNovels({ limit: 100, sort: "title_asc" }, !novelId);
  const [selectedNovelId, setSelectedNovelId] = useState(novelId ?? "");
  const [ranges, setRanges] = useState(initialRanges ?? "");
  const [contents, setContents] = useState<ExportContent[]>(["original"]);
  const [summaryProfiles, setSummaryProfiles] = useState<string[]>([]);
  const [language, setLanguage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(!collapsible);
  const formId = useId();
  const initializedProfiles = useRef("");

  useEffect(() => {
    if (novelId) {
      setSelectedNovelId(novelId);
      return;
    }
    if (!selectedNovelId && novelsQuery.data?.items[0]?.id) {
      setSelectedNovelId(novelsQuery.data.items[0].id);
    }
  }, [novelId, novelsQuery.data, selectedNovelId]);

  useEffect(() => {
    if (initialRanges) setRanges(initialRanges);
  }, [initialRanges]);

  const selectedNovel = novelId
    ? { id: novelId, title: novelTitle ?? "This novel" }
    : novelsQuery.data?.items.find((novel) => novel.id === selectedNovelId);
  const activeNovelId = selectedNovel?.id ?? "";

  const tocQuery = useNovelToc(activeNovelId || undefined, null);
  const languagesQuery = useNovelLanguages(activeNovelId || undefined);
  const coverageQuery = useNovelCoverage(activeNovelId || undefined, language || null);
  const targetLanguage = language || coverageQuery.data?.language || "en";
  const profileOptions = coverageQuery.data?.profiles ?? [];
  const languageOptions = Array.from(
    new Set([...(languagesQuery.data ?? []), targetLanguage, "en"]),
  )
    .filter(Boolean)
    .sort();

  const profileKey = `${activeNovelId}:${targetLanguage}:${profileOptions.join(",")}`;
  useEffect(() => {
    if (!profileOptions.length) return;
    if (initializedProfiles.current === profileKey) return;
    initializedProfiles.current = profileKey;
    setSummaryProfiles(profileOptions);
  }, [profileKey, profileOptions]);

  const createExport = useCreateExportJob();
  const submitting = createExport.isPending;
  const summariesSelected = contents.includes("summaries");

  function toggleContent(value: ExportContent) {
    setContents((current) =>
      current.includes(value) ? current.filter((item) => item !== value) : [...current, value],
    );
    setError(null);
  }

  function toggleProfile(profile: string) {
    setSummaryProfiles((current) =>
      current.includes(profile)
        ? current.filter((item) => item !== profile)
        : [...current, profile],
    );
    setError(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!activeNovelId) {
      setError("Pick a novel first.");
      return;
    }
    if (!ranges.trim()) {
      setError("Enter chapter ranges, for example 1-50, 75, 80-90.");
      return;
    }
    if (!contents.length) {
      setError("Select at least one file type.");
      return;
    }
    if (summariesSelected && !summaryProfiles.length) {
      setError("Select at least one summary profile.");
      return;
    }

    try {
      const job = await createExport.mutateAsync({
        novelId: activeNovelId,
        ranges: ranges.trim(),
        contents,
        summaryProfiles: summariesSelected ? summaryProfiles : [],
        language: targetLanguage,
      });
      toast.success("Export queued", {
        description: `${job.job_title ?? "The zip"} is building in the background.`,
      });
      if (onQueued) onQueued(job);
    } catch (cause) {
      setError(errorText(cause, "Could not queue the export."));
    }
  }

  const tocCount = tocQuery.data?.chapters.length ?? 0;

  return (
    <section
      className={cn(
        "rounded-lg border border-line bg-paper-soft/75 p-5 md:p-6",
        className,
      )}
    >
      <div
        className={cn(
          "flex flex-wrap items-start justify-between gap-3",
          collapsible &&
            "cursor-pointer select-none rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rust/40",
        )}
        role={collapsible ? "button" : undefined}
        tabIndex={collapsible ? 0 : undefined}
        aria-expanded={collapsible ? open : undefined}
        aria-controls={collapsible ? formId : undefined}
        onClick={collapsible ? () => setOpen((value) => !value) : undefined}
        onKeyDown={
          collapsible
            ? (event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  setOpen((value) => !value);
                }
              }
            : undefined
        }
      >
        <div>
          <p className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.18em] text-rust">
            <Archive className="size-3.5" aria-hidden="true" />
            Export builder
          </p>
          <h2 className="mt-2 font-serif text-2xl tracking-tight">Take a range with you</h2>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-soft">
            Choose chapter ranges and the files to include. The zip is built as a background job,
            then downloads with the same token-gated link as other artifacts.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {tocQuery.data ? (
            <span className="text-[11px] text-ink-faint">
              {tocCount.toLocaleString()} chapters in the TOC
              {tocCount > 0
                ? ` · ${tocQuery.data.chapters[0].serial}–${tocQuery.data.chapters[tocCount - 1].serial}`
                : ""}
            </span>
          ) : null}
          {collapsible ? (
            <span className="inline-flex items-center gap-1 text-[11px] text-ink-soft">
              {open ? "Hide" : "Show"}
              <ChevronDown
                className={cn("size-4 transition-transform", open && "rotate-180")}
                aria-hidden="true"
              />
            </span>
          ) : null}
        </div>
      </div>

      {open ? (
        <form id={formId} className="mt-5 space-y-5" onSubmit={handleSubmit}>
        <div className="grid gap-4 md:grid-cols-2">
          {novelId ? null : (
            <Select
              label="Novel"
              value={selectedNovelId}
              onChange={(event) => {
                setSelectedNovelId(event.target.value);
                setError(null);
              }}
              disabled={novelsQuery.isPending}
            >
              <option value="">
                {novelsQuery.isPending ? "Loading novels…" : "Pick a novel"}
              </option>
              {novelsQuery.data?.items.map((novel) => (
                <option key={novel.id} value={novel.id ?? ""}>
                  {novel.title}
                </option>
              ))}
            </Select>
          )}

          <Input
            label="Chapter ranges"
            value={ranges}
            onChange={(event) => {
              setRanges(event.target.value);
              setError(null);
            }}
            placeholder="1-50, 75, 80-90"
            autoComplete="off"
            spellCheck={false}
          />
          <p className="text-[11px] leading-relaxed text-ink-faint md:col-span-2">
            Ranges are chapter serials from the table of contents; commas separate ranges.
          </p>

          <Select
            label="Target language"
            value={targetLanguage}
            onChange={(event) => setLanguage(event.target.value)}
          >
            {languageOptions.map((code) => (
              <option key={code} value={code}>
                {languageLabel(code)}
              </option>
            ))}
          </Select>
        </div>

        <fieldset>
          <legend className="text-xs font-medium text-ink">File types</legend>
          <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {FILE_TYPES.map((item) => {
              const checked = contents.includes(item.value);
              return (
                <label
                  key={item.value}
                  className={cn(
                    "flex cursor-pointer items-start gap-2.5 rounded-md border px-3 py-2.5 transition-colors",
                    checked
                      ? "border-rust/35 bg-rust/5"
                      : "border-line bg-paper hover:border-ink/25",
                  )}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleContent(item.value)}
                    className="mt-0.5 size-4 shrink-0 accent-rust"
                  />
                  <span className="min-w-0">
                    <span className="block text-xs font-medium text-ink">{item.label}</span>
                    <span className="mt-0.5 block text-[10px] leading-relaxed text-ink-faint">
                      {item.hint}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>

        {summariesSelected ? (
          <fieldset>
            <legend className="text-xs font-medium text-ink">Summary profiles</legend>
            {coverageQuery.isPending ? (
              <p className="mt-2 flex items-center gap-2 text-xs text-ink-soft">
                <Spinner className="size-3.5 text-rust" />
                Loading profiles…
              </p>
            ) : profileOptions.length === 0 ? (
              <p className="mt-2 text-xs text-rust-deep">
                No summary profiles are configured. Add one in Settings or clear the summaries
                file type.
              </p>
            ) : (
              <div className="mt-2 flex flex-wrap gap-2">
                {profileOptions.map((profile) => {
                  const checked = summaryProfiles.includes(profile);
                  return (
                    <label
                      key={profile}
                      className={cn(
                        "flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1.5 text-xs transition-colors",
                        checked
                          ? "border-ink bg-ink text-paper-soft"
                          : "border-line bg-paper text-ink-soft hover:border-ink/30",
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleProfile(profile)}
                        className="size-3.5 accent-rust"
                      />
                      {profile}
                    </label>
                  );
                })}
              </div>
            )}
          </fieldset>
        ) : null}

        <div className="flex flex-wrap items-center gap-3 border-t border-line/80 pt-4">
          <Button type="submit" disabled={submitting || !activeNovelId}>
            {submitting ? <Spinner /> : <Download className="size-4" aria-hidden="true" />}
            {submitting ? "Queueing…" : "Build zip"}
          </Button>
          <span className="text-[11px] text-ink-faint">
            Output includes manifest.json and README.txt. Large exports pause at the 2 GiB cap.
          </span>
        </div>

        {error ? (
          <p
            role="alert"
            className="rounded-md border border-rust/30 bg-rust/5 px-3 py-2 text-xs text-rust-deep"
          >
            {error}
          </p>
        ) : null}
        </form>
      ) : null}
    </section>
  );
}
