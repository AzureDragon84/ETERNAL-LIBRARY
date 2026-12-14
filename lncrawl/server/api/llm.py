from typing import List, Optional

from fastapi import APIRouter, Body, Path
from pydantic import BaseModel, Field

from ...context import ctx
from ...exceptions import ServerErrors
from ...services.calculator import estimate
from ...services.llm.gemini import LLMError
from ...services.llm.models import (
    DEFAULT_SUMMARY_MODEL,
    DEFAULT_TRANSLATION_MODEL,
    catalog,
    require,
    safe_caps,
)

router = APIRouter()


class KeysRequest(BaseModel):
    text: str = Field(
        default="",
        description=(
            "One key per line: AQ.Ab8..., KEY,projectA, NAME=KEY,projectA. "
            "Google stopped issuing AIza... keys, so they are rejected here. "
            "A bare key gets its own project (p1, p2, ...), so each one has its own quota."
        ),
    )


class KeyTestRequest(BaseModel):
    name: str = Field(description="Stored key name")


class ProfilesRequest(BaseModel):
    profiles: List[dict] = Field(description="Named summary length bands")


class EstimateRequest(BaseModel):
    novel_id: str = Field(description="Novel id or slug")
    chapter_serials: List[int] = Field(default_factory=list, description="Chapter serials to price")
    operation: str = Field(default="translate", description="translate or summary")
    model: Optional[str] = Field(default=None, description="Model id; default per operation")
    profile: Optional[str] = Field(default=None, description="Summary profile for summary")
    chapters_per_request: Optional[int] = Field(
        default=None, ge=1, le=100, description="Maximum chapters in one summary request"
    )
    target_language: Optional[str] = Field(
        default=None, description="Target language; defaults to translator.target_language"
    )


@router.get("/status", summary="Provider, keys and pool status")
def status() -> dict:
    return ctx.llm.status()


@router.get("/models", summary="Model catalog with per-project caps")
def models() -> dict:
    cfg = ctx.config.translator
    factors = (cfg.quota_rpm_factor, cfg.quota_tpm_factor, cfg.quota_rpd_factor)
    return {
        "models": [{**row, "safe": safe_caps(require(row["id"]), *factors)} for row in catalog()],
        "defaults": {
            "translate": DEFAULT_TRANSLATION_MODEL,
            "summary": DEFAULT_SUMMARY_MODEL,
        },
        "selected": {"translate": cfg.model, "summary": cfg.summary_model},
        "factors": {"rpm": factors[0], "tpm": factors[1], "rpd": factors[2]},
    }


@router.get("/keys", summary="List stored keys (masked)")
def list_keys() -> dict:
    return {
        "provider": "fake" if ctx.llm.is_fake else "gemini",
        "keys": ctx.llm.store.list(),
        "projects": ctx.llm.store.projects(),
    }


@router.post("/keys", summary="Add keys from pasted lines")
def add_keys(body: KeysRequest = Body()) -> dict:
    result = ctx.llm.store.add_text(body.text)
    ctx.llm.reload()
    return result


@router.delete("/keys/{name}", summary="Remove a stored key")
def remove_key(name: str = Path()) -> dict:
    removed = ctx.llm.store.remove(name)
    ctx.llm.reload()
    return {"removed": removed}


@router.post("/test", summary="Send one tiny request with a stored key")
def test_key(body: KeyTestRequest = Body()) -> dict:
    try:
        return ctx.llm.test(body.name)
    except LLMError as error:
        return {"ok": False, "error": str(error)}
    except Exception as error:  # network failures should not 500 the dashboard
        return {"ok": False, "error": f"{type(error).__name__}: {error}"}


@router.get("/pool", summary="Per-project quota usage")
def pool() -> dict:
    return {
        "provider": "fake" if ctx.llm.is_fake else "gemini",
        "units": ctx.llm.pool.snapshot(),
        "limits": {
            task: {
                "model": ctx.llm.limits(task).model,
                "rpm": ctx.llm.limits(task).rpm,
                "tpm": ctx.llm.limits(task).tpm,
                "rpd": ctx.llm.limits(task).rpd,
            }
            for task in ("translate", "summary")
        },
    }


@router.get("/ledger", summary="Per project/model quota meters and history")
def ledger(window: str = "day") -> dict:
    return ctx.llm.ledger_report(window)


@router.post("/estimate", summary="Price a chapter range and pack summary groups")
def estimate_range(body: EstimateRequest = Body()) -> dict:
    try:
        return estimate(
            body.novel_id,
            body.chapter_serials,
            operation=body.operation,
            model=body.model,
            profile=body.profile,
            chapters_per_request=body.chapters_per_request,
            target_language=body.target_language,
        )
    except ValueError as error:
        raise ServerErrors.invalid_request.with_extra(str(error)) from error


@router.get("/profiles", summary="Summary profiles and narration defaults")
def get_profiles() -> dict:
    cfg = ctx.config.translator
    return {
        "profiles": cfg.summary_profiles,
        "narration": {
            "voice": cfg.narration_voice,
            "system_voice": cfg.narration_system_voice,
            "rate": cfg.narration_rate,
            "pitch": cfg.narration_pitch,
        },
        "summary_chapters_per_request": cfg.summary_chapters_per_request,
        "request_token_budget": cfg.request_token_budget,
        "target_language": cfg.target_language,
    }


@router.put("/profiles", summary="Replace the summary profiles")
def set_profiles(body: ProfilesRequest = Body()) -> dict:
    ctx.config.translator.summary_profiles = body.profiles
    return {"profiles": ctx.config.translator.summary_profiles}


@router.put("/narration-voices", summary="Update narration defaults")
def set_narration(
    voice: Optional[str] = Body(default=None),
    system_voice: Optional[str] = Body(default=None),
    rate: Optional[str] = Body(default=None),
    pitch: Optional[str] = Body(default=None),
) -> dict:
    cfg = ctx.config.translator
    if voice is not None:
        cfg.narration_voice = voice
    if system_voice is not None:
        cfg.narration_system_voice = system_voice
    if rate is not None:
        cfg.narration_rate = rate
    if pitch is not None:
        cfg.narration_pitch = pitch
    return get_profiles()["narration"]
