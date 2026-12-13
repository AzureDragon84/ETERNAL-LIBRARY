import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import { jobKeys, type Job } from "@/api/jobs";
import type { components } from "@/api/schema";

export type Volume = components["schemas"]["Volume"];
export type Chapter = components["schemas"]["Chapter"];
export type ChapterPage = components["schemas"]["Paginated_Chapter_"];

export type ChapterListParams = {
  limit: number;
  offset: number;
};

export const volumeKeys = {
  all: ["volumes"] as const,
  detail: (volumeId: string) => ["volumes", "detail", volumeId] as const,
  chapters: (volumeId: string, params: ChapterListParams) =>
    ["volumes", "chapters", volumeId, params] as const,
};

export function useVolume(volumeId: string | undefined) {
  return useQuery<Volume>({
    queryKey: volumeKeys.detail(volumeId ?? ""),
    queryFn: () => {
      if (!volumeId) throw new Error("Missing volume id");
      return apiFetch<Volume>(`/volume/${volumeId}`);
    },
    enabled: Boolean(volumeId),
  });
}

export function useVolumeChapters(volumeId: string | undefined, params: ChapterListParams) {
  return useQuery<ChapterPage>({
    queryKey: volumeKeys.chapters(volumeId ?? "", params),
    queryFn: () => {
      if (!volumeId) throw new Error("Missing volume id");
      const query = new URLSearchParams({
        limit: String(params.limit),
        offset: String(params.offset),
      });
      return apiFetch<ChapterPage>(`/volume/${volumeId}/chapters?${query.toString()}`);
    },
    enabled: Boolean(volumeId),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });
}

export function useFetchVolume() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (volumeId: string) => apiFetch<Job>(`/volume/${volumeId}/fetch`),
    onSuccess: (job) => {
      if (job.id) client.setQueryData(jobKeys.detail(job.id), job);
      void client.invalidateQueries({ queryKey: jobKeys.all });
    },
  });
}
