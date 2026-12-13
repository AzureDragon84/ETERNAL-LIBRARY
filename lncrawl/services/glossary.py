"""Chinese glossary builder, ported from the handoff's file pipeline.

`mine()` proposes candidates at jieba token boundaries (POS, genre-suffix,
compound and optional token n-gram gates) — the only stage that spends no model
tokens. `mark()` adds
pinyin and the fragment / nested / variant marks that keep substring garbage out
of review. `validate()` is the write gate: it checks every field rule, the
corpus-verified aliases, duplicate `en`, and merge resolution, and reports a bad
row instead of silently repairing it.

The file-shaped stages of the handoff (index, TSV batches, CSV export) are not
ported: lncrawl talks to the model through `ctx.llm`, so the 12-column TSV is the
model's output shape here, and `terms` in `NovelGlossary` is the store.

`jieba`, `pypinyin` and `opencc` are installed with the application. They are
imported inside the functions, so commands that never mine a glossary do not
load them.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
import importlib
import io
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

MIN_LEN, MAX_LEN = 2, 8
CJK_TERM = re.compile(rf"^[\u3400-\u4dbf\u4e00-\u9fff]{{{MIN_LEN},{MAX_LEN}}}$")

# Genre suffixes: coined 功法/境界/组织 names are found here, not by POS.
SUFFIXES = set("宗门派诀丹境层族城山殿阁盟帮教剑尊帝仙魔神姐哥团队舰号星域")

# Proper-noun POS tags worth trusting on their own.
PROPER_FLAGS = {"nr", "ns", "nz", "nt", "nrt", "j"}

# A name may only head a longer term when that term is a named entity:
# 星耀 + 帝国 is real, 赵辰 + 脸 is subject + body part.
ORG_HEADS = {
    "帝国",
    "王国",
    "联邦",
    "联盟",
    "共和国",
    "公国",
    "集团",
    "公司",
    "商会",
    "学院",
    "大学",
    "军校",
    "军团",
    "舰队",
    "军队",
    "政府",
    "议会",
    "教会",
    "宗门",
    "家族",
    "星系",
    "星域",
    "星球",
    "城邦",
    "领地",
    "基地",
    "要塞",
    "空间站",
    "研究所",
    "科学院",
    "阵营",
    "势力",
}

# Characters that never sit at a term boundary (function words / particles).
FUNC_EDGE = set(
    "的了是在和与就都着过吗呢吧啊呀哦我你他她它这那有会要说道个把被给对从向只又还很"
    "太更最不没也才再已经将让使得地之其所以及或但而且如因为于"
)

STOPWORDS = set(
    """
    大家 我们 他们 你们 她们 咱们 自己 别人 人家 这个 那个 这些 那些 这样 那样 这里 那里
    什么 怎么 怎样 如何 为什么 因为 所以 但是 可是 不过 而且 然后 虽然 如果 只要 只有
    现在 已经 时候 时间 地方 东西 事情 问题 办法 样子 感觉 知道 觉得 认为 发现 看到 听见
    起来 出来 进来 下来 上去 过去 回来 之后 之前 以后 以前 里面 外面 上面 下面 前面 后面
    左右 中间 旁边 其实 当然 还是 就是 不是 没有 可以 可能 应该 需要 开始 继续 突然 忽然
    终于 非常 十分 特别 比较 一些 一点 一下 一切 所有 每个 各种 今天 明天 昨天 此时
    这时 那时 一声 一片 一群 一半 一次 一天 一年 一边 一直 一起 一样 一般 一定
    """.split()
)

# The 14-value enum from the handoff's schema v2; the subset integrated here.
TYPES = (
    "person",
    "title",
    "honorific",
    "place",
    "organization",
    "creature",
    "item",
    "skill",
    "realm",
    "bloodline",
    "energy",
    "concept",
    "other",
    "junk",
)
RENDERS = {"translate", "transliterate", "keep", "drop"}
GENDERS = {"m", "f", ""}
# Conflict codes in the order the handoff merges them.
CONFLICT_ORDER = ("dup_en", "two_en", "variant", "nested", "fragment")
GENDER_TYPES = {"person", "creature"}
FRAGMENT_MAX = 3

# Candidate generators. `jieba` is the handoff's POS/suffix/compound path and
# stays the default; `ngram` adds token n-grams; `hybrid` unions both.
GLOSSARY_EXTRACTORS = ("jieba", "ngram", "hybrid")
NGRAM_MAX_TOKENS = 4
NGRAM_LEAD_FLAGS = {"a", "b", "m"}

# Chapter markers never name a thing, but jieba splits 第一章 into a token that
# can reach the model. Strip them before mining.
HEADING_MARKER = re.compile(r"第\s*[0-9０-９零〇一二三四五六七八九十百千万两]+\s*[章节節回卷]")

# A bracketed CJK name is a candidate even when it occurs once. The model sees
# the brackets as the author's own signal that the phrase is a name.
BRACKETED_TERM = re.compile(
    rf"[《〈「『【〔（(]\s*([\u3400-\u4dbf\u4e00-\u9fff]{{{MIN_LEN},{MAX_LEN}}})\s*[》〉」』】〕）)]"
)
BRACKET_WEIGHT = 3
# Bracketed interface text is not a name. Only exact system words and the usual
# system suffixes are dropped, so a real name such as 青云宗 or 储物袋 stays.
BRACKET_SYSTEM_TERMS = {
    "系统",
    "系统提示",
    "系统警告",
    "系统通知",
    "系统公告",
    "系统消息",
    "任务",
    "任务提示",
    "任务完成",
    "任务失败",
    "任务奖励",
    "获得奖励",
    "提示",
    "警告",
    "通知",
    "公告",
    "消息",
    "状态",
    "属性",
    "技能",
    "物品",
    "等级",
    "经验",
    "面板",
    "菜单",
    "商店",
    "背包",
}
BRACKET_SYSTEM_TAILS = ("提示", "警告", "通知", "公告", "消息", "面板")

# Two short contexts are enough to judge a name and keep the prompt small.
CONTEXT_LIMIT = 2
CONTEXT_WIDTH = 24

# English sources are mined with a capitalization/frequency gate instead of the
# Chinese suffix lexicon. A run starts with a capital and may contain a short
# run of capitalised words, with the usual name particles in between.
ENGLISH_MAX_LEN = 60
ENGLISH_STOPWORDS = {
    "A",
    "An",
    "And",
    "As",
    "At",
    "But",
    "By",
    "For",
    "From",
    "He",
    "Her",
    "His",
    "I",
    "If",
    "In",
    "It",
    "Its",
    "My",
    "No",
    "Not",
    "Of",
    "On",
    "Or",
    "Our",
    "She",
    "So",
    "That",
    "The",
    "Their",
    "Then",
    "There",
    "They",
    "This",
    "To",
    "We",
    "What",
    "When",
    "Where",
    "Who",
    "Why",
    "With",
    "You",
    "Your",
}
ENGLISH_TERM_RE = re.compile(
    r"\b[A-Z][A-Za-z0-9'’-]*(?:\s+(?:[A-Z][A-Za-z0-9'’-]*|of|the|de|van|von|al)){0,3}\b"
)
ENGLISH_PARTICLES = {"of", "the", "de", "van", "von", "al"}


def _jieba():
    try:
        import jieba
        import jieba.posseg as pseg
    except ImportError as err:  # pragma: no cover - optional extra
        raise RuntimeError(
            'Glossary mining needs jieba: pip install "lightnovel-crawler[glossary]"'
        ) from err
    jieba.setLogLevel(20)
    return pseg


def _pinyin(zh: str) -> str:
    try:
        from pypinyin import Style, pinyin
    except ImportError as err:  # pragma: no cover - optional extra
        raise RuntimeError(
            'Glossary pinyin needs pypinyin: pip install "lightnovel-crawler[glossary]"'
        ) from err
    return " ".join(s for syl in pinyin(zh, style=Style.TONE, heteronym=False) for s in syl)


def _cc():
    try:  # optional: simplified/traditional variant detection
        module = importlib.import_module("opencc")
        return module.OpenCC("s2t")
    except Exception:  # pragma: no cover - not installed in this workspace
        return None


@dataclass
class Candidate:
    """One mined term and everything the marks and the validator attach to it."""

    zh: str
    pinyin: str = ""
    freq: int = 0
    first_serial: int = 0
    last_serial: int = 0
    contexts: List[str] = field(default_factory=list)
    gates: Set[str] = field(default_factory=set)
    conflict: List[str] = field(default_factory=list)
    status: str = "candidate"
    dropped_reason: str = ""
    # Filled by the model pass (stage 3) and checked by validate().
    en: str = ""
    type: str = ""
    subtype: str = ""
    render: str = ""
    gender: str = ""
    aliases: List[str] = field(default_factory=list)
    notes: str = ""
    confidence: str = ""
    pinyin_override: str = ""
    merged_into_zh: str = ""
    model_conflict: str = ""

    def add_conflict(self, code: str) -> None:
        if code not in self.conflict:
            self.conflict.append(code)


def _edges_ok(zh: str) -> bool:
    return zh[0] not in FUNC_EDGE and zh[-1] not in FUNC_EDGE


def _tokenize(text: str) -> List[Tuple[str, str]]:
    pseg = _jieba()
    return [(word.word, word.flag) for word in pseg.cut(text)]


def candidate_terms(
    text: str,
    tokens: Optional[Sequence[Tuple[str, str]]] = None,
) -> Dict[str, Set[str]]:
    """`zh` -> gates that proposed it. Candidates start at token boundaries.

    Generating only here is what keeps mid-word truncations (际战列巡洋舰,
    宿主的舰队) out of the table. `tokens` lets a caller reuse one jieba pass
    for both this and `ngram_candidates()`.
    """
    gates: Dict[str, Set[str]] = {}

    def add(zh: str, gate: str) -> None:
        if CJK_TERM.match(zh) and zh not in STOPWORDS:
            gates.setdefault(zh, set()).add(gate)

    tokens = list(tokens) if tokens is not None else _tokenize(text)

    for word, flag in tokens:
        if flag in PROPER_FLAGS:
            add(word, "pos")
        # Suffix-gated single tokens must be nouns, or idioms like 五花八门
        # and verbs like 明白 ride in on their last character.
        nounish = flag.startswith("n") or flag in PROPER_FLAGS
        if nounish and 2 <= len(word) <= 6 and word[-1] in SUFFIXES:
            add(word, "suffix")

    # Runs of adjacent noun tokens -> compound spans.
    run: List[Tuple[str, str]] = []

    def flush() -> None:
        if len(run) < 2:
            return
        for a in range(len(run)):
            for b in range(a + 2, min(len(run), a + 4) + 1):
                parts = run[a:b]
                span = "".join(w for w, _ in parts)
                if not CJK_TERM.match(span):
                    continue
                head_word, head_flag = parts[-1]
                # A name inside a longer span needs an entity head.
                if any(f == "nr" for _, f in parts) and not (
                    head_word in ORG_HEADS or head_word[-1] in SUFFIXES
                ):
                    continue
                # The head must be a real multi-char noun.
                if len(head_word) < 2:
                    continue
                if not (head_flag.startswith("n") or head_flag in PROPER_FLAGS):
                    continue
                proper_inside = any(f in PROPER_FLAGS for _, f in parts)
                suffix_inside = any(2 <= len(w) <= 6 and w[-1] in SUFFIXES for w, _ in parts)
                if proper_inside or suffix_inside:
                    add(span, "compound")

    for word, flag in tokens:
        if flag.startswith("n") or flag in PROPER_FLAGS:
            run.append((word, flag))
        else:
            flush()
            run = []
    flush()

    return gates


def _nounish(flag: str) -> bool:
    return flag.startswith("n") or flag in PROPER_FLAGS


def _content_word(flag: str) -> bool:
    return _nounish(flag) or flag in NGRAM_LEAD_FLAGS


def ngram_candidates(
    text: str,
    tokens: Optional[Sequence[Tuple[str, str]]] = None,
) -> Dict[str, Set[str]]:
    """Token n-gram candidates for terms the POS/suffix gates cannot reach.

    The units are jieba tokens, not characters: single nouns catch class nouns
    such as 舰长 and 星币, and runs of 2-4 adjacent tokens catch modifier + noun
    spans such as 第九舰队. A span must end in a noun/proper noun; a span with a
    person name must end in an organisation head or a genre suffix, reusing the
    same rule as the compound gate. This path is intentionally noisier than
    `candidate_terms()`; `mine()` applies a frequency floor and `mark()` still
    rejects fragments and nested terms.
    """
    tokens = list(tokens) if tokens is not None else _tokenize(text)
    gates: Dict[str, Set[str]] = {}

    def add(zh: str) -> None:
        if CJK_TERM.match(zh) and zh not in STOPWORDS:
            gates.setdefault(zh, set()).add("ngram")

    for index, (word, flag) in enumerate(tokens):
        if _nounish(flag):
            add(word)
        if not _content_word(flag):
            continue

        span = word
        has_name = flag == "nr"
        for head_word, head_flag in tokens[index + 1 : index + NGRAM_MAX_TOKENS]:
            if not head_word or not _nounish(head_flag):
                break
            span += head_word
            if len(span) > MAX_LEN:
                break
            has_name = has_name or head_flag == "nr"
            if has_name and not (head_word in ORG_HEADS or head_word[-1] in SUFFIXES):
                break
            add(span)
    return gates


def english_candidates(text: str) -> Dict[str, Set[str]]:
    """Capitalised runs for an English source, with a light stopword gate."""
    gates: Dict[str, Set[str]] = {}
    for match in ENGLISH_TERM_RE.finditer(text):
        term = " ".join(match.group(0).split()).strip(" .,;:!?()[]{}\"'“”‘’")
        words = term.split()
        while len(words) > 1 and words[0] in ENGLISH_STOPWORDS:
            words.pop(0)
        while len(words) > 1 and words[-1].lower() in ENGLISH_PARTICLES:
            words.pop()
        term = " ".join(words)
        if len(term) < 2 or len(term) > ENGLISH_MAX_LEN:
            continue
        if words and words[0] in ENGLISH_STOPWORDS:
            continue
        if all(word in ENGLISH_STOPWORDS for word in words):
            continue
        gates.setdefault(term, set()).add("english")
    return gates


def strip_headings(text: str) -> str:
    """Remove `第N章` / `第N节` markers so they never become candidates."""
    return HEADING_MARKER.sub(" ", text)


def is_bracket_system_text(zh: str) -> bool:
    """True for bracketed interface copy such as 系统提示, not for a name."""
    return zh in BRACKET_SYSTEM_TERMS or zh.endswith(BRACKET_SYSTEM_TAILS)


def bracket_candidates(text: str) -> Dict[str, Set[str]]:
    """CJK terms inside brackets. One occurrence is enough to propose one.

    Bracketed system copy is skipped: 【系统提示】 is a status line, while
    「青云宗」 is the author marking a name.
    """
    gates: Dict[str, Set[str]] = {}
    for match in BRACKETED_TERM.finditer(text):
        zh = match.group(1)
        if zh in STOPWORDS or not _edges_ok(zh) or is_bracket_system_text(zh):
            continue
        gates.setdefault(zh, set()).add("bracket")
    return gates


def order_for_batches(rows: Sequence[Candidate]) -> List[Candidate]:
    """First appearance first, then frequency, so early names settle first."""
    return sorted(rows, key=lambda row: (row.first_serial, -row.freq, row.zh))


def _contexts_of(text: str, zh: str, limit: int = 3, width: int = 14) -> List[str]:
    contexts: List[str] = []
    for match in re.finditer(re.escape(zh), text):
        start = max(0, match.start() - width)
        end = min(len(text), match.end() + width)
        context = re.sub(r"\s+", " ", text[start:end]).strip()
        if context and context not in contexts:
            contexts.append(context)
        if len(contexts) >= limit:
            break
    return contexts


def prune_contained(rows: Sequence[Candidate]) -> List[str]:
    """Drop prefix fragments that occur mostly as part of a longer term.

    The handoff's containment rule is deliberately conservative: only a prefix,
    only when the longer term occurs at least twice, and only when the shorter
    term's corpus frequency is at most 90% of the longer one. A term that also
    occurs independently above that ratio survives for the model to judge.
    """
    rejected: List[str] = []
    candidates = [row for row in rows if row.status == "candidate"]
    ordered = sorted(candidates, key=lambda row: (len(row.zh), row.zh))
    for index, short in enumerate(ordered):
        if short.freq <= 0 or len(short.zh) < MIN_LEN:
            continue
        for long in ordered[index + 1 :]:
            if len(long.zh) <= len(short.zh) or not long.zh.startswith(short.zh):
                continue
            if long.freq < 2 or short.freq > 0.9 * long.freq:
                continue
            short.status = "rejected"
            short.dropped_reason = "contained"
            short.add_conflict("nested")
            rejected.append(short.zh)
            break
    return rejected


def rejection_reasons(
    extra: Dict[str, Any],
    rejected: Iterable[str],
    updates: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Reasons for the rejected terms, with new reasons added.

    Empty reasons are dropped; the Review tab shows its own fallback text.
    """
    stored = extra.get("rejections")
    reasons = {
        str(term): str(reason).strip()
        for term, reason in (stored if isinstance(stored, dict) else {}).items()
        if reason
    }
    for term, reason in (updates or {}).items():
        name = str(term or "")
        text = str(reason or "").strip()
        if name and text:
            reasons[name] = text
    live = {str(term) for term in rejected if term}
    return {term: reason for term, reason in reasons.items() if term in live}


def mine(
    chapters: Iterable[Tuple[int, str]],
    min_freq: int = 1,
    *,
    extractor: str = "jieba",
    ngram_min_freq: int = 2,
    source: str = "zh",
    exclude: Optional[Iterable[str]] = None,
) -> List[Candidate]:
    """Mine candidates from (serial, text) pairs in one pass.

    `min_freq` is honoured as in the handoff: a term that appears at all is a
    candidate; the gates decide, and everything else is reported as rejected
    with a reason so the filter stays auditable. A term seen only inside
    brackets is exempt from the floor, because brackets are the author's own
    name signal.

    `extractor` picks the candidate generator: `jieba` (the handoff's
    POS/suffix/compound gates, the default), `ngram` (token n-grams only) or
    `hybrid` (both). N-gram-only terms need `ngram_min_freq` occurrences, so
    common single words do not flood the model batch. Bracket scanning runs for
    every Chinese extractor. Chapter heading markers are removed first.
    """
    if extractor not in GLOSSARY_EXTRACTORS:
        raise ValueError(
            f"Unknown glossary extractor: {extractor!r}; "
            f"expected one of {', '.join(GLOSSARY_EXTRACTORS)}"
        )
    ngram_min_freq = max(1, int(ngram_min_freq))
    excluded = {str(term) for term in (exclude or []) if term}
    english = (source or "zh").lower().startswith("en")

    gates: Dict[str, Set[str]] = {}
    freq: Dict[str, int] = {}
    first: Dict[str, int] = {}
    last: Dict[str, int] = {}
    contexts: Dict[str, List[str]] = {}

    for serial, text in chapters:
        text = strip_headings(text)
        found: Dict[str, Set[str]] = {}
        if english:
            found = english_candidates(text)
        else:
            found = bracket_candidates(text)
            tokens = _tokenize(text)
            if extractor in {"jieba", "hybrid"}:
                for zh, gates_found in candidate_terms(text, tokens).items():
                    found.setdefault(zh, set()).update(gates_found)
            if extractor in {"ngram", "hybrid"}:
                for zh, ngram_gates in ngram_candidates(text, tokens).items():
                    found.setdefault(zh, set()).update(ngram_gates)

        for zh, gates_found in found.items():
            if zh in excluded:
                continue
            gates.setdefault(zh, set()).update(gates_found)
            count = len(re.findall(re.escape(zh), text))
            if not count:
                continue
            freq[zh] = freq.get(zh, 0) + count
            first.setdefault(zh, serial)
            last[zh] = serial
            room = CONTEXT_LIMIT - len(contexts.get(zh, []))
            if room > 0:
                known_contexts = contexts.setdefault(zh, [])
                for context in _contexts_of(text, zh, limit=room, width=CONTEXT_WIDTH):
                    if context and context not in known_contexts:
                        known_contexts.append(context)

    rows: List[Candidate] = []
    floor = max(2, min_freq) if english else min_freq
    for zh, gates_found in gates.items():
        count = freq.get(zh, 0)
        if count < floor and "bracket" not in gates_found:
            continue
        if not english and not _edges_ok(zh):
            continue
        if gates_found == {"ngram"} and count < ngram_min_freq:
            continue
        rows.append(
            Candidate(
                zh=zh,
                freq=count,
                first_serial=first.get(zh, 0),
                last_serial=last.get(zh, 0),
                contexts=contexts.get(zh, []),
                gates=gates_found,
            )
        )
    rows.sort(
        key=lambda row: (
            -(row.freq + (BRACKET_WEIGHT if "bracket" in row.gates else 0)),
            -len(row.zh),
            row.zh,
        )
    )
    if not english:
        prune_contained(rows)
    return rows


def existing_candidates(
    terms: Sequence[str],
    corpus: str,
    chapters: Optional[Iterable[Tuple[int, str]]] = None,
) -> List[Candidate]:
    """Candidates for terms already in the store, for a details-only pass.

    Nothing is mined or filtered here: frequency, serials and contexts are read
    from the corpus so the model has the same evidence as a normal batch, but
    the flat term map stays the sole source of which terms exist. `chapters`
    lets the caller count each chapter once for the first and last serial.
    """
    rows: List[Candidate] = []
    seen: Set[str] = set()
    for zh in terms:
        term = str(zh or "")
        if not term or term in seen:
            continue
        seen.add(term)
        rows.append(
            Candidate(
                zh=term,
                contexts=_contexts_of(corpus, term, limit=CONTEXT_LIMIT, width=CONTEXT_WIDTH),
                gates={"existing"},
            )
        )

    if chapters is None:
        for row in rows:
            row.freq = corpus.count(row.zh)
        return rows

    for row in rows:
        for serial, text in chapters:
            count = text.count(row.zh)
            if not count:
                continue
            row.freq += count
            if not row.first_serial:
                row.first_serial = serial
            row.last_serial = serial
    return rows


def term_stats(
    terms: Sequence[str],
    chapters: Iterable[Tuple[int, str]],
) -> Dict[str, Dict[str, int]]:
    """Frequency and first/last serial for saved terms, from the chapter text.

    A term saved before the build stored these fields has no report columns.
    This fills them with local work only: one scan per term, no model call.
    """
    wanted = [str(term) for term in terms if term]
    stats = {
        term: {"freq": 0, "first_serial": 0, "last_serial": 0} for term in wanted
    }
    for serial, text in chapters:
        for term in wanted:
            count = text.count(term)
            if not count:
                continue
            row = stats[term]
            row["freq"] += count
            if not row["first_serial"]:
                row["first_serial"] = serial
            row["last_serial"] = serial
    return stats


def mark(
    rows: Sequence[Candidate],
    corpus: str,
    *,
    pinyin: bool = True,
) -> List[str]:
    """Add pinyin and the mechanical marks, and return what was skipped.

    `dup_en` and `two_en` need an `en`, so they belong to `validate()`;
    `type` and `gender` need the model pass. The preview skips pinyin because
    it does not show that field and the conversion is not free.
    """
    skipped: List[str] = []
    if pinyin:
        for row in rows:
            if not row.pinyin and CJK_TERM.match(row.zh):
                row.pinyin = _pinyin(row.zh)

    kept = [row for row in rows if row.status == "candidate"]

    # Occurrence index of every kept term: position -> [(start, end)].
    spans: Dict[int, List[Tuple[int, int]]] = {}
    for row in kept:
        for match in re.finditer(re.escape(row.zh), corpus):
            for position in range(match.start(), match.end()):
                spans.setdefault(position, []).append((match.start(), match.end()))

    # A short span that only occurs inside longer kept terms, and at least once
    # in modifier position, is a fragment. Head position (巡洋舰 in
    # 星际战列巡洋舰) and asserted rows (pos gate) are exempt.
    for row in kept:
        zh = row.zh
        if len(zh) > FRAGMENT_MAX or "pos" in row.gates:
            continue
        modifier_only = independent = False
        for match in re.finditer(re.escape(zh), corpus):
            covering = [
                span
                for span in spans.get(match.start(), [])
                if span[1] >= match.end() and (span[1] - span[0]) > len(zh)
            ]
            if not covering:
                independent = True
                continue
            if not any(span[1] == match.end() for span in covering):
                modifier_only = True
        if modifier_only and not independent:
            row.status = "rejected"
            row.dropped_reason = "fragment"
            row.add_conflict("fragment")

    # Nested: a shorter kept term contained in a longer one.
    kept = [row for row in rows if row.status == "candidate"]
    by_length = sorted(kept, key=lambda row: len(row.zh))
    for index, short in enumerate(by_length):
        for long in by_length[index + 1 :]:
            if len(long.zh) == len(short.zh):
                continue
            if short.zh in long.zh:
                short.add_conflict("nested")

    # Variant: same term after script normalisation (needs opencc).
    converter = _cc()
    if converter is None:
        skipped.append("variant (opencc not installed)")
    else:
        seen: Dict[str, Candidate] = {}
        for row in kept:
            key = converter.convert(row.zh)
            other = seen.get(key)
            if other is not None and other.zh != row.zh:
                other.add_conflict("variant")
                row.add_conflict("variant")
            seen.setdefault(key, row)

    rows = list(rows)
    for row in rows:
        row.conflict.sort(
            key=lambda code: CONFLICT_ORDER.index(code) if code in CONFLICT_ORDER else 99
        )
    return skipped


def _clean_aliases(
    raw: Sequence[str],
    zh: str,
    corpus: str,
    drops: List[Tuple[str, str, str]],
) -> List[str]:
    out: List[str] = []
    for alias in raw:
        alias = alias.strip()
        if not alias:
            continue
        if alias == zh:
            drops.append((zh, alias, "equals-zh"))
            continue
        if alias in out:
            continue
        if alias not in corpus:
            drops.append((zh, alias, "not-in-corpus"))
            continue
        out.append(alias)
    return out


def _merge_conflict(codes: Sequence[str], model: str) -> List[str]:
    merged = [code for code in codes if code]
    for code in (model or "").split(";"):
        code = code.strip()
        if code and code not in merged:
            merged.append(code)
    merged.sort(key=lambda code: CONFLICT_ORDER.index(code) if code in CONFLICT_ORDER else 99)
    return merged


@dataclass
class Validation:
    """The write gate's output: what to write and two separate message lists.

    `errors` are refused rows: that term is not written.
    `notes` are harmless normalizations, such as a cleared gender or a shared
    English rendering; the row is still written.
    `merged_aliases` holds aliases for targets saved by an earlier build; the
    caller must merge those into the stored records.
    """

    terms: Dict[str, str] = field(default_factory=dict)
    details: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    merged_aliases: Dict[str, List[str]] = field(default_factory=dict)


def validate(
    decisions: Dict[str, Dict[str, Any]],
    candidates: Sequence[Candidate],
    corpus: str,
    novel_id: str,
    *,
    details_for_all: bool = False,
    stored_terms: Optional[Dict[str, str]] = None,
    stored_details: Optional[Dict[str, Any]] = None,
) -> Validation:
    """Gate the model's decisions before they reach storage.

    * `terms` is the flat `zh -> en` map the prompts consume, approved rows only;
    * `details` is the schema-v2 record per `zh`, with the build statistics;
    * `errors` are refused rows; `notes` are harmless normalizations.

    A merge target is either a candidate in this batch or an approved term from
    `stored_terms`. A clear target supplies a missing alias; an unknown target
    is still refused. Aliases for a stored target go in `merged_aliases`.

    With `details_for_all`, every decided row gets a record, including rejected
    and merged ones. The details-only backfill needs that so a stored term the
    validator rejects is recorded instead of staying pending forever. A normal
    build leaves the flag off and keeps its approved-only records.

    A partial batch is legal: undecided candidates are reported, only decided
    rows are written.
    """
    result = Validation()
    errors = result.errors
    notes = result.notes
    alias_drops: List[Tuple[str, str, str]] = []
    by_zh: Dict[str, Candidate] = {row.zh: row for row in candidates}
    saved_terms = {str(zh): str(en) for zh, en in (stored_terms or {}).items() if en}
    saved_details = stored_details if isinstance(stored_details, dict) else {}
    decided: Set[str] = set()

    for zh, decision in decisions.items():
        zh = (zh or "").strip()
        row = by_zh.get(zh)
        if row is None:
            errors.append(f"unknown zh in decisions: {zh!r}")
            continue
        decided.add(zh)

        chosen_type = (decision.get("type") or "").strip()
        if chosen_type not in TYPES:
            notes.append(f"{zh}: type {chosen_type!r} coerced to other")
            chosen_type = "other"
        render = (decision.get("render") or "").strip() or "translate"
        if render not in RENDERS:
            notes.append(f"{zh}: render {render!r} coerced to translate")
            render = "translate"

        if chosen_type == "junk":
            chosen_type, render, en, status = "junk", "drop", "", "rejected"
        else:
            en = (decision.get("en") or "").strip()
            status = (decision.get("status") or "approved").strip()
            if status not in {"approved", "rejected", "merged"}:
                notes.append(f"{zh}: status {status!r} coerced to approved")
                status = "approved"
            if status == "merged":
                # A merged term is dropped; its row only records the target.
                render, en = "drop", ""
            elif render == "drop":
                en = ""
            elif render == "keep":
                en = en or zh
            elif not en:
                errors.append(f"{zh}: render={render} but en is empty")

        gender = (decision.get("gender") or "").strip()
        if gender not in GENDERS:
            notes.append(f"{zh}: gender {gender!r} coerced to blank")
            gender = ""
        if gender and chosen_type not in GENDER_TYPES:
            notes.append(f"{zh}: gender cleared (type={chosen_type})")
            gender = ""

        row.en = en
        row.type = chosen_type
        row.subtype = (decision.get("subtype") or "").strip()
        row.render = render
        row.gender = gender
        row.aliases = _clean_aliases(decision.get("aliases") or [], zh, corpus, alias_drops)
        row.notes = (decision.get("notes") or "").strip()
        row.confidence = (decision.get("confidence") or "").strip()
        row.pinyin_override = (decision.get("pinyin_override") or "").strip()
        row.status = status
        row.merged_into_zh = (decision.get("merged_into_zh") or "").strip()
        row.model_conflict = (decision.get("model_conflict") or "").strip()
        if status == "rejected":
            row.dropped_reason = row.notes or (
                "the model marked it junk"
                if chosen_type == "junk"
                else "the model rejected it"
            )
        elif status == "merged":
            target = row.merged_into_zh
            row.dropped_reason = (
                f"merged into {target}" if target else "the model dropped it"
            )
            if row.notes:
                row.dropped_reason += f": {row.notes}"
        by_zh[zh] = row

    # A merge needs an approved target. The model may forget to copy the alias,
    # so add it here. The target can be a term in this batch or a term saved by
    # an earlier build; both are explicit, and both get the alias.
    for zh, row in by_zh.items():
        target = row.merged_into_zh
        if row.status != "merged":
            # The target only means something on a merged row. The model often
            # leaves it filled on a rejected row; do not treat that as a failure.
            row.merged_into_zh = ""
            continue
        if not target:
            errors.append(f"{zh}: status=merged without merged_into_zh")
            continue
        target_row = by_zh.get(target)
        if target_row is not None:
            if target_row.status != "approved" or not target_row.en:
                errors.append(f"{zh}: merge target {target} is not an approved term")
            elif zh != target and zh not in target_row.aliases:
                # The model already named the target. Keep the merge and record
                # the alias here, so a forgotten field does not lose the term.
                target_row.aliases.append(zh)
        elif target in saved_terms:
            # The canonical term came from an earlier build. Add the alias to
            # its stored record; the caller saves that record.
            record = saved_details.get(target)
            aliases = record.get("aliases") if isinstance(record, dict) else None
            if zh != target and zh not in (aliases or []):
                result.merged_aliases.setdefault(target, []).append(zh)
        else:
            errors.append(f"{zh}: merged into unknown term {target}")
        row.render, row.en = "drop", ""

    # dup_en across approved rows.
    groups: Dict[str, List[Candidate]] = {}
    for row in by_zh.values():
        if row.status == "approved" and row.en and row.render not in {"keep", "drop"}:
            groups.setdefault(row.en.lower(), []).append(row)
    for en, rows in groups.items():
        if len(rows) < 2:
            continue
        for row in rows:
            row.add_conflict("dup_en")
        notes.append(f"dup_en: {en!r} shared by " + ", ".join(r.zh for r in rows))

    terms: Dict[str, str] = {}
    details: Dict[str, Dict[str, Any]] = {}
    for row in by_zh.values():
        if row.zh not in decided:
            continue
        row.conflict = _merge_conflict(row.conflict, row.model_conflict)
        approved = row.status == "approved" and bool(row.en)
        if approved:
            terms[row.zh] = row.en
        if approved or details_for_all:
            details[row.zh] = {
                "en": row.en,
                "type": row.type,
                "subtype": row.subtype,
                "render": row.render,
                "aliases": row.aliases,
                "gender": row.gender,
                "status": row.status,
                "notes": row.notes,
                "confidence": row.confidence,
                "pinyin": row.pinyin_override or row.pinyin,
                "pinyin_override": row.pinyin_override,
                "merged_into": row.merged_into_zh,
                "freq": row.freq,
                "first_serial": row.first_serial,
                "last_serial": row.last_serial,
            }

    result.terms = terms
    result.details = details
    notes.extend(f"alias dropped: {zh} -> {alias} ({why})" for zh, alias, why in alias_drops)
    return result


def with_merged_aliases(
    details: Dict[str, Dict[str, Any]],
    merged_aliases: Dict[str, List[str]],
    stored_details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Add new aliases to the record of a merge target saved earlier.

    The validator only sees this batch, so it records the alias here instead of
    editing a stored record. The result keeps every other stored field.
    """
    if not merged_aliases:
        return details
    updated = {key: dict(value) for key, value in details.items()}
    saved = stored_details or {}
    for target, aliases in merged_aliases.items():
        record = updated.get(target) or saved.get(target)
        record = dict(record) if isinstance(record, dict) else {}
        current = [str(alias) for alias in (record.get("aliases") or [])]
        for alias in aliases:
            if alias and alias not in current:
                current.append(alias)
        record["aliases"] = current
        updated[target] = record
    return updated


DECISION_SYSTEM = """You are a glossary editor for translated web novels.
You decide how recurring names and terms should be rendered, and you return one
strict JSON object with no prose, no markdown fences and no commentary."""


def decision_prompt(
    candidates: Sequence[Candidate],
    target: str = "en",
    known: Optional[Dict[str, str]] = None,
    source: str = "zh",
) -> str:
    """The batch prompt for the model pass: candidates, known terms, contract.

    `known` carries the approved terms from earlier batches. Only terms that
    appear in this batch's contexts are included, so the prompt stays bounded
    while a recurring name keeps the same rendering across batch boundaries.
    """
    from .llm.prompts import language_name

    target_name = language_name(target, "the target language")
    source_name = "English" if (source or "").lower().startswith("en") else "Chinese"
    lines = [
        f"Build a translation glossary for a {source_name} web novel into "
        f"{target_name} ({target}).",
        "",
        "Candidates, each with its exact source form, pinyin, corpus frequency, "
        "mining gates and up to two contexts:",
    ]
    for row in candidates:
        lines.extend(
            [
                "",
                f"TERM: {row.zh}",
                f"PINYIN: {row.pinyin or '-'}",
                f"FREQUENCY: {row.freq}",
                f"GATES: {', '.join(sorted(row.gates)) or '-'}",
            ]
        )
        lines.extend(f"CONTEXT: {context}" for context in row.contexts[:2])

    if known:
        contexts = [context for row in candidates for context in row.contexts]
        relevant = [
            (zh, en)
            for zh, en in sorted(known.items(), key=lambda item: (-len(item[0]), item[0]))
            if en and (zh in {row.zh for row in candidates} or any(zh in c for c in contexts))
        ][:120]
        if relevant:
            lines.extend(
                [
                    "",
                    "KNOWN APPROVED TERMS (use these exact renderings; do not rename them):",
                ]
            )
            lines.extend(f"KNOWN: {zh} => {en}" for zh, en in relevant)

    lines.extend(
        [
            "",
            "Return one JSON object keyed by the exact source term. Every value has:",
            "{",
            '  "en": "the chosen rendering in the target language",',
            '  "type": "person|title|honorific|place|organization|creature|item|skill|'
            'realm|bloodline|energy|concept|other|junk",',
            '  "render": "translate|transliterate|keep|drop",',
            '  "gender": "m|f|",',
            '  "aliases": ["other exact source forms found in the corpus"],',
            '  "subtype": "",',
            '  "status": "approved|rejected|merged",',
            '  "merged_into_zh": "",',
            '  "notes": "",',
            '  "confidence": "high|medium|low",',
            '  "pinyin_override": ""',
            "}",
            "Rules:",
            "- Use `person` for names; transliterate people and places (pinyin), and translate "
            "titles, organizations, skills, items, realms and concepts.",
            "- `aliases` must be exact strings that occur in the source corpus and must never "
            "equal the term itself.",
            '- Reject common words and fragments with `type: "junk"` or `status: "rejected"`. '
            "Put a short reason for every rejection in `notes`, for example: common noun, "
            "fragment, not a name, or duplicated meaning.",
            '- For a merge, use `status: "merged"` and point `merged_into_zh` at the canonical '
            "term: a TERM in this batch or a KNOWN approved term. The validator adds this "
            "term as that term's alias.",
            "- Set `merged_into_zh` only when `status` is `merged`.",
            "- Decide every listed term. Output only the JSON object.",
        ]
    )
    return "\n".join(lines)


def parse_decisions(text: str) -> Dict[str, Dict[str, Any]]:
    """Parse the model's JSON decisions, tolerating a fenced or wrapped reply.

    A malformed reply raises `ValueError`; the job reports the batch instead of
    writing a half-understood glossary. Aliases are normalised to a list because
    models sometimes return one comma-separated string.
    """
    raw = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", raw, re.IGNORECASE | re.DOTALL)
    if fenced:
        raw = fenced.group(1).strip()
    if not raw.startswith("{"):
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("The model did not return a JSON object")
        raw = raw[start : end + 1]

    data = json.loads(raw)
    if isinstance(data, dict):
        for key in ("decisions", "glossary", "terms"):
            nested = data.get(key)
            if isinstance(nested, dict):
                data = nested
                break
    if not isinstance(data, dict):
        raise ValueError("The model did not return a JSON object keyed by term")

    decisions: Dict[str, Dict[str, Any]] = {}
    for key, value in data.items():
        zh = str(key).strip()
        if not zh:
            continue
        if isinstance(value, str):
            value = {"en": value}
        if not isinstance(value, dict):
            raise ValueError(f"The decision for {zh!r} is not an object")
        row: Dict[str, Any] = dict(value)
        aliases = row.get("aliases")
        if isinstance(aliases, str):
            row["aliases"] = [
                part.strip() for part in re.split(r"[,，;；]", aliases) if part.strip()
            ]
        elif isinstance(aliases, (list, tuple)):
            row["aliases"] = [str(alias).strip() for alias in aliases if str(alias).strip()]
        else:
            row["aliases"] = []
        decisions[zh] = row

    if not decisions:
        raise ValueError("The model returned no term decisions")
    return decisions


def _version(value: Any) -> int:
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return 1


def live_versions(terms: Dict[str, str], extra: Optional[Dict[str, Any]]) -> Dict[str, int]:
    """The current version of every live term. Legacy terms start at 1."""
    raw = (extra or {}).get("versions")
    if not isinstance(raw, dict):
        raw = {}
    return {str(term): _version(raw.get(term, 1)) for term in terms if str(term)}


def live_locks(terms: Dict[str, str], extra: Optional[Dict[str, Any]]) -> List[str]:
    """Locked terms that still exist in the flat map, sorted for stable JSON."""
    raw = (extra or {}).get("locked")
    if not isinstance(raw, (list, tuple, set)):
        return []
    live = set(terms)
    return sorted({str(term) for term in raw if str(term) in live})


def next_versions(
    old_terms: Dict[str, str],
    new_terms: Dict[str, str],
    versions: Optional[Dict[str, Any]],
) -> Dict[str, int]:
    """Advance a version only when the saved rendering changes.

    Removed terms keep their version as a tombstone. Re-adding one starts above
    its tombstone, so a chapter that used the old rendering still counts stale.
    """
    history = {str(term): _version(value) for term, value in (versions or {}).items()}
    updated = dict(history)
    for term, rendering in new_terms.items():
        previous = history.get(term)
        if term in old_terms:
            base = previous if previous is not None else 1
            if old_terms[term] != rendering:
                base += 1
        else:
            base = 1 if previous is None else previous + 1
        updated[term] = base
    return updated


def used_versions(extra: Optional[Dict[str, Any]]) -> Dict[str, int]:
    """The term versions recorded on one chapter translation."""
    raw = (extra or {}).get("glossary_used")
    if not isinstance(raw, dict):
        return {}
    return {str(term): _version(value) for term, value in raw.items() if str(term)}


def stale_used(
    used: Dict[str, int],
    current: Dict[str, int],
) -> List[Dict[str, Any]]:
    """Compare one used map against an already computed live version map."""
    stale: List[Dict[str, Any]] = []
    for term, used_version in sorted(used.items()):
        live_version = current.get(term)
        if live_version is None or live_version != used_version:
            stale.append(
                {
                    "source": term,
                    "used": used_version,
                    "current": live_version,
                }
            )
    return stale


def translation_is_stale(
    extra: Optional[Dict[str, Any]],
    current: Dict[str, int],
) -> bool:
    """A legacy translation without `glossary_used` is never stale.

    `current` is the live version map, as returned by `live_versions`.
    """
    used = used_versions(extra)
    return bool(used) and bool(stale_used(used, current))


def summary_is_stale(
    extra: Optional[Dict[str, Any]],
    current: Dict[str, int],
) -> bool:
    """A summary uses the same `glossary_used` shape as a translation."""
    return translation_is_stale(extra, current)


def merge_details(
    terms: Dict[str, str],
    *sources: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Merge validator records, keeping only keys that are still terms.

    Later sources win. A removed or renamed term leaves no record behind, so a
    flat save cannot accumulate orphaned details.
    """
    live = set(terms)
    merged: Dict[str, Any] = {}
    for source in sources:
        if not source:
            continue
        merged.update({key: value for key, value in source.items() if key in live})
    return merged


# The CSV review format. The header drives the import, so columns may be
# reordered, and extra columns are ignored instead of rejected. The report
# columns describe the build; import ignores them because a CSV cannot set them.
CSV_COLUMNS = (
    "zh",
    "en",
    "type",
    "subtype",
    "render",
    "gender",
    "aliases",
    "status",
    "notes",
    "pinyin_override",
    "merged_into",
    "locked",
    "freebuff_verdict",
    "freebuff_reason",
    "confidence",
    "pinyin",
    "freq",
    "first_serial",
    "last_serial",
)
CSV_ALIAS_SEPARATOR = "|"
CSV_REJECTED_STATUSES = {"rejected", "junk", "merged"}
# Older review files use these names; the importer reads them too. Columns for
# another reviewer (claude_verdict, claude_reason) stay in the file and are
# ignored, so two reviews can sit side by side in one spreadsheet.
CSV_HEADER_ALIASES = {
    "source": "zh",
    "translation": "en",
    "call": "freebuff_verdict",
    "reason": "freebuff_reason",
}
# The calls a review may use. Any other call is reported and skipped.
REVIEW_CALLS = ("keep", "drop", "merge", "fix", "check")


def normalized_review(entry: Optional[Dict[str, Any]]) -> Tuple[str, str]:
    """One review record as `(call, reason)`, with an unknown call cleared."""
    record = entry or {}
    call = str(record.get("call") or "").strip().lower()
    if call not in REVIEW_CALLS:
        call = ""
    reason = " ".join(str(record.get("reason") or "").split())
    return call, reason


def merge_review(
    stored: Optional[Dict[str, Any]],
    updates: Optional[Dict[str, Any]],
    live: Iterable[str],
) -> Dict[str, Dict[str, str]]:
    """Review records for live terms only. A blank call removes the record.

    Both the CSV import and the app save go through here, so a review always
    has the same shape: `{zh: {"call": ..., "reason": ...}}`.
    """
    keep = {str(term) for term in live if term}
    review: Dict[str, Dict[str, str]] = {}
    for zh, entry in (stored or {}).items():
        if zh in keep and isinstance(entry, dict):
            call, reason = normalized_review(entry)
            if call:
                review[zh] = {"call": call, "reason": reason}
    for zh, entry in (updates or {}).items():
        if zh not in keep or not isinstance(entry, dict):
            continue
        call, reason = normalized_review(entry)
        if call:
            review[zh] = {"call": call, "reason": reason}
        else:
            review.pop(zh, None)
    return review


@dataclass
class CsvTable:
    """A parsed glossary CSV: its columns, its rows by source term, warnings."""

    columns: Set[str]
    rows: List[Dict[str, str]]
    warnings: List[str] = field(default_factory=list)


def normalized_detail(detail: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The CSV-visible shape of a detail record, with blanks for absent keys.

    Both sides of an import comparison go through this, so a record written by
    the build (`{"type": "item"}`) and the same record after a round trip are
    equal. Fields that the CSV does not carry (`confidence`) stay outside it.
    """
    record = detail or {}
    aliases = record.get("aliases") or []
    if not isinstance(aliases, (list, tuple)):
        aliases = [str(aliases)]
    return {
        "en": str(record.get("en") or ""),
        "type": str(record.get("type") or ""),
        "subtype": str(record.get("subtype") or ""),
        "render": str(record.get("render") or ""),
        "gender": str(record.get("gender") or ""),
        "aliases": [str(alias) for alias in aliases],
        "status": str(record.get("status") or ""),
        "notes": str(record.get("notes") or ""),
        "pinyin": str(record.get("pinyin") or ""),
        "pinyin_override": str(record.get("pinyin_override") or ""),
        "merged_into": str(record.get("merged_into") or ""),
    }


def csv_row(
    zh: str,
    en: str,
    detail: Optional[Dict[str, Any]] = None,
    locked: bool = False,
    verdict: str = "",
    reason: str = "",
) -> List[str]:
    """One editable CSV row. Export and the import comparison share this shape.

    `verdict` and `reason` are this app's review, which lives outside the detail
    record. The report columns (`csv_report_cells`) come after this row on
    export only, because an import cannot set them.
    """
    record = normalized_detail(detail)
    return [
        zh,
        en,
        record["type"],
        record["subtype"],
        record["render"],
        record["gender"],
        CSV_ALIAS_SEPARATOR.join(record["aliases"]),
        record["status"] or "approved",
        record["notes"],
        record["pinyin_override"],
        record["merged_into"],
        "true" if locked else "false",
        verdict,
        reason,
    ]


def csv_report_cells(detail: Optional[Dict[str, Any]] = None) -> List[str]:
    """The read-only report columns: confidence, pinyin and build statistics.

    A hand-added term or an older build can lack these, so blanks are legal.
    """
    record = detail or {}
    values = (
        record.get("confidence"),
        record.get("pinyin") or record.get("pinyin_override"),
        record.get("freq"),
        record.get("first_serial"),
        record.get("last_serial"),
    )
    return ["" if value is None else str(value) for value in values]


def export_glossary_csv(
    terms: Dict[str, str],
    details: Optional[Dict[str, Any]] = None,
    locked: Optional[Iterable[str]] = None,
    rejected: Optional[Iterable[str]] = None,
    rejections: Optional[Dict[str, str]] = None,
    review: Optional[Dict[str, Dict[str, str]]] = None,
) -> str:
    """One CSV for hand review: UTF-8 BOM, LF line endings, one row per term.

    Rejected terms are written too, with an empty `en` and `status=rejected`, so
    a full export/import round trip keeps them. Live terms come first.
    `freebuff_verdict` and `freebuff_reason` carry the saved review, so a review
    file can be loaded again. The five report columns after the review are
    informational; import ignores them.
    """
    records = details or {}
    reviews = review or {}
    locked_set = {str(term) for term in (locked or [])}
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for zh in sorted(terms):
        detail = records.get(zh)
        verdict, reason = normalized_review(reviews.get(zh))
        writer.writerow(
            csv_row(zh, terms[zh], detail, zh in locked_set, verdict, reason)
            + csv_report_cells(detail)
        )
    rejected_only = {str(term) for term in (rejected or []) if str(term)} - set(terms)
    reasons = rejections or {}
    for zh in sorted(rejected_only):
        existing = records.get(zh) or {}
        record = {
            **existing,
            "status": "rejected",
            "notes": str(reasons.get(zh) or existing.get("notes") or ""),
        }
        verdict, reason = normalized_review(reviews.get(zh))
        writer.writerow(
            csv_row(zh, "", record, False, verdict, reason) + csv_report_cells(record)
        )
    return "\ufeff" + buffer.getvalue()


def parse_glossary_csv(text: Any) -> CsvTable:
    """Read a glossary CSV by its header, tolerating BOM, CRLF and extra columns.

    The last row for a duplicate source term wins and is reported. Rows without
    a source term are reported and skipped. `en` is required in the header, but
    an empty cell is legal for a rejected row.
    """
    if isinstance(text, (bytes, bytearray)):
        try:
            text = bytes(text).decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError("The CSV file must be UTF-8") from error
    if not isinstance(text, str):
        raise ValueError("The CSV file must be UTF-8 text")
    text = text.lstrip("\ufeff")
    if not text.strip():
        raise ValueError("The CSV file is empty")

    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as error:
        raise ValueError(f"The CSV file is not valid: {error}") from error
    if not rows:
        raise ValueError("The CSV file is empty")

    header = [" ".join(cell.strip().lower().split()) for cell in rows[0]]
    index: Dict[str, int] = {}
    for position, name in enumerate(header):
        name = CSV_HEADER_ALIASES.get(name, name)
        if name and name not in index:
            index[name] = position
    for required in ("zh", "en"):
        if required not in index:
            raise ValueError(f"The CSV file needs a {required} column")

    warnings: List[str] = []
    by_zh: Dict[str, Dict[str, str]] = {}
    for line, cells in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in cells):
            continue
        values = {
            name: (cells[position].strip() if position < len(cells) else "")
            for name, position in index.items()
        }
        zh = values.get("zh", "")
        if not zh:
            warnings.append(f"Line {line}: skipped, the zh cell is empty")
            continue
        if zh in by_zh:
            warnings.append(f"{zh}: duplicate source term, the last row wins")
        by_zh[zh] = values

    return CsvTable(columns=set(index), rows=list(by_zh.values()), warnings=warnings)


def gate(terms: Dict[str, str]) -> Tuple[Dict[str, str], List[str]]:
    """Structural gate for a flat glossary PUT (the model or an admin edit).

    No corpus is available on this path, so only what can be checked here is:
    empty keys and values are dropped, whitespace is normalised, and two `zh`
    sharing one `en` are reported. The corpus-level rules live in `validate()`,
    which needs the novel text.
    """
    cleaned: Dict[str, str] = {}
    errors: List[str] = []
    for zh, en in terms.items():
        key = " ".join((zh or "").split())
        value = " ".join((en or "").split())
        if not key:
            errors.append("dropped a term with an empty source")
            continue
        if not value:
            errors.append(f"{key}: dropped, empty translation")
            continue
        cleaned[key] = value

    by_en: Dict[str, List[str]] = {}
    for zh, en in cleaned.items():
        by_en.setdefault(en.lower(), []).append(zh)
    for en, sources in by_en.items():
        if len(sources) > 1:
            errors.append(f"dup_en: {en!r} shared by " + ", ".join(sources))
    return cleaned, errors
