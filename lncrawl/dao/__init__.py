from typing import List, Type

from sqlalchemy import Table
from sqlmodel import SQLModel

from ..enums import *  # noqa: F401,F403
from ._base import assign_ids as assign_ids
from .activity import UserActivity
from .artifact import Artifact
from .chapter import Chapter, ChapterTranslation
from .chapter_glossary import ChapterGlossaryStale
from .glossary_batch import GlossaryBatchCache
from .job import Job
from .library import Library, LibraryFavorite, LibraryNovel
from .llm import LLMQuotaDaily, LLMRequest
from .narration import Narration
from .novel import Novel, NovelGlossary, NovelTranslation
from .read_history import ReadHistory
from .secrets import Secret
from .summary import ChapterSummary
from .tag import NovelTag, Tag
from .user import User, UserToken
from .volume import Volume, VolumeTranslation

models: List[Type[SQLModel]] = [
    UserActivity,
    User,
    UserToken,
    Tag,
    NovelTag,
    Library,
    LibraryNovel,
    LibraryFavorite,
    Novel,
    NovelTranslation,
    NovelGlossary,
    Volume,
    VolumeTranslation,
    Chapter,
    ChapterTranslation,
    ChapterGlossaryStale,
    ChapterSummary,
    Narration,
    LLMQuotaDaily,
    LLMRequest,
    ReadHistory,
    Artifact,
    Job,
    GlossaryBatchCache,
    Secret,
]

tables: List[Table] = [
    getattr(model, "__table__") for model in models if hasattr(model, "__table__")
]
