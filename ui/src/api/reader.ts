import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { Artifact } from "@/api/novelWorkspace";
import type { components } from "@/api/schema";
import { READER_LANGUAGE } from "@/lib/reader";

export type ReadChapter = components["schemas"]["ReadChapterResponse"];

export type ReaderSummary = {
  id: string;
  profile: string;
  language: string;
  summary_words: number;
  word_count: number;
  model: string;
  is_available: boolean;
  stale?: boolean;
  extra?: {
    source_language?: string;
    translated?: boolean;
    target_words?: number[];
    [key: string]: unknown;
  } | null;
};

export type ReaderNarration = {
  id: string;
  source: string;
  profile: string;
  language: string;
  voice: string;
  duration: number;
};

export type ReaderNarrationEntry = {
  narration: ReaderNarration;
  audio: Artifact | null;
  srt: Artifact | null;
};

export type ReaderSummaryDetail = {
  summary: ReaderSummary;
  content: string;
};

export type ChapterSource = "translated" | "native";

export const CHAPTER_CONTENT_STALE_MS = 30_000;

export const readerKeys = {
  all: ["reader"] as const,
  content: (chapterId: string, source: ChapterSource | null) =>
    ["reader", "content", chapterId, source] as const,
  summaries: (chapterId: string, language: string) =>
    ["reader", "summaries", chapterId, language] as const,
  summary: (summaryId: string) => ["reader", "summary", summaryId] as const,
  narrations: (chapterId: string, language: string) =>
    ["reader", "narrations", chapterId, language] as const,
};

export function fetchChapterRead(
  chapterId: string,
  source: ChapterSource,
): Promise<ReadChapter> {
  const query = new URLSearchParams({ auto_fetch: "false" });
  if (source === "translated") query.set("language", READER_LANGUAGE);
  return apiFetch<ReadChapter>(
    `/chapter/${encodeURIComponent(chapterId)}/read?${query.toString()}`,
  );
}

export function useChapterRead(chapterId: string | undefined, source: ChapterSource | null) {
  return useQuery<ReadChapter>({
    queryKey: readerKeys.content(chapterId ?? "", source),
    queryFn: () => {
      if (!chapterId || !source) throw new Error("Missing chapter source");
      return fetchChapterRead(chapterId, source);
    },
    enabled: Boolean(chapterId && source),
    staleTime: CHAPTER_CONTENT_STALE_MS,
    retry: 1,
  });
}

export function useChapterSummaries(chapterId: string | undefined, language: string) {
  return useQuery<ReaderSummary[]>({
    queryKey: readerKeys.summaries(chapterId ?? "", language),
    queryFn: async () => {
      if (!chapterId) throw new Error("Missing chapter id");
      const rows = await apiFetch<ReaderSummary[]>(
        `/assist/summaries/chapter/${encodeURIComponent(chapterId)}?language=${encodeURIComponent(language)}`,
      );
      return rows.filter((row) => row.is_available);
    },
    enabled: Boolean(chapterId),
    staleTime: 15_000,
  });
}

export function useChapterNarrations(chapterId: string | undefined, language: string) {
  return useQuery<ReaderNarrationEntry[]>({
    queryKey: readerKeys.narrations(chapterId ?? "", language),
    queryFn: () => {
      if (!chapterId) throw new Error("Missing chapter id");
      return apiFetch<ReaderNarrationEntry[]>(
        `/assist/narrations/chapter/${encodeURIComponent(chapterId)}?language=${encodeURIComponent(language)}`,
      );
    },
    enabled: Boolean(chapterId),
    staleTime: 15_000,
  });
}

export function useSummaryDetail(summaryId: string | undefined, enabled: boolean) {
  return useQuery<ReaderSummaryDetail>({
    queryKey: readerKeys.summary(summaryId ?? ""),
    queryFn: () => {
      if (!summaryId) throw new Error("Missing summary id");
      return apiFetch<ReaderSummaryDetail>(`/assist/summary/${encodeURIComponent(summaryId)}`);
    },
    enabled: Boolean(summaryId) && enabled,
    staleTime: 60_000,
  });
}
