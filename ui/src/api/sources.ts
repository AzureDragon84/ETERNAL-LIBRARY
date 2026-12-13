import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { components } from "@/api/schema";

export type SourceItem = components["schemas"]["SourceItem"];
export type SourceDiagnosis = components["schemas"]["SourceDiagnosis"];

export function sourcePath(domain: string, suffix = ""): string {
  return `/source/${encodeURIComponent(domain)}${suffix}`;
}

export const sourceKeys = {
  all: ["sources"] as const,
  list: ["sources", "list"] as const,
  detail: (domain: string) => ["sources", "detail", domain] as const,
  code: (domain: string) => ["sources", "code", domain] as const,
  diagnosis: (domain: string) => ["sources", "diagnosis", domain] as const,
};

export function useSources(includeRejected = true) {
  return useQuery<SourceItem[]>({
    queryKey: [...sourceKeys.list, { includeRejected }],
    queryFn: () =>
      apiFetch<SourceItem[]>(
        `/sources?skip_rejected=${includeRejected ? "false" : "true"}`,
      ),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
}

export function useSource(domain: string | undefined) {
  return useQuery<SourceItem>({
    queryKey: sourceKeys.detail(domain ?? ""),
    queryFn: () => {
      if (!domain) throw new Error("Missing source domain");
      return apiFetch<SourceItem>(sourcePath(domain));
    },
    enabled: Boolean(domain),
    staleTime: 30_000,
  });
}

export function useSourceCode(domain: string | undefined) {
  return useQuery<string>({
    queryKey: sourceKeys.code(domain ?? ""),
    queryFn: () => {
      if (!domain) throw new Error("Missing source domain");
      return apiFetch<string>(sourcePath(domain, "/code"));
    },
    enabled: Boolean(domain),
    staleTime: 60_000,
  });
}

export function useSourceDiagnosis(domain: string | undefined, enabled: boolean) {
  return useQuery<SourceDiagnosis>({
    queryKey: sourceKeys.diagnosis(domain ?? ""),
    queryFn: () => {
      if (!domain) throw new Error("Missing source domain");
      return apiFetch<SourceDiagnosis>(sourcePath(domain, "/diagnosis"));
    },
    enabled: Boolean(domain) && enabled,
    staleTime: 15_000,
  });
}

export function useUpdateSources() {
  const client = useQueryClient();
  return useMutation<number, Error, void>({
    mutationFn: () =>
      apiFetch<number>("/admin/update-sources", {
        method: "POST",
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: sourceKeys.all });
    },
  });
}
