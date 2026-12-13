import { useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Headphones,
  List,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRight,
  PanelRightClose,
  PanelRightOpen,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";

import { useMarkChapterRead } from "@/api/history";
import { jobKeys, useJobs, useJob, useReplayJob, type Job } from "@/api/jobs";
import {
  CHAPTER_CONTENT_STALE_MS,
  fetchChapterRead,
  readerKeys,
  useChapterNarrations,
  useChapterRead,
  useChapterSummaries,
  useSummaryDetail,
  type ChapterSource,
} from "@/api/reader";
import {
  useNarrateChapter,
  useNovelCoverage,
  useNovelGlossaryDetails,
  useNovelGlossaries,
  useSummarizeChapter,
  useTranslateChapters,
  workspaceKeys,
  type CoverageChapter,
} from "@/api/novelWorkspace";
import { AudioBar } from "@/components/reader/AudioBar";
import { ChapterList } from "@/components/reader/ChapterList";
import { DisplaySettings } from "@/components/reader/DisplaySettings";
import { JobsPanel } from "@/components/reader/JobsPanel";
import { SummaryMode } from "@/components/reader/SummaryMode";
import { SummaryPanel } from "@/components/reader/SummaryPanel";
import { TermsPanel } from "@/components/reader/TermsPanel";
import { useReadingProgress } from "@/components/reader/useReadingProgress";
import { Button } from "@/components/ui/Button";
import { FullPageSpinner, Spinner } from "@/components/ui/Spinner";
import { cn } from "@/lib/cn";
import { errorText } from "@/lib/errors";
import { formatCount } from "@/lib/format";
import { buildGlossaryEntries, clearGlossaryHighlights, highlightGlossary } from "@/lib/glossary";
import { languageLabel } from "@/lib/languages";
import { audioKeyOf, baseLanguage, DEFAULT_VOICE, readerPath, READER_LANGUAGE, READER_LANGUAGE_LABEL } from "@/lib/reader";
import {
  loadReaderSettings,
  loadReaderSource,
  READER_FONTS,
  READER_WIDTHS,
  saveReaderSettings,
  saveReaderSource,
  type ReaderSettings,
  type ReaderSourcePreference,
  type ReaderSourceVariant,
  type ReaderVariant,
} from "@/lib/readerPreferences";

type DrawerTab = "summary" | "jobs" | "terms" | "display";

function useMinWidth(minWidth: number): boolean {
  const [matches, setMatches] = useState(
    () => typeof window !== "undefined" && window.matchMedia(`(min-width: ${minWidth}px)`).matches,
  );
  useEffect(() => {
    const query = window.matchMedia(`(min-width: ${minWidth}px)`);
    const update = () => setMatches(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, [minWidth]);
  return matches;
}

const SIDE_TABS: Array<{ id: DrawerTab; label: string }> = [
  { id: "summary", label: "Summary" },
  { id: "terms", label: "Terms" },
  { id: "jobs", label: "Jobs" },
  { id: "display", label: "Display" },
];

/** Resolve a requested source against what this chapter actually has. */
function resolveReaderVariant(
  variant: ReaderSourceVariant,
  chapter: CoverageChapter | null,
): ReaderVariant | null {
  if (!chapter) return null;
  // Coverage's `native` means the original is usable target text, not that a
  // file exists. Raw is always selectable; the read endpoint returns no content
  // when the original has not been downloaded.
  if (variant === "raw") return "raw";
  if (variant === "text") return chapter.translated ? "text" : null;
  if (variant === "summary") return "summary";
  if (chapter.translated) return "text";
  return chapter.native ? "raw" : null;
}

function resolveChapterVariant(
  chapter: CoverageChapter | null,
  urlVariant: ReaderVariant | null,
  preference: ReaderSourceVariant,
): ReaderVariant | null {
  if (urlVariant) return resolveReaderVariant(urlVariant, chapter);
  return resolveReaderVariant(preference, chapter) ?? resolveReaderVariant("auto", chapter);
}

function sourceForVariant(variant: ReaderVariant | null): ChapterSource | null {
  if (variant === "text") return "translated";
  if (variant === "raw") return "native";
  return null;
}

export function ReaderPage() {
  const { novelId } = useParams();
  if (!novelId) return <Navigate to="/novels" replace />;
  return <ReaderNovel key={novelId} novelId={novelId} />;
}

function JobWatcher({ jobId, onDone }: { jobId: string; onDone: (job: Job) => void }) {
  const job = useJob(jobId);
  const called = useRef(false);
  const done = Boolean(job.data?.is_done);

  useEffect(() => {
    if (!done || called.current || !job.data) return;
    called.current = true;
    onDone(job.data);
  }, [done, job.data, onDone]);

  return null;
}

function ReaderNovel({ novelId }: { novelId: string }) {
  const { serial: serialParam } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const queryClient = useQueryClient();
  const [settings, setSettings] = useState<ReaderSettings>(loadReaderSettings);
  const [sourcePreference, setSourcePreference] =
    useState<ReaderSourcePreference>(loadReaderSource);
  const proseRef = useRef<HTMLDivElement>(null);
  const markedRef = useRef<string | null>(null);

  const coverageQuery = useNovelCoverage(novelId, READER_LANGUAGE);
  const coverage = coverageQuery.data;
  const chapters = useMemo(() => coverage?.chapters ?? [], [coverage]);

  const parsedSerial = Number(serialParam);
  const urlSerial = Number.isInteger(parsedSerial) && parsedSerial > 0 ? parsedSerial : null;
  const resumeId = searchParams.get("chapter");
  const variantParam = searchParams.get("variant");
  const urlVariant: ReaderVariant | null =
    variantParam === "raw" || variantParam === "text" || variantParam === "summary"
      ? variantParam
      : null;
  const resumeSerial = useMemo(
    () => (resumeId ? (chapters.find((item) => item.id === resumeId)?.serial ?? null) : null),
    [resumeId, chapters],
  );
  const serial = urlSerial ?? resumeSerial ?? chapters[0]?.serial ?? null;

  // The legacy reader rewrote a bare novel URL to the first chapter's serial.
  useEffect(() => {
    if (!coverage || urlSerial !== null || serial === null) return;
    navigate(readerPath(novelId, serial), { replace: true });
  }, [coverage, urlSerial, serial, novelId, navigate]);

  useEffect(() => {
    document.title = coverage ? `${coverage.novel_title} · Reader` : "Reader";
  }, [coverage]);

  const chapter = chapters.find((item) => item.serial === serial) ?? null;
  const chapterCoverage = coverage?.chapters.find((item) => item.serial === serial) ?? null;
  const summaryReady = Boolean(chapterCoverage?.summary_ready ?? chapter?.ready);
  const chapterIndex = chapters.findIndex((item) => item.serial === serial);
  const previous = chapterIndex > 0 ? chapters[chapterIndex - 1] : null;
  const next =
    chapterIndex >= 0 && chapterIndex + 1 < chapters.length ? chapters[chapterIndex + 1] : null;

  const effectiveVariant = resolveChapterVariant(
    chapter,
    urlVariant,
    sourcePreference.variant,
  );
  const summaryMode = effectiveVariant === "summary";
  const contentQuery = useChapterRead(chapter?.id, sourceForVariant(effectiveVariant));

  const summariesQuery = useChapterSummaries(chapter?.id, READER_LANGUAGE);
  const summaries = useMemo(() => summariesQuery.data ?? [], [summariesQuery.data]);
  const profiles = useMemo(
    () => [...new Set(summaries.map((row) => row.profile))],
    [summaries],
  );
  const queueProfiles = useMemo(
    () => (coverage?.profiles?.length ? coverage.profiles : ["brief", "detailed"]),
    [coverage?.profiles],
  );
  const summaryProfiles = useMemo(
    () => [...new Set([...queueProfiles, ...profiles])],
    [queueProfiles, profiles],
  );
  const urlProfile = searchParams.get("profile");
  const sourceProfile =
    urlProfile && summaryProfiles.includes(urlProfile)
      ? urlProfile
      : summaryProfiles.includes(sourcePreference.profile)
        ? sourcePreference.profile
        : (summaryProfiles[0] ?? "detailed");
  const sourceSummary = summaries.find((row) => row.profile === sourceProfile) ?? null;

  const [profileChoice, setProfileChoice] = useState<string | null>(null);
  const drawerActiveProfile =
    profileChoice && profiles.includes(profileChoice) ? profileChoice : (profiles[0] ?? "");
  const drawerSummary =
    summaries.find((row) => row.profile === drawerActiveProfile) ?? null;

  const glossariesQuery = useNovelGlossaries(novelId);
  const glossaryDetailsQuery = useNovelGlossaryDetails(novelId, READER_LANGUAGE);
  const glossaryEntries = useMemo(
    () =>
      buildGlossaryEntries(glossariesQuery.data, READER_LANGUAGE, glossaryDetailsQuery.data),
    [glossariesQuery.data, glossaryDetailsQuery.data],
  );

  const narrationsQuery = useChapterNarrations(chapter?.id, READER_LANGUAGE);
  const narrations = useMemo(() => narrationsQuery.data ?? [], [narrationsQuery.data]);
  const audioEntries = useMemo(
    () => narrations.filter((entry) => Boolean(entry.audio?.output_file)),
    [narrations],
  );
  const [audioKey, setAudioKey] = useState("full");
  const audioKeys = useMemo(() => audioEntries.map(audioKeyOf), [audioEntries]);
  useEffect(() => {
    const first = audioKeys[0];
    if (first && !audioKeys.includes(audioKey)) setAudioKey(first);
  }, [audioKeys, audioKey]);
  const activeAudioKey = audioKeys.includes(audioKey) ? audioKey : (audioKeys[0] ?? "");
  const [playRequest, setPlayRequest] = useState(0);

  const [drawerTab, setDrawerTab] = useState<DrawerTab | null>(null);
  const [contentsOpen, setContentsOpen] = useState(false);
  const [leftRail, setLeftRail] = useState(true);
  const [rightRail, setRightRail] = useState(true);
  const [rightTab, setRightTab] = useState<DrawerTab>("jobs");
  const isDesktop = useMinWidth(768);
  // Two rails only fit side by side on a wide screen; between 768 and 1280 the
  // right panel overlays the article instead of squeezing it.
  const isWide = useMinWidth(1280);
  const showRightRail = rightRail && isWide;
  const drawerSummaryDetail = useSummaryDetail(
    drawerSummary?.id,
    drawerTab === "summary" || (rightRail && rightTab === "summary"),
  );
  const drawerSummaryContent = drawerSummaryDetail.data?.content ?? null;
  const sourceSummaryDetail = useSummaryDetail(sourceSummary?.id, summaryMode);
  const sourceSummaryContent = sourceSummaryDetail.data?.content ?? null;
  const drawerSummaryAudio = drawerSummary
    ? (audioEntries.find(
        (entry) =>
          entry.narration.source === "summary" &&
          entry.narration.profile === drawerSummary.profile,
      ) ?? null)
    : null;

  const jobsQuery = useJobs({ limit: 100 });
  const novelJobs = useMemo(
    () =>
      (jobsQuery.data?.items ?? []).filter(
        (job) => job.extra?.novel_id === coverage?.novel_id,
      ),
    [jobsQuery.data, coverage?.novel_id],
  );

  const translate = useTranslateChapters();
  const summarize = useSummarizeChapter();
  const narrate = useNarrateChapter();
  const replay = useReplayJob();
  const markRead = useMarkChapterRead();

  const [watched, setWatched] = useState<string[]>([]);
  const handled = useRef(new Set<string>());
  const watchJob = useCallback((job: Job) => {
    const id = job.id;
    if (!id) return;
    setWatched((current) => (current.includes(id) ? current : [...current, id]));
  }, []);

  const handleJobDone = useCallback(
    (job: Job) => {
      if (!job.id || handled.current.has(job.id)) return;
      handled.current.add(job.id);
      setWatched((current) => current.filter((id) => id !== job.id));
      const title = job.job_title || "Job";
      if (job.failed) toast.warning(`${title} finished with failures`);
      else toast.success(`${title} finished`);
      void queryClient.invalidateQueries({ queryKey: readerKeys.all });
      void queryClient.invalidateQueries({
        queryKey: workspaceKeys.coverage(novelId, READER_LANGUAGE),
      });
      void queryClient.invalidateQueries({ queryKey: jobKeys.all });
    },
    [queryClient, novelId],
  );

  const handleAudioError = useCallback((message: string) => {
    toast.error(message);
  }, []);

  const [preferredProfile, setPreferredProfile] = useState("detailed");
  const queueProfile = queueProfiles.includes(preferredProfile)
    ? preferredProfile
    : (queueProfiles[0] ?? "detailed");
  const [voice, setVoice] = useState(DEFAULT_VOICE);

  const read = contentQuery.data;
  const hasRenderedContent = summaryMode
    ? Boolean(sourceSummary && sourceSummaryContent)
    : Boolean(read?.content);
  const viewKey = chapter
    ? `${chapter.id}:${effectiveVariant ?? "none"}:${summaryMode ? sourceProfile : ""}`
    : "";
  const {
    rootRef: progressRootRef,
    fillRef: progressFillRef,
    valueRef: progressValueRef,
  } = useReadingProgress({
    chapterId: chapter?.id,
    serial,
    ready: hasRenderedContent,
    viewKey,
  });

  useEffect(() => {
    if (!read?.content) return;
    for (const neighbor of [previous, next]) {
      if (!neighbor) continue;
      const source = sourceForVariant(
        resolveChapterVariant(neighbor, urlVariant, sourcePreference.variant),
      );
      if (!source) continue;
      void queryClient.prefetchQuery({
        queryKey: readerKeys.content(neighbor.id, source),
        queryFn: () => fetchChapterRead(neighbor.id, source),
        staleTime: CHAPTER_CONTENT_STALE_MS,
      });
    }
  }, [next, previous, queryClient, read?.content, sourcePreference.variant, urlVariant]);

  const modeSearch = useMemo(() => {
    if (!urlVariant) return "";
    const query = new URLSearchParams({ variant: urlVariant });
    if (urlVariant === "summary") query.set("profile", sourceProfile);
    return query.toString();
  }, [urlVariant, sourceProfile]);

  const goToChapter = useCallback(
    (target: CoverageChapter | null) => {
      if (target) navigate(readerPath(novelId, target.serial, modeSearch));
    },
    [modeSearch, navigate, novelId],
  );

  useEffect(() => {
    saveReaderSettings(settings);
  }, [settings]);

  useEffect(() => {
    saveReaderSource(sourcePreference);
  }, [sourcePreference]);

  useEffect(() => {
    if (!urlVariant) return;
    setSourcePreference((current) =>
      current.variant === urlVariant && current.profile === sourceProfile
        ? current
        : { variant: urlVariant, profile: sourceProfile },
    );
  }, [urlVariant, sourceProfile]);

  useEffect(() => {
    if (!chapter || !hasRenderedContent) return;
    if (markedRef.current === chapter.id) return;
    markedRef.current = chapter.id;
    markRead.mutate(chapter.id, {
      onError: () => {
        // A transient failure should not stop a later render from retrying.
        markedRef.current = null;
      },
    });
  }, [chapter, hasRenderedContent, markRead]);

  useEffect(() => {
    const root = proseRef.current;
    if (!root || !hasRenderedContent || !settings.glossary) return;
    highlightGlossary(root, glossaryEntries, effectiveVariant !== "raw");
    return () => clearGlossaryHighlights(root);
  }, [
    effectiveVariant,
    glossaryEntries,
    hasRenderedContent,
    read?.content,
    settings.glossary,
    sourceSummaryContent,
  ]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      const editing = Boolean(
        target?.closest("input, textarea, select, [contenteditable='true']"),
      );

      if (event.key === "Escape") {
        if (contentsOpen) {
          event.preventDefault();
          setContentsOpen(false);
          return;
        }
        if (drawerTab) {
          event.preventDefault();
          setDrawerTab(null);
        }
        return;
      }

      if (editing) return;
      const key = event.key.toLowerCase();
      if (key === "j" || event.key === "ArrowRight") {
        if (next) {
          event.preventDefault();
          goToChapter(next);
        }
      } else if (key === "k" || event.key === "ArrowLeft") {
        if (previous) {
          event.preventDefault();
          goToChapter(previous);
        }
      } else if (key === "t") {
        event.preventDefault();
        setContentsOpen((open) => !open);
      } else if (key === "s") {
        event.preventDefault();
        setDrawerTab((current) => (current === "summary" ? null : "summary"));
      }
    }

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [contentsOpen, drawerTab, goToChapter, next, previous]);

  if (coverageQuery.isPending) {
    return <FullPageSpinner label="Opening the reader" />;
  }

  if (coverageQuery.isError || !coverage) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center px-6 text-center">
        <p className="text-[10px] font-medium uppercase tracking-[0.22em] text-rust">
          Reader
        </p>
        <h1 className="mt-3 font-serif text-3xl tracking-tight">Novel not found</h1>
        <p className="mt-3 max-w-md text-sm leading-relaxed text-ink-soft">
          {errorText(coverageQuery.error, "This novel could not be opened.")}
        </p>
        <Link
          to="/novels"
          className="mt-6 inline-flex h-10 items-center rounded-md bg-ink px-4 text-sm font-medium text-paper-soft transition-colors hover:bg-rust-deep"
        >
          Back to novels
        </Link>
      </div>
    );
  }

  const title = !chapters.length
    ? "No chapters yet"
    : read?.chapter?.title ||
      chapter?.title ||
      (chapter ? `Chapter ${chapter.serial}` : "Chapter not found");
  const meta = read?.word_count ? `${formatCount(read.word_count)} words` : "";

  const sameLanguage =
    Boolean(coverage.novel_language) &&
    baseLanguage(coverage.novel_language) === READER_LANGUAGE;
  const canTranslate =
    Boolean(coverage.novel_language) && baseLanguage(coverage.novel_language) === "zh";

  let notice: string | null = null;
  let needsTranslation = false;
  if (!chapters.length) {
    notice = null;
  } else if (!chapter) {
    notice = "This chapter is not in the novel.";
  } else if (effectiveVariant === "text" && !chapter.translated) {
    notice = sameLanguage
      ? `This novel is already in ${READER_LANGUAGE_LABEL}. Choose Original in Source to read it.`
      : `No ${READER_LANGUAGE_LABEL} translation for this chapter yet. Press Translate and it will appear when the job finishes.`;
    needsTranslation = canTranslate;
  } else if (
    effectiveVariant === "raw" &&
    !contentQuery.isPending &&
    !read?.content &&
    !contentQuery.isError
  ) {
    notice = "This chapter's original text has not been downloaded yet.";
  } else if (effectiveVariant === null) {
    notice = sameLanguage
      ? "This chapter's text has not been downloaded yet."
      : `No ${READER_LANGUAGE_LABEL} translation for this chapter yet. Press Translate and it will appear when the job finishes.`;
    needsTranslation = canTranslate;
  } else if (!summaryMode && contentQuery.isError) {
    notice = errorText(contentQuery.error, "Could not load this chapter.");
  } else if (!summaryMode && !contentQuery.isPending && !read?.content) {
    notice = "No content available.";
  }

  const provenance = summaryMode
    ? sourceSummary
      ? `${sourceProfile} · ${sourceSummary.model || "summary"}`
      : `No ${sourceProfile} summary`
    : effectiveVariant === "text"
      ? `Translated${read?.translation_engine ? ` · ${read.translation_engine}` : ""}`
      : effectiveVariant === "raw"
        ? `Original${coverage.novel_language ? ` · ${coverage.novel_language}` : ""}`
        : "";

  // Name the original by its own language, unless that would read as a second
  // English tab next to the translation.
  const originalLabel = (() => {
    const label = coverage.novel_language ? languageLabel(coverage.novel_language) : "Original";
    return label.toLowerCase() === READER_LANGUAGE_LABEL.toLowerCase() ? "Original" : label;
  })();
  const sourceSegments: Array<{ value: "raw" | "text" | "summary"; label: string }> = sameLanguage
    ? [
        // The original is already the reading language: one tab, not two.
        { value: "raw", label: READER_LANGUAGE_LABEL },
        { value: "summary", label: "Summary" },
      ]
    : [
        { value: "raw", label: originalLabel },
        { value: "text", label: "English" },
        { value: "summary", label: "Summary" },
      ];
  const activeSource: "raw" | "text" | "summary" | null = summaryMode
    ? "summary"
    : effectiveVariant === "text"
      ? "text"
      : effectiveVariant === "raw"
        ? "raw"
        : null;

  let summaryEmptyMessage: string;
  if (!chapter) {
    // The summaries query is disabled without a chapter, so it never leaves its
    // pending state; do not report that as loading.
    summaryEmptyMessage = chapters.length
      ? "Select a chapter to see its summary."
      : "This novel has no chapters yet.";
  } else if (summariesQuery.isPending) {
    summaryEmptyMessage = "Loading summaries…";
  } else if (summariesQuery.isError) {
    summaryEmptyMessage = errorText(summariesQuery.error, "Could not load summaries.");
  } else {
    summaryEmptyMessage = `No ${READER_LANGUAGE_LABEL} summary for this chapter yet. Press Summarize in the toolbar to queue one.`;
  }

  function queueTranslation() {
    if (!chapter || !canTranslate) return;
    translate.mutate(
      { chapters: [chapter.id], language: READER_LANGUAGE },
      {
        onSuccess: (job) => {
          toast.success(`Translation queued: ${job.job_title || job.id}`);
          openPanel("jobs");
          watchJob(job);
        },
        onError: (error) => toast.error(errorText(error, "Could not queue translation")),
      },
    );
  }

  function queueSummary(profile = queueProfile) {
    if (!chapter) return;
    summarize.mutate(
      {
        chapterId: chapter.id,
        profile,
        language: READER_LANGUAGE,
      },
      {
        onSuccess: (job) => {
          toast.success(`Summary queued: ${job.job_title || job.id}`);
          openPanel("jobs");
          watchJob(job);
        },
        onError: (error) => toast.error(errorText(error, "Could not queue a summary")),
      },
    );
  }

  function queueNarration(narrationSource: "full" | "summary", profile?: string) {
    if (!chapter) return;
    narrate.mutate(
      {
        chapterId: chapter.id,
        source: narrationSource,
        profile: narrationSource === "summary" ? profile : undefined,
        language: READER_LANGUAGE,
        voice: voice.trim() || null,
      },
      {
        onSuccess: (job) => {
          toast.success(`Audio queued: ${job.job_title || job.id}`);
          openPanel("jobs");
          watchJob(job);
        },
        onError: (error) => toast.error(errorText(error, "Could not queue audio")),
      },
    );
  }

  function retryJob(job: Job) {
    if (!job.id) return;
    replay.mutate(job.id, {
      onSuccess: (created) => {
        toast.success(`Retry queued: ${created.job_title || created.id}`);
        watchJob(created);
      },
      onError: (error) => toast.error(errorText(error, "Could not replay this job")),
    });
  }

  async function copySummary() {
    try {
      await navigator.clipboard.writeText(drawerSummaryContent ?? "");
      toast.success("Summary copied");
    } catch (error) {
      toast.error(errorText(error, "Could not copy"));
    }
  }

  function playSummary(profile: string) {
    setAudioKey(`summary:${profile}`);
    setPlayRequest((current) => current + 1);
  }

  function chooseSourceChoice(value: string) {
    const next = new URLSearchParams(searchParams);
    next.delete("variant");
    next.delete("profile");
    let preference: ReaderSourcePreference;
    if (value === "raw" || value === "text") {
      next.set("variant", value);
      preference = { variant: value, profile: sourceProfile };
    } else if (value.startsWith("summary:")) {
      const profile = value.slice("summary:".length);
      next.set("variant", "summary");
      next.set("profile", profile);
      preference = { variant: "summary", profile };
    } else {
      preference = { variant: "auto", profile: sourceProfile };
    }
    setSourcePreference(preference);
    navigate({ pathname, search: next.toString() }, { replace: true });
  }

  // One set of panels for the right rail and the small-screen drawer.
  const openPanel = (tab: DrawerTab) => {
    setRightTab(tab);
    setRightRail(true);
    setDrawerTab(tab);
  };

  const renderControls = (
    <div className="shrink-0 space-y-2 border-b border-line/80 px-3 py-3">
      <div className={cn("grid gap-1", canTranslate ? "grid-cols-3" : "grid-cols-2")}>
        {canTranslate ? (
          <Button
            className="h-8 px-2 text-[11px]"
            onClick={queueTranslation}
            disabled={!chapter || translate.isPending}
            title="Translate this chapter"
          >
            Translate
          </Button>
        ) : null}
        <Button
          variant="quiet"
          className="h-8 px-2 text-[11px]"
          onClick={() => queueSummary()}
          disabled={!chapter || summarize.isPending}
        >
          Summarize
        </Button>
        <Button
          variant="quiet"
          className="h-8 px-2 text-[11px]"
          onClick={() => queueNarration("full")}
          disabled={!chapter || narrate.isPending}
        >
          <Headphones className="size-3.5" aria-hidden="true" />
          Listen
        </Button>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <label className="block text-[10px] uppercase tracking-wide text-ink-faint">
          Profile
          <select
            value={queueProfile}
            onChange={(event) => setPreferredProfile(event.target.value)}
            className="mt-1 h-8 w-full rounded-md border border-line bg-paper px-2 text-xs normal-case tracking-normal text-ink"
          >
            {queueProfiles.map((profile) => (
              <option key={profile} value={profile}>
                {profile}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-[10px] uppercase tracking-wide text-ink-faint">
          Voice
          <input
            value={voice}
            onChange={(event) => setVoice(event.target.value)}
            className="mt-1 h-8 w-full rounded-md border border-line bg-paper px-2 font-mono text-[10px] normal-case tracking-normal text-ink"
          />
        </label>
      </div>
      {chapter && (!chapter.ready || !summaryReady) ? (
        <p className="text-[10px] leading-relaxed text-ink-faint">
          {!summaryReady
            ? "No text a summary can read yet. "
            : ""}
          {!chapter.ready
            ? `Not translated to ${READER_LANGUAGE_LABEL} yet — Listen will refuse until it is.`
            : ""}
        </p>
      ) : null}
      {chapter ? (
        <AudioBar
          entries={audioEntries}
          selectedKey={activeAudioKey}
          onSelect={setAudioKey}
          playRequest={playRequest}
          onError={handleAudioError}
        />
      ) : null}
    </div>
  );

  const renderSidePanel = (tab: DrawerTab, onTab: (next: DrawerTab) => void) => (
    <div className="flex h-full min-h-0 flex-col">
      {renderControls}

      <div className="flex shrink-0 items-center gap-1 border-b border-line/80 px-2 py-1.5">
        {SIDE_TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => onTab(item.id)}
            aria-pressed={tab === item.id}
            className={cn(
              "rounded-md px-2.5 py-1.5 text-xs transition-colors",
              tab === item.id
                ? "bg-ink text-paper-soft"
                : "text-ink-soft hover:bg-paper-deep hover:text-ink",
            )}
          >
            {item.label}
          </button>
        ))}
        <button
          type="button"
          onClick={() => (isWide ? setRightRail(false) : setDrawerTab(null))}
          className="ml-auto inline-flex size-7 items-center justify-center rounded-md text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
          aria-label="Hide panel"
          title="Hide panel"
        >
          <PanelRightClose className="size-4" aria-hidden="true" />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">{renderPanel(tab)}</div>
    </div>
  );

  const renderPanel = (tab: DrawerTab) => {
    if (tab === "summary") {
      return (
        <SummaryPanel
          profiles={profiles}
          activeProfile={drawerActiveProfile}
          onProfile={setProfileChoice}
          summary={drawerSummary}
          content={drawerSummaryContent}
          loading={drawerSummaryDetail.isPending && Boolean(drawerSummary)}
          error={
            drawerSummaryDetail.isError
              ? errorText(drawerSummaryDetail.error, "Could not load this summary.")
              : null
          }
          emptyMessage={summaryEmptyMessage}
          narration={drawerSummaryAudio}
          onCopy={copySummary}
          onPlay={() => drawerSummary && playSummary(drawerSummary.profile)}
          onNarrate={() => drawerSummary && queueNarration("summary", drawerSummary.profile)}
          narrating={narrate.isPending}
        />
      );
    }
    if (tab === "terms") {
      return (
        <TermsPanel
          entries={glossaryEntries}
          loading={glossariesQuery.isPending}
          error={
            glossariesQuery.isError
              ? errorText(glossariesQuery.error, "Could not load the glossary.")
              : null
          }
          highlighting={settings.glossary}
          manageHref={`/novel/${novelId}/glossary?language=${READER_LANGUAGE}&tab=terms`}
        />
      );
    }
    if (tab === "display") {
      return <DisplaySettings settings={settings} onChange={setSettings} />;
    }
    return (
      <JobsPanel
        jobs={novelJobs}
        loading={jobsQuery.isPending}
        error={jobsQuery.isError ? errorText(jobsQuery.error, "Could not load jobs.") : null}
        chapters={chapters}
        onRetry={retryJob}
        retryingId={replay.isPending ? replay.variables : undefined}
      />
    );
  };

  const chapterList = (
    <ChapterList
      novelId={novelId}
      chapters={chapters}
      activeSerial={serial}
      ready={coverage.totals.ready}
      missing={coverage.totals.missing}
      search={modeSearch}
      onNavigate={() => setContentsOpen(false)}
    />
  );

  const readerStyle = {
    "--reader-font-size": `${settings.fontSize}px`,
    "--reader-line-height": settings.lineHeight,
    "--reader-font-family": READER_FONTS[settings.font].stack,
    "--reader-width": READER_WIDTHS[settings.width],
  } as CSSProperties;

  return (
    <div
      className={cn(
        "min-h-dvh bg-paper md:flex md:h-dvh md:flex-col md:overflow-hidden",
        `reader-theme-${settings.theme}`,
      )}
      style={readerStyle}
    >
      <header className="sticky top-0 z-20 border-b border-line/80 bg-paper/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-[110rem] items-center gap-2 px-4 md:px-6">
          <Link
            to="/novels"
            className="inline-flex size-9 shrink-0 items-center justify-center rounded-md text-ink-soft transition-colors hover:bg-paper-deep hover:text-ink"
            aria-label="All novels"
            title="All novels"
          >
            <BookOpen className="size-5" aria-hidden="true" />
          </Link>

          <div className="min-w-0 flex-1">
            <Link
              to={`/novel/${coverage.novel_id}`}
              className="block truncate font-serif text-lg leading-tight tracking-tight transition-colors hover:text-rust-deep"
              title="Open the novel workspace"
            >
              {coverage.novel_title}
            </Link>
            <p className="truncate text-[10px] uppercase tracking-[0.18em] text-ink-faint">
              {chapter ? `Ch. ${chapter.serial} / ${formatCount(chapters.length)}` : "Reader"}
            </p>
          </div>

          {!isDesktop ? (
            <button
              type="button"
              onClick={() => setContentsOpen(true)}
              className="inline-flex size-9 shrink-0 items-center justify-center rounded-md text-ink-soft transition-colors hover:bg-paper-deep hover:text-ink"
              aria-label="Contents"
              title="Contents"
            >
              <List className="size-5" aria-hidden="true" />
            </button>
          ) : null}

        </div>
        <div
          ref={progressRootRef}
          className="h-0.5 bg-transparent"
          role="progressbar"
          aria-label="Reading progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={0}
        >
          <div
            ref={progressFillRef}
            className="h-full bg-rust transition-[width] duration-150"
            style={{ width: "0%" }}
          />
        </div>
      </header>

      {isDesktop && !leftRail ? (
        <button
          type="button"
          onClick={() => setLeftRail(true)}
          className="fixed left-0 top-1/2 z-20 -translate-y-1/2 rounded-r-md border border-l-0 border-line bg-paper-soft p-1.5 text-ink-soft transition-colors hover:text-ink"
          aria-label="Show contents"
          title="Show contents"
        >
          <PanelLeftOpen className="size-4" aria-hidden="true" />
        </button>
      ) : null}
      {isWide && !rightRail ? (
        <button
          type="button"
          onClick={() => setRightRail(true)}
          className="fixed right-0 top-1/2 z-20 -translate-y-1/2 rounded-l-md border border-r-0 border-line bg-paper-soft p-1.5 text-ink-soft transition-colors hover:text-ink"
          aria-label="Show panel"
          title="Show panel"
        >
          <PanelRightOpen className="size-4" aria-hidden="true" />
        </button>
      ) : null}

      <div
        className={cn(
          "mx-auto w-full max-w-[110rem] flex-1 md:grid md:min-h-0",
          leftRail && showRightRail
            ? "md:grid-cols-[18rem_minmax(0,1fr)_21rem]"
            : leftRail && isDesktop
              ? "md:grid-cols-[18rem_minmax(0,1fr)]"
              : showRightRail
                ? "md:grid-cols-[minmax(0,1fr)_21rem]"
                : "md:grid-cols-[minmax(0,1fr)]",
        )}
      >
        {leftRail && isDesktop ? (
          <aside className="flex min-h-0 flex-col border-r border-line bg-paper-soft/60">
            <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-line/80 px-3">
              <p className="font-serif text-base">Contents</p>
              <button
                type="button"
                onClick={() => setLeftRail(false)}
                className="inline-flex size-8 items-center justify-center rounded-md text-ink-faint transition-colors hover:bg-paper-deep hover:text-ink"
                aria-label="Hide contents"
                title="Hide contents"
              >
                <PanelLeftClose className="size-4" aria-hidden="true" />
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-hidden">{chapterList}</div>
          </aside>
        ) : null}

        <main className="min-w-0 px-4 py-6 pb-24 md:overflow-y-auto md:px-8 md:py-8">
          <article
            className={cn(
              "mx-auto",
              !settings.termColors && "term-colors-off",
              `term-style-${settings.termStyle}`,
            )}
            style={{ maxWidth: "var(--reader-width, 48rem)" }}
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <h1 className="font-serif text-3xl leading-tight tracking-tight md:text-4xl">
                  {title}
                </h1>
                <p className="mt-1 text-[11px] text-ink-faint">{meta}</p>
              </div>
              <div className="flex shrink-0 gap-1.5">
                <Button
                  variant="quiet"
                  className="h-9 px-3 text-xs"
                  disabled={!previous}
                  onClick={() => goToChapter(previous)}
                >
                  <ChevronLeft className="size-3.5" aria-hidden="true" />
                  Prev
                </Button>
                <Button
                  variant="quiet"
                  className="h-9 px-3 text-xs"
                  disabled={!next}
                  onClick={() => goToChapter(next)}
                >
                  Next
                  <ChevronRight className="size-3.5" aria-hidden="true" />
                </Button>
              </div>
            </div>

            {chapters.length ? (
              <section className="mt-5 rounded-lg border border-line bg-paper-soft/70 p-3">
                <div className="flex flex-wrap items-center gap-2 border-b border-line/70 pb-3">
                  <div
                    role="group"
                    aria-label="Choose the text shown in the reader"
                    className="grid min-w-[15rem] flex-1 grid-cols-3 overflow-hidden rounded-md border border-line"
                  >
                    {sourceSegments.map((segment) => (
                      <button
                        key={segment.value}
                        type="button"
                        onClick={() =>
                          chooseSourceChoice(
                            segment.value === "summary" ? `summary:${sourceProfile}` : segment.value,
                          )
                        }
                        aria-pressed={activeSource === segment.value}
                        className={cn(
                          "h-8 px-2 text-[11px] font-medium transition-colors",
                          activeSource === segment.value
                            ? "bg-ink text-paper-soft"
                            : "bg-paper text-ink-soft hover:bg-paper-deep hover:text-ink",
                        )}
                      >
                        {segment.label}
                      </button>
                    ))}
                  </div>
                  {provenance ? (
                    <span className="rounded-full border border-line bg-paper px-2.5 py-1 text-[10px] text-ink-soft">
                      {provenance}
                    </span>
                  ) : null}
                </div>

              </section>
            ) : null}

            {notice ? (
              <div className="mt-5 rounded-md border border-rust/30 bg-rust/5 px-4 py-3">
                <p className="text-sm leading-relaxed text-rust-deep">{notice}</p>
                {needsTranslation ? (
                  <Button
                    className="mt-2.5 h-8 px-3 text-xs"
                    onClick={queueTranslation}
                    disabled={translate.isPending || !canTranslate}
                  >
                    Translate this chapter
                  </Button>
                ) : null}
              </div>
            ) : !summaryMode && contentQuery.isPending ? (
              <p className="mt-8 inline-flex items-center gap-2 text-sm text-ink-faint">
                <Spinner className="size-4" /> Loading chapter…
              </p>
            ) : null}

            {!notice && summaryMode ? (
              <SummaryMode
                profile={sourceProfile}
                summary={sourceSummary}
                content={sourceSummaryContent}
                loading={sourceSummaryDetail.isPending && Boolean(sourceSummary)}
                error={
                  sourceSummaryDetail.isError
                    ? errorText(sourceSummaryDetail.error, "Could not load this summary.")
                    : null
                }
                summarizing={summarize.isPending}
                ready={summaryReady}
                summarySource={coverage.summary_source}
                translating={translate.isPending}
                sameLanguage={sameLanguage}
                onSummarize={() => queueSummary(sourceProfile)}
                onTranslate={queueTranslation}
                onReadFull={() => chooseSourceChoice(chapter?.translated ? "text" : "raw")}
                contentRef={proseRef}
              />
            ) : !notice && read?.content ? (
              // The API returns the crawler/translation HTML subset, exactly as
              // the legacy reader injected it. No sanitizer is added here.
              <div
                ref={proseRef}
                className="reader-prose mt-8"
                dangerouslySetInnerHTML={{ __html: read.content }}
              />
            ) : null}

            {chapters.length ? (
              <div className="mt-12 flex items-center justify-between border-t border-line/80 pt-4">
                <Button
                  variant="quiet"
                  className="h-9 px-3 text-xs"
                  disabled={!previous}
                  onClick={() => goToChapter(previous)}
                >
                  <ChevronLeft className="size-3.5" aria-hidden="true" />
                  Prev
                </Button>
                <span className="text-[11px] text-ink-faint">
                  {chapterIndex >= 0 ? (
                    <>
                      {`${chapterIndex + 1} / ${formatCount(chapters.length)} · `}
                      <span ref={progressValueRef}>0%</span>
                    </>
                  ) : null}
                </span>
                <Button
                  variant="quiet"
                  className="h-9 px-3 text-xs"
                  disabled={!next}
                  onClick={() => goToChapter(next)}
                >
                  Next
                  <ChevronRight className="size-3.5" aria-hidden="true" />
                </Button>
              </div>
            ) : (
              <p className="mt-8 text-sm text-ink-faint">
                This novel has no chapters yet. Fetch or crawl it from the novel workspace.
              </p>
            )}
          </article>
        </main>

        {showRightRail ? (
          <aside className="flex min-h-0 flex-col border-l border-line bg-paper-soft/60">
            {renderSidePanel(rightTab, setRightTab)}
          </aside>
        ) : null}
      </div>

      {contentsOpen && !isDesktop ? (
        <div className="fixed inset-0 z-40">
          <div
            className="absolute inset-0 bg-ink/30"
            onClick={() => setContentsOpen(false)}
            aria-hidden="true"
          />
          <div className="absolute inset-y-0 left-0 flex w-[19rem] max-w-[85vw] flex-col border-r border-line bg-paper-soft shadow-xl">
            <div className="flex h-14 items-center justify-between border-b border-line px-3">
              <p className="font-serif text-lg">Contents</p>
              <button
                type="button"
                onClick={() => setContentsOpen(false)}
                className="inline-flex size-8 items-center justify-center rounded-md text-ink-soft hover:bg-paper-deep hover:text-ink"
                aria-label="Close contents"
              >
                <X className="size-4" aria-hidden="true" />
              </button>
            </div>
            <div className="min-h-0 flex-1">{chapterList}</div>
          </div>
        </div>
      ) : null}

      {drawerTab && !isWide ? (
        <div className="fixed inset-0 z-40">
          <div
            className="absolute inset-0 bg-ink/20"
            onClick={() => setDrawerTab(null)}
            aria-hidden="true"
          />
          <aside className="absolute inset-y-0 right-0 flex w-full max-w-md flex-col border-l border-line bg-paper-soft shadow-2xl">
            {renderSidePanel(drawerTab, setDrawerTab)}
          </aside>
        </div>
      ) : null}

      {!isWide && !drawerTab ? (
        <button
          type="button"
          onClick={() => setDrawerTab(rightTab)}
          className="fixed bottom-4 right-4 z-30 inline-flex size-11 items-center justify-center rounded-full bg-ink text-paper-soft shadow-lg transition-colors hover:bg-rust-deep"
          aria-label="Reader panels"
          title="Reader panels"
        >
          <PanelRight className="size-5" aria-hidden="true" />
        </button>
      ) : null}

      {watched.map((jobId) => (
        <JobWatcher key={jobId} jobId={jobId} onDone={handleJobDone} />
      ))}
    </div>
  );
}
