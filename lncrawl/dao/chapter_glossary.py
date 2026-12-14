from typing import Any, Dict, List

import sqlmodel as sa

from ..utils.time_utils import current_timestamp


class ChapterGlossaryStale(sa.SQLModel, table=True):
    """The stale terms of one translated chapter, for one glossary language.

    The scan reads chapter files, so it runs once when a translation job or a
    glossary save ends. The glossary page reads these rows only, and never
    opens a chapter file.
    """

    __tablename__ = "chapter_glossary_stale"  # type: ignore
    __table_args__ = (sa.Index("ix_chapter_glossary_stale_lookup", "novel_id", "language"),)

    novel_id: str = sa.Field(foreign_key="novels.id", ondelete="CASCADE", primary_key=True)
    chapter_serial: int = sa.Field(primary_key=True)
    language: str = sa.Field(
        primary_key=True,
        description="The glossary language this scan belongs to",
    )
    chapter_id: str = sa.Field(description="The chapter row a retranslate queues")
    title: str = sa.Field(default="", description="The title the page shows")
    terms: List[Dict[str, Any]] = sa.Field(
        default_factory=list,
        sa_type=sa.JSON,
        description='[{"source", "used", "current"}], the terms this chapter is stale for',
    )
    source_terms: List[str] = sa.Field(
        default_factory=list,
        sa_type=sa.JSON,
        description="Glossary terms this chapter's source text holds, so a save reads no file",
    )
    covered: Dict[str, int] = sa.Field(
        default_factory=dict,
        sa_type=sa.JSON,
        description="Term -> rendering version the translation already uses",
    )
    content_hash: str = sa.Field(
        default="",
        description="The translation this scan was made from; a new one is rescanned",
    )
    updated_at: int = sa.Field(default_factory=current_timestamp, sa_type=sa.BigInteger)
