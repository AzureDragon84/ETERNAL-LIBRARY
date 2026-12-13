export type MetadataLanguage = "en" | "original";

const KEY = "lncrawl.ui.metadata.language";

/** The saved choice for novel metadata and catalogue titles. */
export function loadMetadataLanguage(): MetadataLanguage {
  if (typeof window === "undefined") return "en";
  try {
    return window.localStorage.getItem(KEY) === "original" ? "original" : "en";
  } catch {
    return "en";
  }
}

export function saveMetadataLanguage(value: MetadataLanguage): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(KEY, value);
  } catch {
    // Private modes and full storage quotas must not break browsing.
  }
}
