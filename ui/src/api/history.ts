import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { components } from "@/api/schema";

export type ReadHistoryNovel = components["schemas"]["ReadHistoryNovel"];
export type ReadHistoryPage = components["schemas"]["Paginated_ReadHistoryNovel_"];

export type HistoryListParams = {
  limit: number;
  offset: number;
};

export const historyKeys = {
  list: (params: HistoryListParams) => ["read-history", "list", params] as const,
};

export function useReadHistory(params: HistoryListParams) {
  return useQuery<ReadHistoryPage>({
    queryKey: historyKeys.list(params),
    queryFn: () => {
      const query = new URLSearchParams({
        limit: String(params.limit),
        offset: String(params.offset),
      });
      return apiFetch<ReadHistoryPage>(`/read-history?${query.toString()}`);
    },
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });
}

export function useMarkChapterRead() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (chapterId: string) =>
      apiFetch<boolean>(`/read-history/add/${encodeURIComponent(chapterId)}`, {
        method: "POST",
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["read-history"] });
    },
  });
}
