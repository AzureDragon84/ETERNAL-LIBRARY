import type { Artifact } from "@/api/novelWorkspace";
import { formatFamily } from "@/components/ui/FormatIcon";

/** Rough order in which a reader wants the files of one title. */
// `text` is the enum member whose value is `txt`, so the key is `txt`.
const ORDER = ["epub", "txt", "json", "zip", "mp3", "srt"];

function rank(format: string): number {
  const key = format.toLowerCase();
  const index = ORDER.indexOf(key === "text" ? "text" : key);
  return index === -1 ? ORDER.length : index;
}

/**
 * One download per format, newest build wins, ordered by what a reader opens
 * first. Audio and captions are per-chapter files, so a novel-level list drops
 * them: eleven chapter files would bury the book itself.
 */
export function downloadArtifacts(
  items: Artifact[] | undefined,
  options: { limit?: number; skipChapterFiles?: boolean } = {},
): Artifact[] {
  const { limit = 3, skipChapterFiles = false } = options;
  const usable = (items ?? []).filter(
    (artifact) =>
      artifact.is_available &&
      artifact.output_file &&
      !(skipChapterFiles && ["audio", "captions"].includes(formatFamily(artifact.format))),
  );

  const newest = new Map<string, Artifact>();
  for (const artifact of [...usable].sort((left, right) => right.updated_at - left.updated_at)) {
    const key = artifact.format.toLowerCase() === "text" ? "txt" : artifact.format.toLowerCase();
    if (!newest.has(key)) newest.set(key, artifact);
  }

  return [...newest.entries()]
    .sort(([left], [right]) => rank(left) - rank(right))
    .slice(0, limit)
    .map(([, artifact]) => artifact);
}
