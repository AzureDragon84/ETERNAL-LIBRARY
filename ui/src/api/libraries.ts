import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { components } from "@/api/schema";

export type Library = components["schemas"]["Library"];
export type LibraryPage = components["schemas"]["Paginated_Library_"];
export type LibraryNovelPage = components["schemas"]["Paginated_Novel_"];
export type LibraryScope = "mine" | "public" | "all";

export type LibraryListParams = {
  query?: string;
  limit?: number;
  offset?: number;
};

function listKey(scope: LibraryScope, params: LibraryListParams) {
  return {
    scope,
    query: params.query?.trim() || null,
    limit: params.limit ?? 20,
    offset: params.offset ?? 0,
  };
}

export const libraryKeys = {
  all: ["libraries"] as const,
  list: (scope: LibraryScope, params: LibraryListParams) =>
    ["libraries", "list", listKey(scope, params)] as const,
  myAll: ["libraries", "my-all"] as const,
  detail: (libraryId: string) => ["libraries", "detail", libraryId] as const,
  novels: (libraryId: string, params: { limit: number; offset: number }) =>
    ["libraries", "novels", libraryId, params] as const,
};

function scopePath(scope: LibraryScope) {
  if (scope === "public") return "/library/public";
  if (scope === "all") return "/library/all";
  return "/library/my";
}

async function listLibraries(
  scope: LibraryScope,
  params: LibraryListParams,
): Promise<LibraryPage> {
  const key = listKey(scope, params);
  const queryParams = new URLSearchParams();
  queryParams.set("limit", String(key.limit));
  queryParams.set("offset", String(key.offset));
  if (key.query) queryParams.set("query", key.query);
  return apiFetch<LibraryPage>(`${scopePath(scope)}?${queryParams.toString()}`);
}

export function useLibraries(
  scope: LibraryScope,
  params: LibraryListParams,
  enabled = true,
) {
  return useQuery<LibraryPage>({
    queryKey: libraryKeys.list(scope, params),
    queryFn: () => listLibraries(scope, params),
    enabled,
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });
}

export function useMyLibraries(enabled = true) {
  return useQuery<Library[]>({
    queryKey: libraryKeys.myAll,
    // The picker must offer every library, but the list endpoint caps `limit`
    // at 100 while an account can hold more than that; walk the pages.
    queryFn: async () => {
      const items: Library[] = [];
      for (;;) {
        const page = await listLibraries("mine", { limit: 100, offset: items.length });
        items.push(...page.items);
        if (items.length >= page.total || page.items.length === 0) return items;
      }
    },
    enabled,
    staleTime: 15_000,
  });
}

export function useLibrary(libraryId: string | undefined) {
  return useQuery<Library>({
    queryKey: libraryKeys.detail(libraryId ?? ""),
    queryFn: () => {
      if (!libraryId) throw new Error("Missing library id");
      return apiFetch<Library>(`/library/${libraryId}`);
    },
    enabled: Boolean(libraryId),
  });
}

export function useLibraryNovels(
  libraryId: string | undefined,
  params: { limit: number; offset: number },
) {
  return useQuery<LibraryNovelPage>({
    queryKey: libraryKeys.novels(libraryId ?? "", params),
    queryFn: () => {
      if (!libraryId) throw new Error("Missing library id");
      return apiFetch<LibraryNovelPage>(`/library/${libraryId}/novels?${new URLSearchParams({
        limit: String(params.limit),
        offset: String(params.offset),
      }).toString()}`);
    },
    enabled: Boolean(libraryId),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });
}

function refreshLibraries(client: ReturnType<typeof useQueryClient>, libraryId?: string) {
  void client.invalidateQueries({ queryKey: libraryKeys.all });
  if (libraryId) void client.invalidateQueries({ queryKey: libraryKeys.detail(libraryId) });
}

export type CreateLibraryVars = {
  name: string;
  description?: string | null;
  is_public: boolean;
};

export function useCreateLibrary() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: CreateLibraryVars) =>
      apiFetch<Library>("/library", { method: "POST", json: vars }),
    onSuccess: () => refreshLibraries(client),
  });
}

export type UpdateLibraryVars = CreateLibraryVars;

export function useUpdateLibrary() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ libraryId, ...vars }: UpdateLibraryVars & { libraryId: string }) =>
      apiFetch<Library>(`/library/${libraryId}`, { method: "PATCH", json: vars }),
    onSuccess: (_library, vars) => refreshLibraries(client, vars.libraryId),
  });
}

export function useDeleteLibrary() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (libraryId: string) =>
      apiFetch<boolean>(`/library/${libraryId}`, { method: "DELETE" }),
    onSuccess: (_result, libraryId) => refreshLibraries(client, libraryId),
  });
}

export type LibraryNovelVars = { libraryId: string; novelId: string };

export function useAddNovelToLibrary() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ libraryId, novelId }: LibraryNovelVars) =>
      apiFetch<boolean>(`/library/${libraryId}/novel/${novelId}`, { method: "PUT" }),
    onSuccess: (_result, vars) => refreshLibraries(client, vars.libraryId),
  });
}

export function useRemoveNovelFromLibrary() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ libraryId, novelId }: LibraryNovelVars) =>
      apiFetch<boolean>(`/library/${libraryId}/novel/${novelId}`, { method: "DELETE" }),
    onSuccess: (_result, vars) => refreshLibraries(client, vars.libraryId),
  });
}
