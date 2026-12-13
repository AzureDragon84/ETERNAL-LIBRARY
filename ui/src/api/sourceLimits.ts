import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";

export type SourceRateLimit = {
  domain: string;
  url: string;
  language: string;
  disabled: boolean;
  default_rps: number;
  override_rps: number | null;
  effective_rps: number;
};

export const sourceLimitKeys = {
  all: ["admin", "source-limits"] as const,
};

export function useSourceRateLimits() {
  return useQuery<SourceRateLimit[]>({
    queryKey: sourceLimitKeys.all,
    queryFn: () => apiFetch<SourceRateLimit[]>("/admin/source-limits"),
    staleTime: 15_000,
  });
}

function invalidateLimits(client: ReturnType<typeof useQueryClient>): void {
  void client.invalidateQueries({ queryKey: sourceLimitKeys.all });
}

export function useSetSourceRateLimit() {
  const client = useQueryClient();
  return useMutation<
    SourceRateLimit,
    Error,
    { domain: string; requestsPerSecond: number }
  >({
    mutationFn: ({ domain, requestsPerSecond }) =>
      apiFetch<SourceRateLimit>(`/admin/source-limits/${encodeURIComponent(domain)}`, {
        method: "PUT",
        json: { requests_per_second: requestsPerSecond },
      }),
    onSuccess: () => invalidateLimits(client),
  });
}

export function useResetSourceRateLimit() {
  const client = useQueryClient();
  return useMutation<SourceRateLimit, Error, string>({
    mutationFn: (domain) =>
      apiFetch<SourceRateLimit>(`/admin/source-limits/${encodeURIComponent(domain)}`, {
        method: "DELETE",
      }),
    onSuccess: () => invalidateLimits(client),
  });
}

export function useResetAllSourceRateLimits() {
  const client = useQueryClient();
  return useMutation<number, Error, void>({
    mutationFn: () =>
      apiFetch<number>("/admin/source-limits", {
        method: "DELETE",
      }),
    onSuccess: () => invalidateLimits(client),
  });
}
