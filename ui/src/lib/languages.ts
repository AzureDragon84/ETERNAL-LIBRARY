export const LANGUAGES = [
  { code: "en", label: "English" },
  { code: "zh", label: "Chinese" },
  { code: "zh-cn", label: "Chinese (Simplified)" },
  { code: "zh-tw", label: "Chinese (Traditional)" },
  { code: "ja", label: "Japanese" },
  { code: "ko", label: "Korean" },
  { code: "fr", label: "French" },
  { code: "de", label: "German" },
  { code: "es", label: "Spanish" },
  { code: "pt", label: "Portuguese" },
  { code: "ru", label: "Russian" },
  { code: "id", label: "Indonesian" },
  { code: "vi", label: "Vietnamese" },
  { code: "th", label: "Thai" },
  { code: "tr", label: "Turkish" },
  { code: "hi", label: "Hindi" },
  { code: "bn", label: "Bangla" },
  { code: "ar", label: "Arabic" },
  { code: "ur", label: "Urdu" },
] as const;

const LANGUAGE_LABELS = new Map<string, string>(
  LANGUAGES.map((language) => [language.code, language.label]),
);

export function languageLabel(code: string | null | undefined): string {
  if (!code) return "Unknown language";
  return LANGUAGE_LABELS.get(code.toLowerCase()) ?? code.toUpperCase();
}
