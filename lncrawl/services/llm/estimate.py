"""Token estimation and request packing (PLAN_LLM.md, B8).

The estimate is English-first: sources are English, so `chars / 4` is close to
`words / 0.75`. CJK text is counted at one token per character instead, which is
what the provider charges for it.

`reserve` is what the pool books against a project's per-minute TPM: input plus
the output ceiling, times the safety factor. The packer sums per-chapter
reserves, so a summary group that fits the budget cannot overshoot the pool's
reservation either.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Callable, List, Optional, Sequence, TypeVar

CJK_RE = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")

PROMPT_OVERHEAD = 800
SAFETY = 1.15
DEFAULT_REQUEST_TOKENS = 60_000

T = TypeVar("T")


@dataclass(frozen=True)
class Tokens:
    input_tokens: int
    output_tokens: int
    output_ceiling: int
    reserve: int


def estimate_words(text: str) -> int:
    """Approximate English word count, counting CJK at 1.7 characters per word.

    `len(text.split())` collapses Chinese prose to a handful of tokens, which
    pins summary length bands to their minimum. Latin words count as split
    words; CJK characters use the rough 1.7-characters-per-word ratio.
    """
    value = text or ""
    cjk = len(CJK_RE.findall(value))
    latin = len(re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*", value))
    return max(1, int(round(latin + cjk / 1.7)))


def text_tokens(text: str) -> int:
    """English: len/4; CJK: one token per character; mixed: both parts."""
    value = text or ""
    if not value:
        return 0
    cjk = len(CJK_RE.findall(value))
    other = max(0, len(value) - cjk)
    return cjk + math.ceil(other / 4)


def _finish(input_tokens: int, expected_output: int, max_output: int) -> Tokens:
    ceiling = max(1, min(int(max_output), math.ceil(expected_output * 1.5)))
    reserve = math.ceil((input_tokens + ceiling) * SAFETY)
    return Tokens(
        input_tokens=input_tokens,
        output_tokens=expected_output,
        output_ceiling=ceiling,
        reserve=reserve,
    )


def translation_tokens(
    text: str,
    system: str = "",
    *,
    glossary: str = "",
    max_output: int = 16_000,
) -> Tokens:
    """One whole-chapter translation request, with the notebook's 1.15x output."""
    input_tokens = (
        text_tokens(text)
        + math.ceil(len(system or "") / 4)
        + PROMPT_OVERHEAD
        + text_tokens(glossary)
    )
    return _finish(input_tokens, math.ceil(input_tokens * 1.15), max_output)


def summary_tokens(
    text: str,
    low_words: int,
    high_words: int,
    system: str = "",
    *,
    max_output: int = 32_000,
) -> Tokens:
    """One chapter's share of a summary request."""
    input_tokens = text_tokens(text) + math.ceil(len(system or "") / 4) + PROMPT_OVERHEAD
    expected = math.ceil(max(1, high_words) * 1.33 + 150)
    return _finish(input_tokens, expected, max_output)


def pack_groups(
    items: Sequence[T],
    budget: int,
    cost: Callable[[T], int],
    max_per_group: Optional[int] = None,
) -> List[List[T]]:
    """Greedy, order-preserving packing.

    A chapter is never split: an item that alone exceeds the budget is placed in
    its own group, and the caller decides whether that is an error. A group is
    closed as soon as adding the next item would cross the budget or the
    optional per-group cap.
    """
    limit = max(1, int(budget or DEFAULT_REQUEST_TOKENS))
    cap = max(1, int(max_per_group)) if max_per_group else None
    groups: List[List[T]] = []
    current: List[T] = []
    used = 0
    for item in items:
        price = max(0, int(cost(item)))
        if current and (used + price > limit or (cap is not None and len(current) >= cap)):
            groups.append(current)
            current, used = [], 0
        current.append(item)
        used += price
        if cap is not None and len(current) >= cap:
            groups.append(current)
            current, used = [], 0
    if current:
        groups.append(current)
    return groups


def group_cost(group: Sequence[T], cost: Callable[[T], int]) -> int:
    return sum(max(0, int(cost(item))) for item in group)
