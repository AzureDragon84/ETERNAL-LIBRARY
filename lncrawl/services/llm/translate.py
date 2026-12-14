"""Whole-chapter translation through the pool.

A chapter is one request. There is no chunking on the normal path: the whole
text goes in the prompt and the whole answer is accepted or retried as a unit,
so a failed chapter cannot leave half a translation behind.

The one exception is the opt-in `allow_oversize_split` escape hatch for a
malformed scrape: a chapter whose reservation exceeds the request budget is
divided on paragraph boundaries into the fewest parts that fit, each part is its
own request, and the row is written only after every part succeeds.
"""

from __future__ import annotations

from hashlib import sha256
import html as html_lib
import logging
import math
import re
import time
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup

from .estimate import DEFAULT_REQUEST_TOKENS, translation_tokens
from .gemini import ChatResult, LLMError
from .prompts import chunk_prompt, glossary_lines, system_prompt

logger = logging.getLogger(__name__)

CJK_RE = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")

# A chapter translation waits out a short cap: the minute window is about
# 60s, so the budget covers one window plus the send. Only short caps ever
# wait; RPD exhaustion errors immediately.
CHAPTER_MAX_WAIT = 75.0
# Total wall clock for one chapter, shared by the truncation retries: the
# quota wait and the send of every try count against it. A stalled provider
# connection or a capped pool must not hold the job at 0% for minutes.
CHAPTER_TIMEOUT = 150.0
TITLE_RE = re.compile(r"^\s*TITLE:[ \t]*(.*?)\s*(?:\n|$)", re.I)


class ChapterTooLarge(RuntimeError):
    """One chapter's request would exceed the configured per-request budget."""

    def __init__(
        self,
        reserve: int,
        budget: int,
        serial: Optional[int] = None,
    ) -> None:
        self.reserve = int(reserve)
        self.budget = int(budget)
        self.serial = serial
        where = f"chapter {serial} " if serial is not None else ""
        super().__init__(
            f"chapter_too_large: {where}reserves {self.reserve} tokens, over the "
            f"{self.budget}-token request budget"
        )


def split_paragraphs(text: str, max_chars: int) -> list:
    """Group paragraphs into pieces <= max_chars (used only for the oversize path)."""
    paras = [p for p in re.split(r"\n+", text.strip()) if p.strip()]
    pieces = []
    for p in paras:
        while len(p) > max_chars:
            cut = max(p.rfind(c, 0, max_chars) for c in "。！？!?；")
            cut = cut + 1 if cut > max_chars // 3 else max_chars
            pieces.append(p[:cut])
            p = p[cut:]
        if p:
            pieces.append(p)
    chunks, cur, size = [], [], 0
    for p in pieces:
        if cur and size + len(p) > max_chars:
            chunks.append("\n".join(cur))
            cur, size = [], 0
        cur.append(p)
        size += len(p) + 1
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def cache_key(system: str, prompt: str) -> str:
    return sha256((system + "\x00" + prompt).encode("utf-8")).hexdigest()


class ChunkCache:
    """Small in-process cache; the content hash on the translation row is the real guard."""

    def __init__(self, size: int = 256) -> None:
        self.size = size
        self.data: Dict[str, str] = {}

    def get(self, key: str) -> Optional[str]:
        return self.data.get(key)

    def set(self, key: str, value: str) -> None:
        if len(self.data) >= self.size:
            self.data.pop(next(iter(self.data)))
        self.data[key] = value


def html_to_text(content: str) -> str:
    """Readable plain text with paragraph breaks; images and markup dropped."""
    soup = BeautifulSoup(content or "", "html.parser")
    for node in soup(["script", "style", "img", "noscript"]):
        node.decompose()
    text = soup.get_text("\n")
    lines = [line.strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line for line in lines if line)).strip()


def text_to_html(text: str) -> str:
    blocks = [block.strip() for block in re.split(r"\n{2,}", text or "") if block.strip()]
    if not blocks:
        return ""
    return "\n".join(f"<p>{html_lib.escape(block)}</p>" for block in blocks)


def filter_glossary(text: str, glossary: Optional[Dict[str, str]]) -> Dict[str, str]:
    """Only terms present in this chapter, longest first.

    The order keeps `青云宗` from being split by `青云`, and ASCII terms use
    word boundaries so `Ann` does not match inside `Anna`.
    """
    if not glossary:
        return {}
    used: Dict[str, str] = {}
    for term in sorted(glossary, key=lambda value: (-len(value), value)):
        if not term:
            continue
        if term.isascii():
            pattern = rf"(?<![A-Za-z0-9_]){re.escape(term)}(?![A-Za-z0-9_])"
            if re.search(pattern, text, re.IGNORECASE):
                used[term] = glossary[term]
        elif term in text:
            used[term] = glossary[term]
    return used


def _generate(
    pool,
    system: str,
    prompt: str,
    cjk: int,
    min_len_ratio: float,
    signal,
    task: str,
    meta: Optional[Dict[str, Any]] = None,
    reserve_tokens: Optional[int] = None,
    model: Optional[str] = None,
) -> tuple:
    """One whole request, retried only when the answer is clearly truncated.

    The tries share one time budget: the quota wait and the send of every try
    count against `CHAPTER_TIMEOUT`. A capped pool plus a short answer cannot
    hold one chapter for three full timeouts.
    """
    deadline = time.monotonic() + CHAPTER_TIMEOUT
    last = ""
    for attempt in range(1, 4):
        left = deadline - time.monotonic()
        if left <= 1.0:
            raise LLMError(
                f"Chapter ran out of time before try {attempt} of 3 "
                f"({len(last)} chars for {cjk} CJK so far)."
            )
        result: ChatResult = pool.generate(
            task,
            system,
            prompt,
            signal=signal,
            reserve_tokens=reserve_tokens,
            model=model,
            max_wait=min(CHAPTER_MAX_WAIT, left),
            timeout=left,
            **(meta or {}),
        )
        body = (result.text or "").strip()
        if not cjk or len(body) >= min_len_ratio * cjk:
            return body, result
        last = body
        logger.info(
            "%s: output looks truncated (%s chars for %s CJK); retrying",
            result.model,
            len(body),
            cjk,
        )
    raise RuntimeError(
        f"Chapter came back too short after 3 tries ({len(last)} chars for {cjk} CJK)."
    )


def translate_text(
    pool,
    raw_text: str,
    title_raw: Optional[str] = None,
    *,
    censor: bool = False,
    min_len_ratio: float = 1.2,
    glossary: Optional[Dict[str, str]] = None,
    signal=None,
    task: str = "translate",
    cache: Optional[ChunkCache] = None,
    meta: Optional[Dict[str, Any]] = None,
    reserve_tokens: Optional[int] = None,
    model: Optional[str] = None,
    source: Optional[str] = None,
    target: str = "en",
) -> Dict:
    """Translate one text block as a single request."""
    system = system_prompt(censor, target=target, source=source)
    cache = cache if cache is not None else ChunkCache()
    text = (raw_text or "").strip()
    if not text:
        return {
            "title_en": None,
            "text": "",
            "models": [],
            "calls": 0,
            "cache_hits": 0,
        }

    prompt = chunk_prompt(text, title_raw, glossary, target=target, source=source)
    key = cache_key(system, prompt)
    body = cache.get(key)
    title_en: Optional[str] = None
    calls = 0
    hits = 0
    models: List[str] = []
    if body is None:
        body, result = _generate(
            pool,
            system,
            prompt,
            len(CJK_RE.findall(text)),
            min_len_ratio,
            signal,
            task,
            meta,
            reserve_tokens,
            model,
        )
        calls += 1
        models.append(result.model)
        cache.set(key, body)
    else:
        hits += 1

    if title_raw:
        match = TITLE_RE.match(body)
        if match:
            title_en = match.group(1).strip()
            body = body[match.end() :].strip()

    return {
        "title_en": title_en,
        "text": body,
        "models": models,
        "calls": calls,
        "cache_hits": hits,
    }


def _split_to_budget(
    text: str,
    budget: int,
    system: str,
    glossary_text: str,
    max_output: int,
) -> List[str]:
    """The fewest paragraph-aligned parts whose reservations fit the budget."""
    whole = translation_tokens(text, system, glossary=glossary_text, max_output=max_output)
    start = max(2, math.ceil(whole.reserve / max(1, budget)))
    for count in range(start, start + 64):
        chunks = split_paragraphs(text, max(800, math.ceil(len(text) / count)))
        if len(chunks) < 2:
            continue
        prices = [
            translation_tokens(chunk, system, glossary=glossary_text, max_output=max_output)
            for chunk in chunks
        ]
        if all(price.reserve <= budget for price in prices):
            return chunks
    raise ChapterTooLarge(whole.reserve, budget)


def translate_chapter_html(
    pool,
    content: str,
    title_raw: Optional[str] = None,
    *,
    censor: bool = False,
    min_len_ratio: float = 1.2,
    glossary: Optional[Dict[str, str]] = None,
    signal=None,
    task: str = "translate",
    cache: Optional[ChunkCache] = None,
    meta: Optional[Dict[str, Any]] = None,
    allow_oversize_split: bool = False,
    budget: Optional[int] = None,
    max_output: int = 16_000,
    serial: Optional[int] = None,
    model: Optional[str] = None,
    source: Optional[str] = None,
    target: str = "en",
) -> Dict:
    """Translate stored chapter HTML: one request, or the opt-in split."""
    plain = html_to_text(content)
    if not plain.strip():
        return {
            "title_en": None,
            "text": "",
            "html": "",
            "models": [],
            "calls": 0,
            "cache_hits": 0,
            "parts": 0,
            "reserve_tokens": 0,
            "glossary_used": {},
        }

    glossary = filter_glossary(plain, glossary)
    system = system_prompt(censor, target=target, source=source)
    glossary_text = glossary_lines(glossary) if glossary else ""
    limit = int(budget or DEFAULT_REQUEST_TOKENS)
    whole = translation_tokens(plain, system, glossary=glossary_text, max_output=max_output)
    if whole.reserve > limit and not allow_oversize_split:
        raise ChapterTooLarge(whole.reserve, limit, serial)

    if whole.reserve <= limit:
        result = translate_text(
            pool,
            plain,
            title_raw,
            censor=censor,
            min_len_ratio=min_len_ratio,
            glossary=glossary,
            signal=signal,
            task=task,
            cache=cache,
            meta=meta,
            reserve_tokens=whole.reserve,
            model=model,
            source=source,
            target=target,
        )
        result["parts"] = 1
        result["reserve_tokens"] = whole.reserve
    else:
        chunks = _split_to_budget(plain, limit, system, glossary_text, max_output)
        bodies: List[str] = []
        title_en: Optional[str] = None
        calls = 0
        hits = 0
        models: List[str] = []
        for index, chunk in enumerate(chunks):
            price = translation_tokens(chunk, system, glossary=glossary_text, max_output=max_output)
            part = translate_text(
                pool,
                chunk,
                title_raw if index == 0 else None,
                censor=censor,
                min_len_ratio=min_len_ratio,
                glossary=glossary,
                signal=signal,
                task=task,
                cache=cache,
                meta=meta,
                reserve_tokens=price.reserve,
                model=model,
                source=source,
                target=target,
            )
            calls += part["calls"]
            hits += part["cache_hits"]
            models.extend(part["models"])
            if index == 0 and part.get("title_en"):
                title_en = part["title_en"]
            bodies.append(part["text"])
        result = {
            "title_en": title_en,
            "text": "\n\n".join(body for body in bodies if body),
            "models": models,
            "calls": calls,
            "cache_hits": hits,
            "parts": len(chunks),
            "reserve_tokens": whole.reserve,
        }

    result["html"] = text_to_html(result["text"])
    result["glossary_used"] = glossary
    return result


def translate_plain(
    pool,
    text: str,
    *,
    censor: bool = False,
    task: str = "translate",
    signal=None,
    meta: Optional[Dict[str, Any]] = None,
    source: Optional[str] = None,
    target: str = "en",
) -> str:
    """Translate a short value (title, author, synopsis text) as one request."""
    if not (text or "").strip():
        return ""
    result = translate_text(
        pool,
        text,
        None,
        censor=censor,
        signal=signal,
        task=task,
        meta=meta,
        source=source,
        target=target,
    )
    return result["text"]


def word_count(text: str) -> int:
    return len((text or "").split())
