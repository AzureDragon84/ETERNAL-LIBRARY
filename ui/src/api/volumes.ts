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
