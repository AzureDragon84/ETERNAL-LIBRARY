"""Token/time calculator for the dashboard (PLAN_LLM.md B10).

The calculator is the job's own packer: chapters are priced with the same
estimators the services use, and summary groups are packed with the same
`pack_groups` call as `plan_groups()`. What the panel promises is therefore what
a job runs, not a second estimate.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

from ..context import ctx
from .coverage import NotTranslated, read_source, resolve_language, summary_source
from .llm.estimate import estimate_words, pack_groups, summary_tokens, translation_tokens
from .llm.models import require, safe_caps
from .llm.prompts import system_prompt
from .llm.translate import html_to_text
from .summarizer import SUMMARY_SYSTEM, find_profile, words_for


def _raw_source(chapter) -> Dict[str, Any]:
    if not chapter.is_available:
        raise RuntimeError(f"Chapter {chapter.serial} has no content")
    text = html_to_text(ctx.files.load_text(chapter.content_file))
    if not text.strip():
        raise RuntimeError(f"Chapter {chapter.serial} has no text")
    return {"text": text}


def estimate(
    novel_id: str,
    chapter_serials: Optional[Sequence[int]] = None,
    *,
    operation: str = "translate",
    model: Optional[str] = None,
    profile: Optional[str] = None,
    chapters_per_request: Optional[int] = None,
    target_language: Optional[str] = None,
) -> Dict[str, Any]:
    """Price a chapter range for translation or summary.

    Raises `ValueError` for bad input (unknown operation/profile/model, no
    chapters). A summary range with missing translations is still priced from
    the raw text, with a warning, so the panel stays usable before the
    translate-missing preflight runs.
    """
    op = (operation or "translate").strip().lower()
    if op not in ("translate", "summary"):
        raise ValueError(f"Unknown operation {operation!r}; choose translate or summary")

    cfg = ctx.config.translator
    novel = ctx.novels.get(novel_id)
    serials = [int(serial) for serial in (chapter_serials or [])]
    if not serials:
        raise ValueError("Pick at least one chapter")

    chosen_model = (model or "").strip() or (cfg.summary_model if op == "summary" else cfg.model)
    spec = require(chosen_model)
    caps = safe_caps(spec, cfg.quota_rpm_factor, cfg.quota_tpm_factor, cfg.quota_rpd_factor)
    max_output = cfg.summary_max_output_tokens if op == "summary" else cfg.max_output_tokens
    max_output = max(256, min(int(max_output), spec.max_output))
    budget = max(1000, int(cfg.request_token_budget or 60_000))
    target = resolve_language(target_language)

    chosen_profile = None
    if op == "summary":
        name = (profile or "").strip()
        if not name:
            configured = ctx.summarizer.profiles()
            if not configured:
                raise ValueError("No summary profiles configured")
            name = configured[0].name
        chosen_profile = find_profile(name)
        if chosen_profile is None:
            raise ValueError(f"Unknown summary profile: {name!r}")

    warnings: List[str] = []
    items: List[Dict[str, Any]] = []
    missing = 0
    source_mode = summary_source() if op == "summary" else "translation"
    for serial in serials:
        chapter = ctx.chapters.find(novel.id, serial)
        if op == "summary":
            try:
                source = read_source(
                    chapter,
                    target,
                    allow_source=source_mode != "translation",
                    prefer_source=source_mode == "source",
                )
            except NotTranslated:
                missing += 1
                source = _raw_source(chapter)
            if chosen_profile is None:
                raise ValueError("No summary profile selected")
            low, high = words_for(estimate_words(source["text"]), chosen_profile)
            price = summary_tokens(
                source["text"],
                low,
                high,
                SUMMARY_SYSTEM,
                max_output=max_output,
            )
        else:
            source = _raw_source(chapter)
            price = translation_tokens(
                source["text"],
                system_prompt(ctx.config.translator.censor),
                max_output=max_output,
            )
        items.append({"serial": serial, "price": price})

    if missing:
        warnings.append(
            f"{missing} chapter(s) have no {target} translation; the estimate uses the raw text"
        )

    if op == "summary":
        cap = max(1, int(chapters_per_request or cfg.summary_chapters_per_request or 25))
        groups = pack_groups(items, budget, lambda item: item["price"].reserve, cap)
    else:
        groups = [[item] for item in items]
        cap = 1

    group_sizes = [len(group) for group in groups]
    group_costs = [sum(item["price"].reserve for item in group) for group in groups]
    requests = len(groups)
    count = max(1, len(items))
    total_input = sum(item["price"].input_tokens for item in items)
    total_output = sum(item["price"].output_tokens for item in items)
    total_reserved = sum(item["price"].reserve for item in items)

    project_count = len(ctx.llm.store.projects())
    projects = max(1, project_count)
    rpd_capacity = caps["rpd"] * projects
    rpm_capacity = caps["rpm"] * projects
    concurrency = max(1, min(8, rpm_capacity))
    eta_seconds = math.ceil(requests / concurrency) * 30 if requests else 0

    if requests > rpd_capacity:
        warnings.append(
            f"{requests} requests exceed the daily cap of {rpd_capacity} "
            f"({caps['rpd']} × {projects} project(s))"
        )
    if spec.rpd <= 20:
        warnings.append(
            f"{spec.label} allows {spec.rpd} requests/day per project; it is a spot-check model"
        )
    largest = max(group_costs) if group_costs else 0
    if largest > budget:
        warnings.append(
            f"A request reserving {largest} tokens is over the {budget}-token budget; "
            "a chapter this large fails as chapter_too_large unless split"
        )
    if largest > caps["tpm"]:
        warnings.append(
            f"A request reserving {largest} tokens exceeds the per-project TPM cap ({caps['tpm']})"
        )
    if ctx.llm.is_fake:
        warnings.append("Fake provider: estimates are for planning; no quota is consumed")
    elif project_count == 0:
        warnings.append("No API keys configured; jobs refuse until a key is added")

    return {
        "novel_id": novel.id,
        "novel_title": novel.title,
        "operation": op,
        "model": chosen_model,
        "profile": chosen_profile.name if chosen_profile else "",
        "language": target,
        "chapters": len(items),
        "chapter_serials": [item["serial"] for item in items],
        "per_chapter": {
            "input_tokens": round(total_input / count),
            "output_tokens": round(total_output / count),
            "reserve": round(total_reserved / count),
        },
        "total_input": total_input,
        "total_output": total_output,
        "total_reserved": total_reserved,
        "requests": requests,
        "chapters_per_request": max(group_sizes) if group_sizes else 0,
        "groups": group_sizes,
        "fits_rpd": requests <= rpd_capacity,
        "rpd_capacity": rpd_capacity,
        "eta_seconds": eta_seconds,
        "warnings": warnings,
    }
