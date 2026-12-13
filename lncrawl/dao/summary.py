from typing import Optional

from pydantic import computed_field
import sqlmodel as sa

from ..context import ctx
from ._base import BaseTable


class ChapterSummary(BaseTable, table=True):
    __tablename__ = "chapter_summaries"  # type: ignore
    __table_args__ = (
        sa.UniqueConstraint("novel_id", "chapter_serial", "language", "profile"),
        sa.Index("ix_chapter_summary_lookup", "novel_id", "chapter_serial", "language"),
    )

    novel_id: str = sa.Field(index=True, foreign_key="novels.id", ondelete="CASCADE")
    chapter_serial: int = sa.Field(description="Chapter serial number within the novel")
    language: str = sa.Field(description="Language of the summarized text, e.g. 'en'")
    profile: str = sa.Field(index=True, description="Named length band, e.g. 'detailed'")
    chapter_title: str = sa.Field(default="", description="Title line used in the summary")
    word_count: int = sa.Field(default=0, description="Words in the source chapter")
    summary_words: int = sa.Field(default=0, description="Words in the summary")
    min_pct: int = sa.Field(default=0, description="Lower percent band used")
    max_pct: int = sa.Field(default=0, description="Upper percent band used")
    content_hash: str = sa.Field(default="", description="SHA256 of the source text")
    model: str = sa.Field(default="", description="Model that produced the summary")
    job_id: Optional[str] = sa.Field(
        default=None, foreign_key="jobs.id", ondelete="SET NULL", nullable=True
    )

    @computed_field  # type: ignore[misc]
    @property
    def content_file(self) -> str:
        return (
            f"novels/{self.novel_id}/summaries/"
            f"{self.chapter_serial:06}.{self.language}.{self.profile}.zst"
        )

    @computed_field  # type: ignore[misc]
    @property
    def is_available(self) -> bool:
        return ctx.files.exists(self.content_file)
