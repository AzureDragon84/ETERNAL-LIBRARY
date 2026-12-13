import type { Library } from "@/api/libraries";
import type { AuthUser } from "@/api/auth";
import { formatCount } from "@/lib/format";

export function libraryId(library: Pick<Library, "id">): string {
  return library.id ?? "";
}

export function libraryNovelCount(library: Pick<Library, "extra">): number | null {
  const value = library.extra?.novel_count;
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function libraryOwner(library: Pick<Library, "extra">): string | null {
  const value = library.extra?.owner_name;
  return typeof value === "string" && value.trim() ? value : null;
}

export function libraryNovelCountLabel(library: Pick<Library, "extra">): string {
  const count = libraryNovelCount(library);
  if (count === null) return "Novel count unavailable";
  return `${formatCount(count)} ${count === 1 ? "novel" : "novels"}`;
}

export function canManageLibrary(
  library: Pick<Library, "user_id">,
  user: Pick<AuthUser, "id" | "role"> | null | undefined,
): boolean {
  if (!user) return false;
  return user.role === "admin" || library.user_id === user.id;
}
