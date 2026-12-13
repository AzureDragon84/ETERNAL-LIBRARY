import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { components } from "@/api/schema";
import { isActiveJob } from "@/lib/jobs";

export type Job = components["schemas"]["Job"];
export type JobStatusValue = components["schemas"]["JobStatus"];
export type JobTypeValue = components["schemas"]["JobType"];
export type JobsPage = components["schemas"]["Paginated_Job_"];

export type JobListParams = {
  userId?: string;
  status?: JobStatusValue;
  type?: JobTypeValue;
  parentJobId?: string;
  isDone?: boolean;
  limit?: number;
  offset?: number;
};

function listKey(params: JobListParams) {
  return {
    userId: params.userId ?? null,
    status: params.status ?? null,
    type: params.type ?? null,
    parentJobId: params.parentJobId ?? null,
    isDone: params.isDone ?? null,
    limit: params.limit ?? 20,
    offset: params.offset ?? 0,
  };
}

export const jobKeys = {
  all: ["jobs"] as const,
  list: (params: JobListParams) => ["jobs", "list", listKey(params)] as const,
  detail: (jobId: string) => ["job", jobId] as const,
  children: (jobId: string) => ["jobs", "children", jobId] as const,
  active: (userId?: string) => ["jobs", "active", userId ?? "all"] as const,
};

async function listJobs(params: JobListParams): Promise<JobsPage> {
  const key = listKey(params);
  const query = new URLSearchParams();
  query.set("limit", String(key.limit));
  query.set("offset", String(key.offset));
  if (key.userId) query.set("user_id", key.userId);
  if (key.status !== null) query.set("status", String(key.status));
  if (key.type !== null) query.set("type", String(key.type));
  if (key.parentJobId) query.set("parent_job_id", key.parentJobId);
  if (key.isDone !== null) query.set("is_done", String(key.isDone));
  return apiFetch<JobsPage>(`/jobs?${query.toString()}`);
}

export function useJobs(params: JobListParams, enabled = true) {
  return useQuery<JobsPage>({
    queryKey: jobKeys.list(params),
    queryFn: () => listJobs(params),
    enabled,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => {
      const items = query.state.data?.items;
      return items?.some(isActiveJob) ? 2_000 : 15_000;
    },
  });
}

export function useJob(jobId: string | undefined) {
  return useQuery<Job>({
    queryKey: jobKeys.detail(jobId ?? ""),
    queryFn: () => {
      if (!jobId) throw new Error("Missing job id");
      return apiFetch<Job>(`/job/${jobId}`);
    },
    enabled: Boolean(jobId),
    refetchInterval: (query) =>
      query.state.data && isActiveJob(query.state.data) ? 1_500 : false,
  });
}

export function useJobChildren(
  jobId: string | undefined,
  parentIsActive: boolean,
  enabled = true,
) {
  return useQuery<JobsPage>({
    queryKey: jobKeys.children(jobId ?? ""),
    queryFn: () => {
      if (!jobId) throw new Error("Missing job id");
      return listJobs({ parentJobId: jobId, limit: 100 });
    },
    enabled: Boolean(jobId) && enabled,
    placeholderData: keepPreviousData,
    refetchInterval: parentIsActive ? 2_500 : false,
  });
}

export function useActiveJobs(userId?: string) {
  return useQuery<JobsPage>({
    queryKey: jobKeys.active(userId),
    queryFn: () => listJobs({ userId, isDone: false, limit: 100 }),
    refetchInterval: 5_000,
  });
}

function refreshJobQueries(client: ReturnType<typeof useQueryClient>, jobId?: string) {
  void client.invalidateQueries({ queryKey: jobKeys.all });
  if (jobId) void client.invalidateQueries({ queryKey: jobKeys.detail(jobId) });
}

export function useCancelJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) =>
      apiFetch<boolean>(`/job/${jobId}/cancel`, { method: "POST" }),
    onSuccess: (_result, jobId) => refreshJobQueries(client, jobId),
  });
}

export function useReplayJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) =>
      apiFetch<Job>(`/job/${jobId}/replay`, { method: "POST" }),
    onSuccess: (job, jobId) => {
      if (job.id) client.setQueryData(jobKeys.detail(job.id), job);
      refreshJobQueries(client, jobId);
    },
  });
}

export type ExportContent =
  | "original"
  | "translation"
  | "summaries"
  | "audio"
  | "captions"
  | "artifacts";

export type CreateExportVars = {
  novelId: string;
  ranges: string;
  contents: ExportContent[];
  summaryProfiles?: string[];
  language?: string | null;
};

export function useCreateExportJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (vars: CreateExportVars) =>
      apiFetch<Job>("/job/create/export", {
        method: "POST",
        json: {
          novel_id: vars.novelId,
          ranges: vars.ranges,
          contents: vars.contents,
          summary_profiles: vars.summaryProfiles ?? [],
          ...(vars.language ? { language: vars.language } : {}),
        },
      }),
    onSuccess: (job) => {
      if (job.id) client.setQueryData(jobKeys.detail(job.id), job);
      refreshJobQueries(client);
    },
  });
}

export type CreateFetchVars = { urls: string[]; full: boolean };

export function useCreateFetchJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ urls, full }: CreateFetchVars) =>
      apiFetch<Job>("/job/create/fetch-novels", {
        method: "POST",
        json: { urls, full },
      }),
    onSuccess: (job) => {
      if (job.id) client.setQueryData(jobKeys.detail(job.id), job);
      refreshJobQueries(client);
    },
  });
}

export function useCreateSearchJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (query: string) =>
      apiFetch<Job>("/job/create/search-sources", {
        method: "POST",
        json: { query },
      }),
    onSuccess: (job) => {
      if (job.id) client.setQueryData(jobKeys.detail(job.id), job);
      refreshJobQueries(client);
    },
  });
}
