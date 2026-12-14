import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { TranslationEstimate } from "@/api/novelWorkspace";

export type LlmProvider = "gemini" | "fake";
export type LlmWindow = "minute" | "hour" | "day" | "week";

export type LlmKey = {
  name: string;
  project: string;
  key: string;
  source: "env" | "file";
  /** ISO time until which the project is paused; empty when it is active. */
  disabled_until?: string;
  /** Why the key is paused, e.g. the provider quota message. */
  note?: string;
  /** True for an old AIza key; the pool ignores it. */
  retired?: boolean;
};

export type LlmKeysResponse = {
  provider: LlmProvider;
  keys: LlmKey[];
  projects: Record<string, string[]>;
};

export type LlmAddKeysResponse = {
  added: string[];
  duplicates: number;
  invalid: number;
  /** Old AIza keys that were skipped. */
  retired: number;
  total: number;
};

export type LlmTestResponse = {
  ok: boolean;
  fake?: boolean;
  key?: string;
  model?: string;
  text?: string;
  tokens?: number;
  error?: string;
};

export type LlmTaskLimits = {
  model: string;
  rpm: number;
  tpm: number;
  rpd: number;
  max_output_tokens?: number;
};

export type LlmTaskUsage = {
  model: string;
  rpm: number;
  tpm: number;
  rpd: number;
  used_today: number;
  requests_last_minute: number;
  tokens_last_minute: number;
  cooldown_seconds: number;
};

export type LlmPoolUnit = {
  project: string;
  keys: Array<{
    name: string;
    key: string;
    disabled: boolean;
    disabled_until?: string;
    note?: string;
  }>;
  tasks: Record<string, LlmTaskUsage>;
  buckets: LlmTaskUsage[];
};

export type LlmPoolResponse = {
  provider: LlmProvider;
  units: LlmPoolUnit[];
  limits: Partial<Record<"translate" | "summary", LlmTaskLimits>>;
};

export type LlmThreads = {
  workers: { configured: number; active: number };
  jobs: {
    running: number;
    by_type: Record<string, number>;
    domains: Record<string, number>;
    caps?: Record<string, number>;
  };
  requests: {
    in_flight: number;
    waiting?: number;
    peak: number;
    by_task: Record<string, number>;
  };
};

export type LlmModel = {
  id: string;
  label: string;
  rpm: number;
  tpm: number;
  rpd: number;
  context: number;
  max_output: number;
  thinking: boolean;
  thinking_budget_zero: boolean;
  default_for: string[];
  safe: { rpm: number; tpm: number; rpd: number };
};

export type LlmModelsResponse = {
  models: LlmModel[];
  defaults: { translate: string; summary: string };
  selected: { translate: string; summary: string };
  factors: { rpm: number; tpm: number; rpd: number };
};

export type LlmSummaryProfile = {
  name: string;
  min_pct: number;
  max_pct: number;
  min_words: number;
  max_words: number;
};

export type LlmProfilesResponse = {
  profiles: LlmSummaryProfile[];
  summary_chapters_per_request: number;
  request_token_budget: number;
  target_language: string;
  narration: { voice: string; system_voice: string; rate: string; pitch: string };
};

export type LlmEstimateRequest = {
  novel_id: string;
  chapter_serials: number[];
  operation: "translate" | "summary";
  model?: string | null;
  profile?: string | null;
  chapters_per_request?: number | null;
  target_language?: string | null;
};

export type LlmEstimateResponse = TranslationEstimate;

export type LlmMeter = {
  used: number;
  cap: number;
  note?: string;
};

export type LlmAggregate = {
  projects: number;
  models: string[];
  rpm: LlmMeter;
  tpm: LlmMeter;
  rpd: LlmMeter;
  total_tokens: number;
  errors: number;
};

export type LlmLedgerBucket = {
  project: string;
  model: string;
  tasks: string[];
  requests: number;
  prompt_tokens: number;
  output_tokens: number;
  total_tokens: number;
  errors: number;
  p95_latency_ms: number | null;
  rpm: LlmMeter;
  tpm: LlmMeter;
  rpd: LlmMeter;
  cooldown_seconds: number;
};

export type LlmRecentRequest = {
  ts: number;
  day: string;
  project: string;
  model: string;
  task: string;
  novel_id: string;
  chapter_serial: number;
  job_id: string;
  status: string;
  latency_ms: number;
  prompt_tokens: number;
  output_tokens: number;
  thought_tokens: number;
  total_tokens: number;
  reserved_tokens: number;
  error_class: string;
};

export type LlmLedger = {
  day: string;
  window: LlmWindow;
  projects: string[];
  buckets: LlmLedgerBucket[];
  aggregate: LlmAggregate;
  recent: LlmRecentRequest[];
};

type QueryOptions = {
  enabled?: boolean;
  refetchInterval?: number | false;
};

const llmRoot = ["admin", "llm"] as const;

export const llmQueryKeys = {
  all: llmRoot,
  keys: [...llmRoot, "keys"] as const,
  pool: [...llmRoot, "pool"] as const,
  models: [...llmRoot, "models"] as const,
  profiles: [...llmRoot, "profiles"] as const,
  ledger: (window: LlmWindow) => [...llmRoot, "ledger", window] as const,
  threads: [...llmRoot, "threads"] as const,
};

function invalidateLlm(client: ReturnType<typeof useQueryClient>) {
  void client.invalidateQueries({ queryKey: llmQueryKeys.all });
}

export function useLlmKeys(options: QueryOptions = {}) {
  return useQuery<LlmKeysResponse>({
    queryKey: llmQueryKeys.keys,
    queryFn: () => apiFetch<LlmKeysResponse>("/admin/llm/keys"),
    staleTime: 10_000,
    enabled: options.enabled,
    refetchInterval: options.refetchInterval,
  });
}

export function useLlmPool(options: QueryOptions = {}) {
  return useQuery<LlmPoolResponse>({
    queryKey: llmQueryKeys.pool,
    queryFn: () => apiFetch<LlmPoolResponse>("/admin/llm/pool"),
    staleTime: 5_000,
    enabled: options.enabled,
    refetchInterval: options.refetchInterval ?? 10_000,
  });
}

export function useLlmThreads(options: QueryOptions = {}) {
  return useQuery<LlmThreads>({
    queryKey: llmQueryKeys.threads,
    queryFn: () => apiFetch<LlmThreads>("/admin/threads"),
    enabled: options.enabled,
    refetchInterval: options.refetchInterval ?? 3_000,
  });
}

export function useLlmModels(enabled = true) {
  return useQuery<LlmModelsResponse>({
    queryKey: llmQueryKeys.models,
    queryFn: () => apiFetch<LlmModelsResponse>("/admin/llm/models"),
    staleTime: 60_000,
    enabled,
  });
}

export function useLlmProfiles(enabled = true) {
  return useQuery<LlmProfilesResponse>({
    queryKey: llmQueryKeys.profiles,
    queryFn: () => apiFetch<LlmProfilesResponse>("/admin/llm/profiles"),
    staleTime: 60_000,
    enabled,
  });
}

export function useLlmEstimate() {
  return useMutation<LlmEstimateResponse, Error, LlmEstimateRequest>({
    mutationFn: (body) =>
      apiFetch<LlmEstimateResponse>("/admin/llm/estimate", {
        method: "POST",
        json: body,
      }),
  });
}

export function useLlmLedger(window: LlmWindow = "day", options: QueryOptions = {}) {
  return useQuery<LlmLedger>({
    queryKey: llmQueryKeys.ledger(window),
    queryFn: () => apiFetch<LlmLedger>(`/admin/llm/ledger?window=${window}`),
    staleTime: 5_000,
    enabled: options.enabled,
    refetchInterval: options.refetchInterval ?? 10_000,
  });
}

export function useAddLlmKeys() {
  const client = useQueryClient();
  return useMutation<LlmAddKeysResponse, Error, string>({
    mutationFn: (text) =>
      apiFetch<LlmAddKeysResponse>("/admin/llm/keys", {
        method: "POST",
        json: { text },
      }),
    onSuccess: () => invalidateLlm(client),
  });
}

export function useDeleteLlmKey() {
  const client = useQueryClient();
  return useMutation<{ removed: boolean }, Error, string>({
    mutationFn: (name) =>
      apiFetch<{ removed: boolean }>(`/admin/llm/keys/${encodeURIComponent(name)}`, {
        method: "DELETE",
      }),
    onSuccess: () => invalidateLlm(client),
  });
}

export function useTestLlmKey() {
  return useMutation<LlmTestResponse, Error, string>({
    mutationFn: (name) =>
      apiFetch<LlmTestResponse>("/admin/llm/test", {
        method: "POST",
        json: { name },
      }),
  });
}
