from typing import List, Literal, Optional

from pydantic import BaseModel, Field, HttpUrl

from ...dao import LanguageCode, OutputFormat

ExportContent = Literal[
    "original",
    "translation",
    "summaries",
    "audio",
    "captions",
    "artifacts",
]


class FetchNovelsRequest(BaseModel):
    urls: List[HttpUrl] = Field(description="List of urls to fetch")
    full: bool = Field(default=False, description="To fetch all contents")


class FetchVolumesRequest(BaseModel):
    volumes: List[str] = Field(description="List of volume ids to fetch")


class FetchChaptersRequest(BaseModel):
    chapters: List[str] = Field(description="List of chapter ids to fetch")


class MakeArtifactsRequest(BaseModel):
    novel_id: str = Field(description="The novel id")
    formats: List[OutputFormat] = Field(description="List of formats")
    language: Optional[LanguageCode] = Field(default=None, description="Target language code")
    volume: Optional[int] = Field(
        default=None,
        description="Volume serial number to build a single-volume artifact; "
        "omit to build the whole novel",
    )


class TranslateNovelsRequest(BaseModel):
    novel_ids: List[str] = Field(description="List of novel ids to translate")
    language: LanguageCode = Field(description="Target language code")
    full: bool = Field(default=False, description="Also translate all volumes and chapters")


class TranslateVolumesRequest(BaseModel):
    volumes: List[str] = Field(description="List of volume ids to translate")
    language: LanguageCode = Field(description="Target language code")


class TranslateChaptersRequest(BaseModel):
    chapters: List[str] = Field(description="List of chapter ids to translate")
    language: LanguageCode = Field(description="Target language code")
    model: Optional[str] = Field(
        default=None, description="Catalog model id; omit to use the configured model"
    )
    allow_oversize_split: bool = Field(
        default=False,
        description="Split a chapter that alone exceeds the request token budget on "
        "paragraph boundaries; off by default, so it fails as chapter_too_large",
    )


class ExportRequest(BaseModel):
    novel_id: str = Field(description="The novel id")
    ranges: str = Field(
        min_length=1,
        max_length=500,
        description="Comma-separated chapter ranges, e.g. '1-50, 75, 80-90'",
    )
    contents: List[ExportContent] = Field(
        min_length=1,
        description="File types to include in the zip",
    )
    summary_profiles: List[str] = Field(
        default_factory=list,
        description="Summary profiles to include; empty means every configured profile",
    )
    language: Optional[LanguageCode] = Field(
        default=None,
        description="Target language for translations, summaries, audio and captions",
    )


class FetchMissingChaptersRequest(BaseModel):
    novel_id: str = Field(description="The novel id")


class BuildGlossaryRequest(BaseModel):
    novel_id: str = Field(description="The novel id")
    language: Optional[LanguageCode] = Field(
        default=None, description="Target language code; defaults to the configured target"
    )
    chapter_limit: int = Field(
        default=0,
        ge=0,
        le=20000,
        description="Only mine the first N available chapters; 0 mines every chapter",
    )
    model: Optional[str] = Field(
        default=None, description="Catalog model id; omit to use the configured model"
    )
    extractor: Literal["jieba", "ngram", "hybrid"] = Field(
        default="jieba",
        description="Candidate generator: jieba gates (default), token n-grams, or both",
    )
    ngram_min_freq: int = Field(
        default=2,
        ge=1,
        le=20,
        description="Minimum corpus occurrences for n-gram-only candidates; ignored by jieba",
    )
    max_candidates: Optional[int] = Field(
        default=None,
        ge=1,
        le=5000,
        description="Candidates sent to the model; defaults to 300 for jieba and 1000 for ngram/hybrid",
    )
    min_frequency: int = Field(
        default=1,
        ge=1,
        le=100,
        description="Minimum corpus occurrences for any mined candidate",
    )
    details_only: bool = Field(
        default=False,
        description="Only fill validator details for existing terms; the flat map is unchanged",
    )


class GlossaryPreviewRequest(BaseModel):
    """Local-only glossary mining options.

    The preview never calls the model and never writes a job or glossary row, so
    it has no `model` or `details_only` field.
    """

    chapter_limit: int = Field(
        default=0,
        ge=0,
        le=20000,
        description="Only mine the first N available chapters; 0 mines every chapter",
    )
    extractor: Literal["jieba", "ngram", "hybrid"] = Field(default="jieba")
    ngram_min_freq: int = Field(default=2, ge=1, le=20)
    max_candidates: Optional[int] = Field(default=None, ge=1, le=5000)
    min_frequency: int = Field(default=1, ge=1, le=100)


class FetchLatestRequest(BaseModel):
    novel_id: str = Field(description="The novel id")


class SearchSourceRequest(BaseModel):
    query: str = Field(description="Search query", min_length=2, max_length=50)
    domain: Optional[str] = Field(default=None, description="Search in a specific source only")
