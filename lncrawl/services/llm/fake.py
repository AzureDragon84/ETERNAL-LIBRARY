"""Deterministic offline backend.

Enabled only when `config.translator.provider == "fake"`. It exists so the pool,
translation, summary and narration plumbing can be exercised with no API key and
no network. It is not a translator and its text is never presented as one: the
dashboard shows a FAKE badge whenever this provider is active.
"""

from __future__ import annotations

import json
import re

from .gemini import ChatResult

_CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
_BEGIN = re.compile(r"=====\s*BEGIN CHAPTER:\s*(.+?)\s*=====")
_LENGTH = re.compile(r"Summary length:\s*(\d+)\s*-\s*(\d+)\s*words", re.IGNORECASE)
_TERM = re.compile(r"^TERM:\s*(.+?)\s*$", re.MULTILINE)

_FILLER = (
    "The hall was quiet for a moment, and then the doors opened. "
    "No one spoke; the sound of the rain on the roof filled the space instead. "
    "He looked at the letter again and read the first line twice before he understood it. "
    "It was not a warning, and it was not an invitation. It was a promise, and promises "
    "were the only currency that still mattered in this city. "
)


def _fill(words: int) -> str:
    text = ""
    while len(text.split()) < words:
        text += _FILLER
    return " ".join(text.split()[: max(1, words)])


def generate(
    task: str,
    system: str,
    prompt: str,
    *,
    model: str = "fake-gemini",
    max_tokens: int = 16000,
) -> ChatResult:
    """Return a deterministic answer shaped like the real one."""
    if task == "summary":
        return ChatResult(text=_summaries(prompt), model=model)
    if task == "glossary":
        return ChatResult(text=_glossary(prompt), model=model, prompt_tokens=len(prompt) // 4)

    cjk = len(_CJK.findall(prompt))
    words = max(200, int(cjk * 1.35)) if cjk else 220
    prefix = "TITLE: Fake Chapter\n\n" if "TITLE:" in prompt else ""
    text = prefix + _fill(words)
    return ChatResult(text=text, model=model, prompt_tokens=len(prompt) // 4)


def _glossary(prompt: str) -> str:
    """One deterministic decision per `TERM:` line, shaped like the real reply."""
    decisions = {
        zh: {
            "en": f"Fake {zh}",
            "type": "other",
            "render": "translate",
            "status": "approved",
            "notes": "fake provider",
        }
        for zh in _TERM.findall(prompt)
    }
    return json.dumps(decisions, ensure_ascii=False)


def _summaries(prompt: str) -> str:
    """Emit one `### FILE:` block per chapter named in the prompt."""
    names = _BEGIN.findall(prompt)
    if not names:
        return _fill(240)
    lengths = _LENGTH.findall(prompt)
    blocks = []
    for index, name in enumerate(names):
        high = 240
        if index < len(lengths):
            try:
                high = max(120, int(lengths[index][1]))
            except ValueError:
                high = 240
        title = name.rsplit(".", 1)[0].replace("_", " ")
        blocks.append(f"### FILE: {name}\n\n**{title}**\n\n{_fill(min(high, 900))}")
    return "\n\n".join(blocks)
