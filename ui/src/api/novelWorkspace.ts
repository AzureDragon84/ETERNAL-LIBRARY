import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, apiFetch } from "@/api/client";
import type { Job } from "@/api/jobs";
import { jobKeys } from "@/api/jobs";
import type { Novel } from "@/api/novels";

export type Artifact = {
  id: string;
  file_name: string;
  file_size: number;
  format: string;
  language: string | null;
  volume: number | null;
  output_file: string;
  is_available: boolean;
  updated_at: number;
  job_id: string | null;
};

export type Volume = {
  id: string;
  novel_id: string;
  serial: number;
  title: string;
  chapter_count: number;
  updated_at: number;
};

export type TocChapter = {
  id: string;
  serial: number;
  title: string;
  url: string;
  volume_id: string | null;
  updated_at: number;
  is_available: boolean;
  is_done: boolean;
};

export type NovelToc = {
  novel_id: string;
  volumes: Volume[];
  chapters: TocChapter[];
};

export type CoverageChapter = {
  id: string;
  serial: number;
  title: string;
  volume_id: string | null;
  translated: boolean;
  native: boolean;
  stale: boolean;
  ready: boolean;
  summary_ready: boolean;
  summaries: string[];
  narrations: string[];
};

export type CoverageCounts = {
  chapters: number;
  translated: number;
  native: number;
  ready: number;
  stale: number;
  missing: number;
  summarized: Record<string, number>;
  narrated: Record<string, number>;
};

export type CoverageVolume = CoverageCounts & {
  volume_id: string | null;
  serial: number;
  title: string;
};

export type Coverage = {
  novel_id: string;
  novel_title: string;
  language: string;
  novel_language: string | null;
  summary_source: string;
  profiles: string[];
  totals: CoverageCounts;
  volumes: CoverageVolume[];
  chapters: CoverageChapter[];
  missing_translation: Array<{ id: string; serial: number; title: string }>;
};

export type NovelSummary = {
  id: string;
  novel_id: string;
  chapter_serial: number;
  chapter_title: string;
  language: string;
  profile: string;
  word_count: number;
  summary_words: number;
  min_pct: number;
  max_pct: number;
  model: string;
  job_id: string | null;
  available: boolean;
  stale: boolean;
  created_at: number;
  updated_at: number;
  extra: {
    source_language?: string;
    translated?: boolean;
    [key: string]: unknown;
  };
};

export type NovelSummaryPage = {
  total: number;
  offset: number;
  limit: number;
  items: NovelSummary[];
};

export type TranslationEstimate = {
  novel_id: string;
  novel_title: string;
  operation: string;
  model: string;
  profile: string;
  language: string;
  chapters: number;
  chapter_serials: number[];
  per_chapter: { input_tokens: number; output_tokens: number; reserve: number };
  total_input: number;
  total_output: number;
  total_reserved: number;
  requests: number;
  chapters_per_request: number;
  groups: number[];
  fits_rpd: boolean;
  rpd_capacity: number;
  eta_seconds: number;
  warnings: string[];
};

export type GlossaryMap = Record<string, Record<string, string>>;

/** One term's validator record from `GET /glossaries?details=true`. */
export type GlossaryTermDetails = {
  en?: string;
  type?: string;
  subtype?: string;
  render?: string;
  aliases?: string[];
  gender?: string;
  status?: string;
  notes?: string;
  confidence?: string;
  pinyin?: string;
  pinyin_override?: string;
  merged_into?: string;
  freq?: number;
  first_serial?: number;
  last_serial?: number;
};

export type GlossaryDetails = Record<string, GlossaryTermDetails>;

/** One saved review call for a term: keep, drop, merge, fix or check. */
export type GlossaryReviewEntry = {
  call?: string;
  reason?: string;
};

export type GlossaryReview = Record<string, GlossaryReviewEntry>;

export type GlossaryExtractor = "jieba" | "ngram" | "hybrid";

export type GlossarySnapshot = {
  terms: Record<string, string>;
  details: GlossaryDetails;
  rejected: string[];
  rejections: Record<string, string>;
  versions: Record<string, number>;
  locked: string[];
  review?: GlossaryReview;
  revision: number;
};

export type GlossaryImpactTerm = {
  source: string;
  used: number;
  current: number | null;
};

export type GlossaryImpactChapter = {
  id: string;
  serial: number;
  title: string;
  terms: GlossaryImpactTerm[];
};

export type GlossaryImpact = {
  language: string;
  total: number;
  terms: string[];
  chapters: GlossaryImpactChapter[];
};

export type GlossaryPreviewTerm = {
  zh: string;
  freq: number;
  first_serial: number;
  last_serial: number;
  contexts: string[];
};

export type GlossaryPreview = {
  extractor: GlossaryExtractor;
  chapter_count: number;
  mined: number;
  selected: number;
  rejected: number;
  max_candidates: number;
  batches: number;
  gates: Record<string, number>;
  terms: GlossaryPreviewTerm[];
  notes: string[];
};

export type GlossaryMergeResult = GlossarySnapshot & { usage_moved: number };

export type GlossaryImportResult = {
  added: number;
  updated: number;
  unchanged: number;
  skipped_locked: number;
  rejected: number;
  review_updated: number;
  revision: number;
  warnings: string[];
};

export type GlossaryBuildOptions = {
  language: string;
  chapter_limit?: number;
  details_only?: boolean;
  extractor?: GlossaryExtractor;
  ngram_min_freq?: number;
  max_candidates?: number;
  min_frequency?: number;
  model?: string;
};

export type JobWithExtra = Job & { extra?: Record<string, unknown> };

export const workspaceKeys = {
  all: ["novel-workspace"] as const,
  detail: (novelId: string, language: string | null) =>
    ["novel-workspace", "detail", novelId, language] as const,
  toc: (novelId: string, language: string | null) =>
    ["novel-workspace", "toc", novelId, language] as const,
  languages: (novelId: string) => ["novel-workspace", "languages", novelId] as const,
  coverage: (novelId: string, language: string | null) =>
    ["novel-workspace", "coverage", novelId, language] as const,
  summaries: (
    novelId: string,
    language: string,
    profile: string | null,
    offset: number,
    limit: number,
  ) => ["novel-workspace", "summaries", novelId, language, profile, offset, limit] as const,
  estimate: (novelId: string, serials: number[], language: string) =>
    ["novel-workspace", "estimate", novelId, language, serials.join(",")] as const,
  glossaries: (novelId: string) => ["novel-workspace", "glossaries", novelId] as const,
  glossaryDetails: (novelId: string, language: string) =>
    ["novel-workspace", "glossary-details", novelId, language] as const,
  glossaryEntry: (novelId: string, language: string) =>
    ["novel-workspace", "glossary-entry", novelId, language] as const,
  glossaryImpact: (novelId: string, language: string) =>
    ["novel-workspace", "glossary-impact", novelId, language] as const,
  glossaryJob: (novelId: string, language: string) =>
    ["novel-workspace", "glossary-job", novelId, language] as const,
  artifacts: (novelId: string) => ["novel-workspace", "artifacts", novelId] as const,
  recommended: (novelId: string) => ["novel-workspace", "recommended", novelId] as const,
  formats: ["novel-workspace", "enabled-formats"] as const,
};

function languageQuery(language: string | null): string {
  return language ? `?language=${encodeURIComponent(language)}` : "";
}

export function useNovelDetail(novelId: string | undefined, language: string | null) {
  return useQuery<Novel>({
    queryKey: workspaceKeys.detail(novelId ?? "", language),
    queryFn: async () => {
      if (!novelId) throw new Error("Missing novel id");
      try {
        return await apiFetch<Novel>(
          `/novel/${encodeURIComponent(novelId)}${languageQuery(language)}`,
        );
      } catch (error) {
        // A target language can be selected before its novel translation exists.
        // The metadata falls back to the original until that translation job lands.
        if (language && error instanceof ApiError && error.status === 404) {
          return apiFetch<Novel>(`/novel/${encodeURIComponent(novelId)}`);
        }
        throw error;
      }
    },
    enabled: Boolean(novelId),
  });
}

export function useNovelToc(novelId: string | undefined, language: string | null) {
  return useQuery<NovelToc>({
    queryKey: workspaceKeys.toc(novelId ?? "", language),
    queryFn: () => {
      if (!novelId) throw new Error("Missing novel id");
      return apiFetch<NovelToc>(`/novel/${encodeURIComponent(novelId)}/toc${languageQuery(language)}`);
    },
    enabled: Boolean(novelId),
    staleTime: 15_000,
  });
}

export function useNovelLanguages(novelId: string | undefined) {
  return useQuery<string[]>({
    queryKey: workspaceKeys.languages(novelId ?? ""),
    queryFn: () => {
      if (!novelId) throw new Error("Missing novel id");
      return apiFetch<string[]>(`/novel/${encodeURIComponent(novelId)}/languages`);
    },
    enabled: Boolean(novelId),
    staleTime: 60_000,
  });
}

export function useNovelCoverage(novelId: string | undefined, language: string | null) {
  return useQuery<Coverage>({
    queryKey: workspaceKeys.coverage(novelId ?? "", language),
    queryFn: () => {
      if (!novelId) throw new Error("Missing novel id");
      const query = new URLSearchParams({ novel_id: novelId });
      if (language) query.set("language", language);
      return apiFetch<Coverage>(`/assist/coverage?${query.toString()}`);
    },
    enabled: Boolean(novelId),
    staleTime: 15_000,
  });
}

export function useNovelSummaries(
  novelId: string | undefined,
  language: string,
  profile: string | null,
  offset: number,
  limit: number,
  enabled = true,
) {
  return useQuery<NovelSummaryPage>({
    queryKey: workspaceKeys.summaries(novelId ?? "", language, profile, offset, limit),
    queryFn: () => {
      if (!novelId) throw new Error("Missing novel id");
      const query = new URLSearchParams({
        novel_id: novelId,
        language,
        offset: String(offset),
        limit: String(limit),
      });
      if (profile) query.set("profile", profile);
      return apiFetch<NovelSummaryPage>(`/assist/summaries?${query.toString()}`);
    },
    enabled: Boolean(novelId && enabled),
    placeholderData: keepPreviousData,
    staleTime: 10_000,
  });
}

export function useTranslationEstimate(
  novelId: string | undefined,
  serials: number[],
  language: string,
  enabled = true,
) {
  return useQuery<TranslationEstimate>({
    queryKey: workspaceKeys.estimate(novelId ?? "", serials, language),
    queryFn: () => {
      if (!novelId) throw new Error("Missing novel id");
      return apiFetch<TranslationEstimate>("/assist/estimate", {
        method: "POST",
        json: {
          novel_id: novelId,
          chapter_serials: serials,
          target_language: language,
        },
      });
    },
    enabled: Boolean(novelId && enabled && serials.length > 0),
  });
}

export function useNovelGlossaries(novelId: string | undefined) {
  return useQuery<GlossaryMap>({
    queryKey: workspaceKeys.glossaries(novelId ?? ""),
    queryFn: () => {
      if (!novelId) throw new Error("Missing novel id");
      return apiFetch<GlossaryMap>(`/novel/${encodeURIComponent(novelId)}/glossaries`);
    },
    enabled: Boolean(novelId),
    staleTime: 30_000,
  });
}

export function useNovelGlossaryDetails(
  novelId: string | undefined,
  language: string,
  enabled = true,
) {
  return useQuery<GlossaryDetails>({
    queryKey: workspaceKeys.glossaryDetails(novelId ?? "", language),
    queryFn: async () => {
      if (!novelId) throw new Error("Missing novel id");
      const query = new URLSearchParams({ language, details: "true" });
      const page = await apiFetch<Record<string, { details?: GlossaryDetails }>>(
        `/novel/${encodeURIComponent(novelId)}/glossaries?${query.toString()}`,
      );
      return page[language]?.details ?? {};
    },
    enabled: Boolean(novelId && language && enabled),
    staleTime: 30_000,
  });
}

export function useNovelGlossaryEntry(
  novelId: string | undefined,
  language: string,
  enabled = true,
) {
  return useQuery<GlossarySnapshot>({
    queryKey: workspaceKeys.glossaryEntry(novelId ?? "", language),
    queryFn: async () => {
      if (!novelId) throw new Error("Missing novel id");
      const query = new URLSearchParams({ language, details: "true" });
      const page = await apiFetch<Record<string, GlossarySnapshot>>(
        `/novel/${encodeURIComponent(novelId)}/glossaries?${query.toString()}`,
      );
      return (
        page[language] ?? {
          terms: {},
          details: {},
          rejected: [],
          rejections: {},
          versions: {},
          locked: [],
          revision: 0,
        }
      );
    },
    enabled: Boolean(novelId && language && enabled),
    staleTime: 30_000,
  });
}

export function useGlossaryImpact(
  novelId: string | undefined,
  language: string,
  enabled = true,
) {
  return useQuery<GlossaryImpact>({
    queryKey: workspaceKeys.glossaryImpact(novelId ?? "", language),
    queryFn: () => {
      if (!novelId) throw new Error("Missing novel id");
      return apiFetch<GlossaryImpact>(
        `/novel/${encodeURIComponent(novelId)}/glossary/impact?language=${encodeURIComponent(
          language,
        )}`,
      );
    },
    enabled: Boolean(novelId && language && enabled),
    staleTime: 15_000,
  });
}

export function useGlossaryJob(novelId: string | undefined, language: string) {
  return useQuery<Job | null>({
    queryKey: workspaceKeys.glossaryJob(novelId ?? "", language),
    queryFn: () => {
      if (!novelId) throw new Error("Missing novel id");
      return apiFetch<Job | null>(
        `/novel/${encodeURIComponent(novelId)}/glossary/job?language=${encodeURIComponent(language)}`,
      );
    },
    enabled: Boolean(novelId && language),
    refetchInterval: (query) => {
      const job = query.state.data;
      return job && !job.is_done ? 2_500 : false;
    },
  });
}

export function useNovelArtifacts(novelId: string | undefined) {
  return useQuery<Artifact[]>({
    queryKey: workspaceKeys.artifacts(novelId ?? ""),
    queryFn: async () => {
      if (!novelId) throw new Error("Missing novel id");
      const page = await apiFetch<{ items: Artifact[] }>(
        `/artifacts?novel_id=${encodeURIComponent(novelId)}&limit=100`,
      );
      return page.items;
    },
    enabled: Boolean(novelId),
    staleTime: 10_000,
  });
}

/**
 * Artifacts produced by a job or by any of its child jobs, newest first.
 * Artifact rows point at the job that wrote them, so a batch parent has to be
 * matched through its children.
 */
export function useArtifactsForJobs(jobIds: string[], novelId?: string | null) {
  const ids = [...new Set(jobIds.filter(Boolean))].sort();
  const key = ids.join(",");
  return useQuery<Artifact[]>({
    queryKey: ["artifacts", "jobs", key, novelId ?? ""],
    queryFn: async () => {
      const collected: Artifact[] = [];
      if (novelId) {
        const page = await apiFetch<{ items: Artifact[] }>(
          `/artifacts?novel_id=${encodeURIComponent(novelId)}&limit=100`,
        );
        collected.push(...page.items);
      } else {
        for (const id of ids) {
          const page = await apiFetch<{ items: Artifact[] }>(
            `/artifacts?job_id=${encodeURIComponent(id)}&limit=20`,
          );
          collected.push(...page.items);
        }
      }
      const wanted = new Set(ids);
      return collected
        .filter((artifact) => artifact.job_id != null && wanted.has(artifact.job_id))
        .sort((left, right) => (right.updated_at ?? 0) - (left.updated_at ?? 0));
    },
    enabled: ids.length > 0,
    staleTime: 10_000,
  });
}

/**
 * Files written by this exact job. Only artifact and narration jobs write
 * artifacts themselves — a novel or volume job leaves that to a child — so the
 * caller enables this only for those types to keep the queue from firing a
 * request per row.
 */
export function useJobArtifacts(jobId: string | undefined, enabled = true) {
  return useQuery<Artifact[]>({
    queryKey: ["artifacts", "job", jobId ?? ""],
    queryFn: async () => {
      if (!jobId) throw new Error("Missing job id");
      const page = await apiFetch<{ items: Artifact[] }>(
        `/artifacts?job_id=${encodeURIComponent(jobId)}&limit=20`,
      );
      return page.items.filter((artifact) => artifact.is_available && artifact.output_file);
    },
    enabled: Boolean(jobId) && enabled,
    staleTime: 15_000,
  });
}

export function useNovelRecommended(novelId: string | undefined) {
  return useQuery<Novel[]>({
    queryKey: workspaceKeys.recommended(novelId ?? ""),
    queryFn: () => {
      if (!novelId) throw new Error("Missing novel id");
      return apiFetch<Novel[]>(`/novel/${encodeURIComponent(novelId)}/recommended?limit=8`);
    },
    enabled: Boolean(novelId),
    staleTime: 60_000,
    retry: false,
  });
}

export function useEnabledFormats() {
  return useQuery<string[]>({
    queryKey: workspaceKeys.formats,
    queryFn: () => apiFetch<string[]>("/artifact/enabled-formats"),
    staleTime: 60_000,
  });
}

function seedJob(client: ReturnType<typeof useQueryClient>, job: Job) {
  if (job.id) client.setQueryData(jobKeys.detail(job.id), job);
  void client.invalidateQueries({ queryKey: jobKeys.all });
}

function seedGlossaryJob(
  client: ReturnType<typeof useQueryClient>,
  novelId: string,
  language: string,
  job: Job,
) {
  client.setQueryData(workspaceKeys.glossaryJob(novelId, language), job);
}

export function useFetchMissingChapters(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<Job>("/job/create/fetch-missing", {
        method: "POST",
        json: { novel_id: novelId },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useFetchChapters() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (chapters: string[]) =>
      apiFetch<Job>("/job/create/fetch-chapters", {
        method: "POST",
        json: { chapters },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useFetchLatest(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<Job>("/job/create/fetch-latest", {
        method: "POST",
        json: { novel_id: novelId },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useTranslateNovelDetails(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: { language: string }) =>
      apiFetch<Job>("/job/create/translate-novels", {
        method: "POST",
        json: { novel_ids: [novelId], language: vars.language, full: false },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useTranslateChapters() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: { chapters: string[]; language: string }) =>
      apiFetch<Job>("/job/create/translate-chapters", {
        method: "POST",
        json: { chapters: vars.chapters, language: vars.language },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useBuildGlossary(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: GlossaryBuildOptions) =>
      apiFetch<Job>("/job/create/build-glossary", {
        method: "POST",
        json: {
          novel_id: novelId,
          language: vars.language,
          chapter_limit: vars.chapter_limit ?? 0,
          details_only: vars.details_only ?? false,
          extractor: vars.extractor ?? "jieba",
          ngram_min_freq: vars.ngram_min_freq ?? 2,
          max_candidates: vars.max_candidates,
          min_frequency: vars.min_frequency ?? 1,
          model: vars.model || null,
        },
      }),
    onSuccess: (job, vars) => {
      seedJob(client, job);
      seedGlossaryJob(client, novelId, vars.language, job);
    },
  });
}

export function usePreviewGlossary(novelId: string) {
  return useMutation({
    mutationFn: (vars: Omit<GlossaryBuildOptions, "details_only" | "model">) =>
      apiFetch<GlossaryPreview>(
        `/novel/${encodeURIComponent(novelId)}/glossary/preview?language=${encodeURIComponent(
          vars.language,
        )}`,
        {
          method: "POST",
          json: {
            chapter_limit: vars.chapter_limit ?? 0,
            extractor: vars.extractor ?? "jieba",
            ngram_min_freq: vars.ngram_min_freq ?? 2,
            max_candidates: vars.max_candidates,
            min_frequency: vars.min_frequency ?? 1,
          },
        },
      ),
  });
}

export function useSaveGlossary(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: { language: string; terms: Record<string, string>; revision: number }) =>
      apiFetch<Record<string, string>>(
        `/novel/${encodeURIComponent(novelId)}/glossary?language=${encodeURIComponent(
          vars.language,
        )}&revision=${vars.revision}`,
        { method: "PUT", json: vars.terms },
      ),
    onSuccess: (terms, vars) => {
      client.setQueryData<GlossaryMap>(workspaceKeys.glossaries(novelId), (current) => ({
        ...(current ?? {}),
        [vars.language]: terms,
      }));
      void client.invalidateQueries({ queryKey: workspaceKeys.glossaries(novelId) });
      void client.invalidateQueries({
        queryKey: workspaceKeys.glossaryDetails(novelId, vars.language),
      });
      void client.invalidateQueries({
        queryKey: workspaceKeys.glossaryEntry(novelId, vars.language),
      });
      void client.invalidateQueries({
        queryKey: workspaceKeys.glossaryImpact(novelId, vars.language),
      });
    },
  });
}

export function useSetGlossaryLock(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: { language: string; source: string; locked: boolean; revision: number }) =>
      apiFetch<GlossarySnapshot>(
        `/novel/${encodeURIComponent(novelId)}/glossary/lock?language=${encodeURIComponent(
          vars.language,
        )}`,
        {
          method: "POST",
          json: { source: vars.source, locked: vars.locked, revision: vars.revision },
        },
      ),
    onSuccess: (entry, vars) => {
      client.setQueryData(workspaceKeys.glossaryEntry(novelId, vars.language), entry);
    },
  });
}

export function useAllowRejectedGlossary(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: { language: string; term: string; revision: number }) =>
      apiFetch<GlossarySnapshot>(
        `/novel/${encodeURIComponent(novelId)}/glossary/rejected/allow?language=${encodeURIComponent(
          vars.language,
        )}`,
        { method: "POST", json: { term: vars.term, revision: vars.revision } },
      ),
    onSuccess: (entry, vars) => {
      client.setQueryData(workspaceKeys.glossaryEntry(novelId, vars.language), entry);
    },
  });
}

export function useMergeGlossary(novelId: string) {
  return useMutation({
    mutationFn: (vars: {
      language: string;
      source: string;
      target: string;
      revision: number;
    }) =>
      apiFetch<GlossaryMergeResult>(
        `/novel/${encodeURIComponent(novelId)}/glossary/merge?language=${encodeURIComponent(
          vars.language,
        )}`,
        {
          method: "POST",
          json: { source: vars.source, target: vars.target, revision: vars.revision },
        },
      ),
  });
}

export function useExportGlossary(novelId: string) {
  return useMutation({
    mutationFn: async (vars: { language: string }) => {
      const text = await apiFetch<string>(
        `/novel/${encodeURIComponent(novelId)}/glossary/export?language=${encodeURIComponent(
          vars.language,
        )}`,
      );
      // `Response.text()` drops the BOM, so add it back for spreadsheet apps.
      const body = `\ufeff${text.replace(/^\ufeff/, "")}`;
      const blob = new Blob([body], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `glossary-${novelId}-${vars.language}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      return text;
    },
  });
}

export function useImportGlossary(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: { language: string; csv: string; revision: number }) =>
      apiFetch<GlossaryImportResult>(
        `/novel/${encodeURIComponent(novelId)}/glossary/import?language=${encodeURIComponent(
          vars.language,
        )}&revision=${vars.revision}`,
        {
          method: "POST",
          body: vars.csv,
          headers: { "Content-Type": "text/csv; charset=utf-8" },
        },
      ),
    onSuccess: (_result, vars) => {
      void client.invalidateQueries({
        queryKey: workspaceKeys.glossaryEntry(novelId, vars.language),
      });
      void client.invalidateQueries({ queryKey: workspaceKeys.glossaries(novelId) });
      void client.invalidateQueries({
        queryKey: workspaceKeys.glossaryImpact(novelId, vars.language),
      });
    },
  });
}

export function useMakeArtifact(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: { format: string; language?: string | null }) =>
      apiFetch<Job>("/job/create/make-artifacts", {
        method: "POST",
        json: {
          novel_id: novelId,
          formats: [vars.format],
          ...(vars.language ? { language: vars.language } : {}),
        },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useDeleteNovel(novelId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<boolean>(`/novel/${encodeURIComponent(novelId)}`, { method: "DELETE" }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["novels"] });
      void client.invalidateQueries({ queryKey: ["libraries"] });
      void client.invalidateQueries({ queryKey: ["read-history"] });
      void client.invalidateQueries({ queryKey: workspaceKeys.all });
    },
  });
}

export function useFetchChapter() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (chapterId: string) =>
      apiFetch<Job>(`/chapter/${encodeURIComponent(chapterId)}/fetch`),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useTranslateChapter() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: { chapterId: string; language: string }) =>
      apiFetch<Job>(
        `/chapter/${encodeURIComponent(vars.chapterId)}/translate?language=${encodeURIComponent(vars.language)}`,
      ),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useSummarizeChapter() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: {
      chapterId: string;
      profile?: string;
      language?: string;
      redo?: boolean;
    }) =>
      apiFetch<Job>("/job/create/summarize", {
        method: "POST",
        json: {
          chapters: [vars.chapterId],
          profiles: vars.profile ? [vars.profile] : [],
          ...(vars.language ? { target_language: vars.language } : {}),
          chapters_per_request: 1,
          redo: Boolean(vars.redo),
        },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useNarrateChapter() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: {
      chapterId: string;
      source?: "full" | "summary";
      profile?: string;
      language?: string;
      voice?: string | null;
    }) =>
      apiFetch<Job>("/job/create/narrate", {
        method: "POST",
        json: {
          chapters: [vars.chapterId],
          sources: [vars.source ?? "full"],
          profiles: vars.profile ? [vars.profile] : [],
          ...(vars.language ? { target_language: vars.language } : {}),
          ...(vars.voice ? { voice: vars.voice } : {}),
        },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useSummarizeChapters() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: {
      chapters: string[];
      profile?: string;
      language?: string;
      redo?: boolean;
    }) =>
      apiFetch<Job>("/job/create/summarize", {
        method: "POST",
        json: {
          chapters: vars.chapters,
          profiles: vars.profile ? [vars.profile] : [],
          ...(vars.language ? { target_language: vars.language } : {}),
          chapters_per_request: 1,
          redo: Boolean(vars.redo),
        },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}

export function useNarrateChapters() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: { chapters: string[]; language?: string }) =>
      apiFetch<Job>("/job/create/narrate", {
        method: "POST",
        json: {
          chapters: vars.chapters,
          sources: ["full"],
          ...(vars.language ? { target_language: vars.language } : {}),
        },
      }),
    onSuccess: (job) => seedJob(client, job),
  });
}
