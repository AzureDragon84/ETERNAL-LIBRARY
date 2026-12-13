"""Typed response models for coverage, summaries and narrations.

These payloads used to be bare dicts/lists, which kept them out of the OpenAPI
schema and made the generated client treat them as ``any``. The field names
match the JSON the reader already consumes.
"""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from ...dao import Artifact


class CoverageCounts(BaseModel):
    chapters: int
    translated: int
    native: int
    ready: int
    stale: int = 0
    missing: int
    summarized: Dict[str, int]
    narrated: Dict[str, int]


class CoverageChapter(BaseModel):
    id: str
    serial: int
    title: str
    volume_id: Optional[str] = None
    translated: bool
    native: bool
    stale: bool = False
    ready: bool
    summary_ready: bool = True
    summaries: List[str]
    narrations: List[str]


class CoverageVolume(CoverageCounts):
    volume_id: Optional[str] = None
    serial: int
    title: str


class MissingTranslation(BaseModel):
    id: str
    serial: int
    title: str


class NovelCoverage(BaseModel):
    novel_id: str
    novel_title: str
    language: str
    novel_language: Optional[str] = None
    summary_source: str = "translation"
    profiles: List[str]
    totals: CoverageCounts
    volumes: List[CoverageVolume]
    chapters: List[CoverageChapter]
    missing_translation: List[MissingTranslation]


class TranslationEstimateRequest(BaseModel):
    novel_id: str = Field(description="Novel id or slug")
    chapter_serials: List[int] = Field(default_factory=list, description="Chapter serials to price")
    target_language: Optional[str] = Field(
        default=None, description="Target language; defaults to translator.target_language"
    )


class TranslationEstimatePerChapter(BaseModel):
    input_tokens: int
    output_tokens: int
    reserve: int


class TranslationEstimate(BaseModel):
    novel_id: str
    novel_title: str
    operation: str
    model: str
    profile: str
    language: str
    chapters: int
    chapter_serials: List[int]
    per_chapter: TranslationEstimatePerChapter
    total_input: int
    total_output: int
    total_reserved: int
    requests: int
    chapters_per_request: int
    groups: List[int]
    fits_rpd: bool
    rpd_capacity: int
    eta_seconds: int
    warnings: List[str]


class ChapterSummaryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    novel_id: str
    chapter_serial: int
    chapter_title: str
    language: str
    profile: str
    word_count: int
    summary_words: int
    min_pct: int
    max_pct: int
    model: str
    job_id: Optional[str] = None
    content_hash: str
    content_file: str
    is_available: bool
    stale: bool = False
    created_at: int
    updated_at: int
    extra: Dict[str, Any]


class SummaryPageItem(BaseModel):
    id: str
    novel_id: str
    chapter_serial: int
    chapter_title: str
    language: str
    profile: str
    word_count: int
    summary_words: int
    min_pct: int
    max_pct: int
    model: str
    job_id: Optional[str] = None
    available: bool
    stale: bool = False
    created_at: int
    updated_at: int
    extra: Dict[str, Any]


class SummaryPage(BaseModel):
    total: int
    offset: int
    limit: int
    items: List[SummaryPageItem]


class SummaryDetail(BaseModel):
    summary: ChapterSummaryItem
    content: str


class NarrationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    novel_id: str
    chapter_id: str
    chapter_serial: int
    language: str
    source: str
    profile: str
    summary_id: Optional[str] = None
    voice: str
    system_voice: str
    rate: str
    pitch: str
    duration: int
    audio_artifact_id: Optional[str] = None
    srt_artifact_id: Optional[str] = None
    created_at: int
    updated_at: int
    extra: Dict[str, Any]


class NarrationDetail(BaseModel):
    narration: NarrationItem
    audio: Optional[Artifact] = Field(default=None)
    srt: Optional[Artifact] = Field(default=None)


Glossary = Dict[str, str]
GlossaryMap = Dict[str, Glossary]


class GlossaryEntry(BaseModel):
    """One language's glossary with the validator's rich per-term records."""

    terms: Glossary
    details: Dict[str, Any] = Field(default_factory=dict)
    rejected: List[str] = Field(default_factory=list)
    rejections: Dict[str, str] = Field(default_factory=dict)
    versions: Dict[str, int] = Field(default_factory=dict)
    locked: List[str] = Field(default_factory=list)
    review: Dict[str, Dict[str, str]] = Field(default_factory=dict)
    revision: int = 0


class GlossaryLockRequest(BaseModel):
    source: str = Field(min_length=1)
    locked: bool
    revision: int = Field(ge=0)


class GlossaryRejectedAllowRequest(BaseModel):
    term: str = Field(min_length=1)
    revision: int = Field(ge=0)


class GlossaryMergeRequest(BaseModel):
    source: str = Field(min_length=1, description="The term to drop")
    target: str = Field(min_length=1, description="The surviving term")
    revision: int = Field(ge=0)


class GlossaryReviewRequest(BaseModel):
    """Review calls and reasons to save, keyed by source term.

    A blank call clears the record for that term.
    """

    review: Dict[str, Dict[str, str]] = Field(default_factory=dict)
    revision: int = Field(ge=0)


GlossaryEntries = Dict[str, GlossaryEntry]


class GlossaryMergeResult(GlossaryEntry):
    """The entry after a merge, plus how many chapter translations moved."""

    usage_moved: int = 0


class GlossaryImportResult(BaseModel):
    """Counts from one CSV import, the new revision, and its warnings."""

    added: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped_locked: int = 0
    rejected: int = 0
    review_updated: int = 0
    revision: int = 0
    warnings: List[str] = Field(default_factory=list)


class GlossaryImpactTerm(BaseModel):
    """One term a chapter used at an older version."""

    source: str
    used: int
    current: Optional[int] = None


class GlossaryImpactChapter(BaseModel):
    """A translated chapter with at least one stale term."""

    id: str
    serial: int
    title: str
    terms: List[GlossaryImpactTerm] = Field(default_factory=list)


class GlossaryImpact(BaseModel):
    """The stale chapters for one target language."""

    language: str
    total: int
    terms: List[str] = Field(default_factory=list)
    chapters: List[GlossaryImpactChapter] = Field(default_factory=list)


class GlossaryPreviewTerm(BaseModel):
    """One locally mined candidate, with no model fields."""

    zh: str
    freq: int
    first_serial: int
    last_serial: int
    contexts: List[str] = Field(default_factory=list)


class GlossaryPreview(BaseModel):
    """Free candidate preview for the glossary page.

    `terms` is capped to the first 20 selected candidates. Counts describe the
    whole run, so the page can show the real cost before a paid build.
    """

    extractor: str
    chapter_count: int
    mined: int
    selected: int
    rejected: int
    max_candidates: int
    batches: int
    gates: Dict[str, int] = Field(default_factory=dict)
    terms: List[GlossaryPreviewTerm] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)
