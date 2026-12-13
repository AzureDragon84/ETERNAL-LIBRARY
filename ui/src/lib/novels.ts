import type { Novel, NovelSort } from "@/api/novels";
import { formatCount, relativeTime } from "@/lib/format";
import { languageLabel } from "@/lib/languages";

export const NOVEL_PAGE_SIZE = 24;

export const NOVEL_SORTS: Array<{ value: NovelSort; label: string }> = [
  { value: "updated", label: "Recently updated" },
  { value: "created", label: "Newest additions" },
  { value: "popular", label: "Most read" },
  { value: "chapters", label: "Most chapters" },
  { value: "title_asc", label: "Title A–Z" },
  { value: "title_desc", label: "Title Z–A" },
];

export const NOVEL_MIN_CHAPTERS = [
  { value: 0, label: "Any length" },
  { value: 50, label: "50+ chapters" },
  { value: 200, label: "200+ chapters" },
  { value: 500, label: "500+ chapters" },
  { value: 1000, label: "1,000+ chapters" },
];

export function isNovelSort(value: string | null): value is NovelSort {
  return NOVEL_SORTS.some((sort) => sort.value === value);
}

export function novelId(novel: Pick<Novel, "id">): string {
  return novel.id ?? "";
}

export function novelAuthor(novel: Pick<Novel, "authors">): string | null {
  return novel.authors?.trim() || null;
}

export function novelSynopsis(novel: Pick<Novel, "synopsis">): string | null {
  return novel.synopsis?.trim() || null;
}

export function novelLanguage(novel: Pick<Novel, "language">): string {
  return languageLabel(novel.language);
}

export function novelChapterCount(novel: Pick<Novel, "chapter_count">): string {
  return `${formatCount(novel.chapter_count)} ${novel.chapter_count === 1 ? "chapter" : "chapters"}`;
}

export function novelVolumeCount(novel: Pick<Novel, "volume_count">): string {
  return `${formatCount(novel.volume_count)} ${novel.volume_count === 1 ? "volume" : "volumes"}`;
}

export function novelUpdated(novel: Pick<Novel, "updated_at">): string {
  return relativeTime(novel.updated_at);
}

export function novelTags(novel: Pick<Novel, "tags">, limit = 3): string[] {
  return novel.tags.filter(Boolean).slice(0, limit);
}

export function novelTagOverflow(novel: Pick<Novel, "tags">, limit = 3): number {
  return Math.max(0, novel.tags.length - limit);
}
