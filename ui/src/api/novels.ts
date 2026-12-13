import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { components } from "@/api/schema";

export type Novel = components["schemas"]["Novel"];
export type NovelSort = components["schemas"]["NovelSort"];
export type NovelPage = components["schemas"]["Paginated_Novel_"];

export type NovelListParams = {
  search?: string;
  domain?: string;
  language?: string;
  displayLanguage?: string;
  tags?: string[];
  manga?: boolean;
  mtl?: boolean;
  minChapters?: number;
  sort?: NovelSort;
  limit?: number;
  offset?: number;
};

function listKey(params: NovelListParams) {
  return {
    search: params.search?.trim() || null,
    domain: params.domain || null,
    language: params.language || null,
    displayLanguage: params.displayLanguage || null,
    tags: params.tags?.filter(Boolean).sort() ?? [],
    manga: params.manga ?? false,
    mtl: params.mtl ?? false,
    minChapters: params.minChapters ?? 0,
    sort: params.sort ?? "updated",
    limit: params.limit ?? 24,
    offset: params.offset ?? 0,
  };
}

export const novelKeys = {
  all: ["novels"] as const,
  list: (params: NovelListParams) => ["novels", "list", listKey(params)] as const,
  domains: ["novels", "domains"] as const,
  tags: ["novels", "tags"] as const,
};

async function listNovels(params: NovelListParams): Promise<NovelPage> {
  const key = listKey(params);
  const query = new URLSearchParams();
  query.set("limit", String(key.limit));
  query.set("offset", String(key.offset));
  query.set("sort", key.sort);
  if (key.search) query.set("search", key.search);
  if (key.domain) query.set("domain", key.domain);
  if (key.language) query.set("language", key.language);
  if (key.displayLanguage) query.set("display_language", key.displayLanguage);
  if (key.manga) query.set("manga", "true");
  if (key.mtl) query.set("mtl", "true");
  if (key.minChapters > 0) query.set("min_chapters", String(key.minChapters));
  for (const tag of key.tags) query.append("tags", tag);
  return apiFetch<NovelPage>(`/novels?${query.toString()}`);
}

export function useNovels(params: NovelListParams = {}, enabled = true) {
  return useQuery<NovelPage>({
    queryKey: novelKeys.list(params),
    queryFn: () => listNovels(params),
    enabled,
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });
}

export function useNovelDomains() {
  return useQuery<Record<string, number>>({
    queryKey: novelKeys.domains,
    queryFn: () => apiFetch<Record<string, number>>("/novel/domains"),
    staleTime: 60_000,
  });
}

export function useNovelTags() {
  return useQuery<Record<string, number>>({
    queryKey: novelKeys.tags,
    queryFn: () => apiFetch<Record<string, number>>("/novel/tags"),
    staleTime: 60_000,
  });
}
