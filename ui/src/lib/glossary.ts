import type { GlossaryDetails, GlossaryMap, GlossaryTermDetails } from "@/api/novelWorkspace";

export type GlossaryEntry = {
  term: string;
  translation: string;
  details?: GlossaryTermDetails;
};

const MAX_TERM_LENGTH = 100;
const MAX_TRANSLATION_LENGTH = 160;
const MAX_NEEDLES = 400;
const SKIP_SELECTOR = "script, style, a, code, pre, .glossary-term";

/**
 * `/novel/{id}/glossaries` maps language -> source term -> chosen translation.
 * The reader has one target language, so prefer it and fall back to the first
 * language that actually has terms.
 */
export function buildGlossaryEntries(
  map: GlossaryMap | undefined,
  language: string,
  details?: GlossaryDetails,
): GlossaryEntry[] {
  if (!map) return [];
  const languages = Object.keys(map);
  const rows = map[language] ?? (languages.length ? map[languages[0]] : undefined);
  if (!rows) return [];
  return Object.entries(rows)
    .map(([term, translation]) => {
      const source = String(term ?? "").trim();
      const detail = details?.[term];
      return {
        term: source,
        translation: String(translation ?? "").trim(),
        ...(detail ? { details: detail } : {}),
      };
    })
    .filter(
      (entry) =>
        entry.term.length >= 2 &&
        entry.term.length <= MAX_TERM_LENGTH &&
        entry.translation.length <= MAX_TRANSLATION_LENGTH,
    )
    .sort((left, right) => left.term.localeCompare(right.term));
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function isAscii(value: string): boolean {
  return /^[\x00-\x7F]+$/.test(value);
}

/**
 * Hover text for a highlighted term. The validator record is appended as
 * plain lines so it reads in the browser's native tooltip.
 */
function glossaryTooltip(entry: GlossaryEntry): string {
  const headline =
    entry.term === entry.translation ? entry.term : `${entry.term} — ${entry.translation}`;
  const details = entry.details;
  if (!details) return headline;

  const facts: string[] = [];
  if (details.type) facts.push(`Type: ${details.type}`);
  if (details.gender) facts.push(`Gender: ${details.gender}`);

  const lines = [headline];
  if (facts.length) lines.push(facts.join(" · "));
  if (details.aliases?.length) lines.push(`Aliases: ${details.aliases.join(", ")}`);
  if (details.notes) lines.push(details.notes);
  return lines.join("\n");
}

function needleTitles(
  entries: GlossaryEntry[],
  includeTranslations: boolean,
): Map<string, string> {
  const needles = new Map<string, string>();
  function add(needle: string, entry: GlossaryEntry) {
    const clean = needle.trim();
    if (clean.length < 2 || clean.length > MAX_TERM_LENGTH) return;
    const key = clean.toLowerCase();
    if (needles.has(key)) return;
    needles.set(key, glossaryTooltip(entry));
  }

  for (const entry of entries) {
    if (includeTranslations) add(entry.translation, entry);
    add(entry.term, entry);
  }
  return needles;
}

function glossaryPattern(needles: Map<string, string>): RegExp | null {
  const keys = [...needles.keys()]
    .sort((left, right) => right.length - left.length)
    .slice(0, MAX_NEEDLES);
  if (!keys.length) return null;
  const alternatives = keys.map((needle) => {
    const body = escapeRegExp(needle);
    // Latin terms should not match inside other words. CJK terms have no such
    // boundaries, so those are matched as written.
    return isAscii(needle)
      ? `(?<![\\p{L}\\p{N}])(?:${body})(?![\\p{L}\\p{N}])`
      : `(?:${body})`;
  });
  try {
    return new RegExp(alternatives.join("|"), "giu");
  } catch {
    return null;
  }
}

function wrapTextNode(
  node: Text,
  pattern: RegExp,
  titles: Map<string, string>,
): void {
  const text = node.nodeValue ?? "";
  const matches = [...text.matchAll(pattern)].filter((match) => match[0].length > 0);
  if (!matches.length) return;

  const fragment = document.createDocumentFragment();
  let cursor = 0;
  for (const match of matches) {
    const index = match.index ?? 0;
    if (index > cursor) fragment.append(document.createTextNode(text.slice(cursor, index)));
    const needle = match[0];
    const span = document.createElement("span");
    span.className = "glossary-term";
    span.dataset.glossaryTerm = needle;
    span.title = titles.get(needle.toLowerCase()) ?? needle;
    span.textContent = needle;
    fragment.append(span);
    cursor = index + needle.length;
  }
  if (cursor < text.length) fragment.append(document.createTextNode(text.slice(cursor)));
  node.parentNode?.replaceChild(fragment, node);
}

export function clearGlossaryHighlights(root: HTMLElement): void {
  const parents = new Set<Node>();
  for (const span of root.querySelectorAll("span.glossary-term")) {
    const parent = span.parentNode;
    if (!parent) continue;
    parent.replaceChild(document.createTextNode(span.textContent ?? ""), span);
    parents.add(parent);
  }
  for (const parent of parents) parent.normalize();
}

/**
 * Wraps glossary matches in the rendered prose. The source side is highlighted
 * in the original text; translations are also matched when reading translated
 * text or a summary.
 */
export function highlightGlossary(
  root: HTMLElement,
  entries: GlossaryEntry[],
  includeTranslations: boolean,
): void {
  clearGlossaryHighlights(root);
  const titles = needleTitles(entries, includeTranslations);
  const pattern = glossaryPattern(titles);
  if (!pattern) return;

  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      const parent = node.parentElement;
      if (!parent || !node.nodeValue?.trim()) return NodeFilter.FILTER_REJECT;
      if (parent.closest(SKIP_SELECTOR)) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });

  const nodes: Text[] = [];
  while (walker.nextNode()) {
    if (walker.currentNode instanceof Text) nodes.push(walker.currentNode);
  }
  for (const node of nodes) wrapTextNode(node, pattern, titles);
}
