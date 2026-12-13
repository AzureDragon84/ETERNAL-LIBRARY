import type { Job } from "@/api/jobs";

import { getToken } from "@/auth/token";

/**
 * The reader translates and narrates to English only, as the legacy reader
 * did. The API still takes a language so future targets do not need a route
 * change.
 */
export const READER_LANGUAGE = "en";
export const READER_LANGUAGE_LABEL = "English";
export const DEFAULT_VOICE = "en-US-AndrewNeural";

/** `/read/{novel id or slug}` and optionally `/read/{novel}/{serial}`. */
export function readerPath(
  novelId: string,
  serial?: number | null,
  search?: string,
): string {
  const base = `/read/${encodeURIComponent(novelId)}`;
  const path = serial && serial > 0 ? `${base}/${serial}` : base;
  const query = search?.replace(/^\?/, "") ?? "";
  return query ? `${path}?${query}` : path;
}

/**
 * Audio and subtitle files live under the token-gated `/static` mount, which
 * accepts the bearer token as a query parameter for browser media requests.
 */
export function staticFileUrl(path: string): string {
  const clean = String(path || "")
    .split("/")
    .map((part) => encodeURIComponent(part))
    .join("/");
  return `/static/${clean}?token=${encodeURIComponent(getToken() ?? "")}`;
}

export function baseLanguage(code?: string | null): string {
  return String(code ?? "")
    .trim()
    .toLowerCase()
    .split("-")[0];
}

export function audioKeyOf(entry: {
  narration: { source: string; profile: string };
}): string {
  return entry.narration.source === "summary" ? `summary:${entry.narration.profile}` : "full";
}

/** Browsers only accept WebVTT tracks; the narration export is SRT. */
export function srtToVtt(srt: string): string {
  return (
    "WEBVTT\n\n" +
    srt
      .replace(/\r/g, "")
      .replace(/(\d{2}:\d{2}:\d{2}),(\d{3})/g, "$1.$2")
  );
}

type ChapterRef = { id: string; serial: number };

/** A job needs attention when it failed outright or lost chapters mid-run. */
export function jobFailed(job: Pick<Job, "status" | "failed" | "error">): boolean {
  return job.status === 3 || job.failed > 0 || Boolean(job.error);
}

/** Serials the legacy jobs drawer listed for a failed batch or chapter job. */
export function failedChapterSerials(
  job: Pick<Job, "status" | "failed" | "error" | "extra">,
  chapters: ChapterRef[],
): number[] {
  const extra = job.extra ?? {};
  if (Array.isArray(extra.summary_failed) && extra.summary_failed.length) {
    return extra.summary_failed.filter((value): value is number => typeof value === "number");
  }
  if (!jobFailed(job)) return [];
  if (typeof extra.chapter_serial === "number") return [extra.chapter_serial];
  if (Array.isArray(extra.chapter_ids)) {
    return extra.chapter_ids
      .map((id) => chapters.find((chapter) => chapter.id === id)?.serial)
      .filter((serial): serial is number => typeof serial === "number");
  }
  return [];
}

export function jobHasChildren(job: Pick<Job, "extra" | "total">): boolean {
  const ids = job.extra?.chapter_ids;
  return (Array.isArray(ids) && ids.length > 1) || job.total > 1;
}
