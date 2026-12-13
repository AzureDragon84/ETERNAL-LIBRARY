"""Prompt text, ported from the notebook.

Translation prompts are the notebook's, generalized from its Chinese-to-English
default to any source and target language. The summary instructions are the
summarizer notebook's `INSTRUCTIONS`, with the per-chapter length range added by
the request builder.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from .estimate import estimate_words

_LANGUAGE_NAMES = {
    "ar": "Arabic",
    "bn": "Bengali",
    "zh": "Chinese",
    "zh-cn": "Simplified Chinese",
    "zh-tw": "Traditional Chinese",
    "en": "English",
    "fr": "French",
    "de": "German",
    "hi": "Hindi",
    "id": "Indonesian",
    "ja": "Japanese",
    "ko": "Korean",
    "pt": "Portuguese",
    "ru": "Russian",
    "es": "Spanish",
    "th": "Thai",
    "tr": "Turkish",
    "ur": "Urdu",
    "vi": "Vietnamese",
}


def language_name(code: Optional[str], fallback: str = "the target language") -> str:
    """Human label for a language code; unknown codes are shown as-is."""
    value = str(code or "").strip().lower()
    if not value:
        return fallback
    return _LANGUAGE_NAMES.get(value, value)


def _base(target: str, source: Optional[str]) -> str:
    target_name = language_name(target)
    source_name = language_name(source, "the source language")
    return (
        f"You are a professional translator of web novels from {source_name} into natural, "
        f"fluent {target_name} for readers of the genre. Translate faithfully and completely: "
        "do not summarize, skip, or add content, and add no translator notes or commentary. "
        f"Keep the author's tone, humor and paragraph breaks. Prefer natural {target_name} "
        f"phrasing over word-for-word literalism. Put dialogue in {target_name} quotation marks."
    )


def system_prompt(censor: bool, target: str = "en", source: Optional[str] = None) -> str:
    base = _base(target, source)
    if censor:
        return base + (
            " Keep the content suitable for a general audience: render explicit sexual content "
            "and extreme gore in tasteful, non-graphic language, and avoid slurs, while keeping "
            "the plot events intact."
        )
    return base + (
        " Do not soften, omit or euphemize violence, profanity or mature themes; render them at "
        "the same intensity as the source."
    )


def chunk_rules(target: str = "en") -> str:
    target_name = language_name(target)
    return (
        "RULES\n"
        "- Keep every paragraph break.\n"
        f"- Output only the {target_name} translation, nothing before or after it."
    )


def title_rule(target: str = "en") -> str:
    target_name = language_name(target)
    return (
        "- The first line of your output must be exactly: "
        f"TITLE: <{target_name} title for: {{title}}>\n"
        "  then a blank line, then the translated text."
    )


def glossary_lines(terms: Dict[str, str]) -> str:
    return "\n".join(f"{source} = {target}" for source, target in terms.items())


def chunk_prompt(
    text: str,
    title: Optional[str] = None,
    glossary: Optional[Dict[str, str]] = None,
    *,
    target: str = "en",
    source: Optional[str] = None,
) -> str:
    target_name = language_name(target)
    source_name = language_name(source, "the source language")
    parts = [f"Translate the following {source_name} text into {target_name}."]
    if glossary:
        parts.append(
            "GLOSSARY\n"
            f"Always render these terms with exactly the {target_name} given, every time, "
            "with no other rendering and no variants:\n" + glossary_lines(glossary)
        )
    parts.append(chunk_rules(target))
    if title:
        parts[-1] += "\n" + title_rule(target).format(title=title)
    parts.append("TEXT\n" + text)
    return "\n\n".join(parts)


# --------------------------------------------------------------------------- summary
SUMMARY_INSTRUCTIONS = """You are summarising chapters of a translated web novel for a reader who wants a faithful, readable recap.

For every chapter:
- Write continuous prose in the present tense, third person.
{language_line}- Open with one bold title line: **Chapter N: Title** (use the title line given for that chapter).
- Then retell the chapter in order. Cover every major event, name, number, item and rule the chapter establishes. Do not skip the ending or the cliffhanger.
- No section headings, no bullet lists, and no notes about the summary itself. Never comment on the chapter's title or write things like "which gives the chapter its title".
- Anything the story's System says - notifications, status panels, menus, mission text, options, rewards - goes in [square brackets], quoted as closely to the original wording as possible. Narration, dialogue and character thoughts stay outside the brackets.
{glossary_line}

Output format:
- For each chapter, write a marker line exactly like this: ### FILE: <filename>
- Put that chapter's summary directly under its marker.
- No preamble, no closing remarks, no commentary between summaries."""


def summary_prompt(
    chapters: Sequence[Tuple[Any, ...]],
    glossary: Optional[Dict[str, str]] = None,
    language: Optional[str] = None,
) -> str:
    """chapters: (filename, title, text, low_words, high_words[, source_language])."""
    glossary_line = ""
    if glossary:
        glossary_line = (
            "- Spell these names and terms exactly as written: "
            + ", ".join(glossary.values())
            + "."
        )
    language_line = ""
    if language:
        language_line = f"- Write the summary in {language_name(language)}.\n"
    parts: List[str] = [
        SUMMARY_INSTRUCTIONS.format(
            glossary_line=glossary_line,
            language_line=language_line,
        ),
        "",
        "Chapters to summarise:",
    ]
    for item in chapters:
        filename, title, text, low, high = item[:5]
        source_language = str(item[5]) if len(item) > 5 else ""
        parts.append("")
        parts.append(f"===== BEGIN CHAPTER: {filename} =====")
        parts.append(
            f"(Filename: {filename}. Original length: about {estimate_words(text)} words. "
            f"Summary length: {low}-{high} words.)"
        )
        if (
            source_language
            and language
            and source_language.split("-")[0].lower() != language.split("-")[0].lower()
        ):
            parts.append(
                f"The chapter text is in {language_name(source_language)}. "
                f"Write the summary in {language_name(language)}."
            )
        parts.append(f"Title line: **{title}**")
        parts.append("")
        parts.append(text.strip())
        parts.append(f"===== END CHAPTER: {filename} =====")
    return "\n".join(parts)
