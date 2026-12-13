from typing import List, Optional

from pydantic import BaseModel, Field

from ...dao import LanguageCode


class SummarizeChaptersRequest(BaseModel):
    chapters: List[str] = Field(description="Chapter ids to summarize")
    profiles: List[str] = Field(
        default_factory=list,
        description="Summary profile names; empty means every configured profile",
    )
    language: Optional[LanguageCode] = Field(
        default=None, description="Alias of target_language, kept for older clients"
    )
    target_language: Optional[str] = Field(
        default=None,
        description="Language to summarize in (default: translator.target_language, `en`)",
    )
    chapters_per_request: int = Field(
        default=1,
        ge=1,
        le=50,
        description="Group size per model request; 1 means one chapter per request",
    )
    model: Optional[str] = Field(
        default=None, description="Catalog model id; omit to use the configured model"
    )
    redo: bool = Field(default=False, description="Regenerate summaries that already exist")


class NarrateChaptersRequest(BaseModel):
    chapters: List[str] = Field(description="Chapter ids to narrate")
    sources: List[str] = Field(
        default_factory=lambda: ["full"],
        description="'full' for the chapter text, 'summary' for its summaries",
    )
    profiles: List[str] = Field(
        default_factory=list, description="Summary profiles to narrate when source is 'summary'"
    )
    language: Optional[LanguageCode] = Field(
        default=None, description="Alias of target_language, kept for older clients"
    )
    target_language: Optional[str] = Field(
        default=None,
        description="Language to narrate in (default: translator.target_language, `en`)",
    )
    voice: Optional[str] = Field(default=None, description="Narrator voice")
    system_voice: Optional[str] = Field(default=None, description="Voice for [system] messages")
    rate: Optional[str] = Field(default=None, description="Edge TTS rate, e.g. '+0%'")
    pitch: Optional[str] = Field(default=None, description="Edge TTS pitch, e.g. '+0Hz'")
