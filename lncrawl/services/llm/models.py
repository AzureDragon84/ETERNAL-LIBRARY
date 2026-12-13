"""Gemini model catalog.

One entry per model the translator may select, with the published per-project
free-tier limits. RPM and RPD are multiplied by the number of distinct GCP
projects; TPM is not pooled, so every request reserves against one project's
ceiling (see `PLAN_LLM.md`, "Capacity and quota model").

`rpm`/`tpm`/`rpd` are the raw published caps. The pool applies the safe factors
from `config.translator` (75% RPM, 90% TPM, 100% RPD by default), which is why
`gemini-3.5-flash-lite` runs at 11 RPM / 225k TPM / 500 RPD rather than 15/250k.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, List, Optional

DEFAULT_TRANSLATION_MODEL = "gemini-3.5-flash-lite"
DEFAULT_SUMMARY_MODEL = "gemini-3.5-flash-lite"


@dataclass(frozen=True)
class ModelSpec:
    id: str
    label: str
    rpm: int
    tpm: int
    rpd: int
    context: int = 1_048_576
    max_output: int = 65_536
    thinking: bool = True
    thinking_budget_zero: bool = True


MODELS: Dict[str, ModelSpec] = {
    "gemini-3.8-flash": ModelSpec(
        id="gemini-3.8-flash",
        label="Gemini 3.8 Flash",
        rpm=5,
        tpm=250_000,
        rpd=20,
    ),
    "gemini-3.5-flash-lite": ModelSpec(
        id="gemini-3.5-flash-lite",
        label="Gemini 3.5 Flash-Lite",
        rpm=15,
        tpm=250_000,
        rpd=500,
        # 3.5 rejects thinkingBudget 0 with INVALID_ARGUMENT; leave the
        # provider default in place instead of disabling reasoning.
        thinking_budget_zero=False,
    ),
    "gemini-3.1-flash-lite": ModelSpec(
        id="gemini-3.1-flash-lite",
        label="Gemini 3.1 Flash-Lite",
        rpm=15,
        tpm=250_000,
        rpd=500,
    ),
}


def get(model: str) -> Optional[ModelSpec]:
    return MODELS.get((model or "").strip())


def require(model: str) -> ModelSpec:
    spec = get(model)
    if spec is None:
        known = ", ".join(MODELS)
        raise ValueError(f"Unknown model {model!r}. Choose one of: {known}")
    return spec


def safe_caps(
    spec: ModelSpec,
    rpm_factor: float = 0.75,
    tpm_factor: float = 0.9,
    rpd_factor: float = 1.0,
) -> Dict[str, int]:
    """Caps after the safety factors, per project and model."""
    return {
        "rpm": max(1, int(spec.rpm * rpm_factor)),
        "tpm": max(1000, int(spec.tpm * tpm_factor)),
        "rpd": max(1, int(spec.rpd * rpd_factor)),
    }


def catalog() -> List[dict]:
    """Serializable rows for the admin API and the dashboard."""
    rows: List[dict] = []
    for spec in MODELS.values():
        row = asdict(spec)
        row["default_for"] = [
            task
            for task, model in (
                ("translate", DEFAULT_TRANSLATION_MODEL),
                ("summary", DEFAULT_SUMMARY_MODEL),
            )
            if model == spec.id
        ]
        rows.append(row)
    return rows
