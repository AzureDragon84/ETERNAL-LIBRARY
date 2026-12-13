from typing import Optional

import sqlmodel as sa

from ._base import BaseTable


class Narration(BaseTable, table=True):
    __tablename__ = "narrations"  # type: ignore
    __table_args__ = (
        sa.UniqueConstraint("chapter_id", "source", "profile", "language", "voice"),
        sa.Index("ix_narration_lookup", "novel_id", "chapter_serial", "language"),
    )

    novel_id: str = sa.Field(index=True, foreign_key="novels.id", ondelete="CASCADE")
    chapter_id: str = sa.Field(index=True, foreign_key="chapters.id", ondelete="CASCADE")
    chapter_serial: int = sa.Field(description="Chapter serial number within the novel")
    language: str = sa.Field(default="", description="Language of the narrated text")
    source: str = sa.Field(default="full", description="'full' or 'summary'")
    profile: str = sa.Field(default="", description="Summary profile when source='summary'")
    summary_id: Optional[str] = sa.Field(
        default=None, foreign_key="chapter_summaries.id", ondelete="SET NULL", nullable=True
    )
    voice: str = sa.Field(description="Narrator voice")
    system_voice: str = sa.Field(default="", description="Voice for [system] messages")
    rate: str = sa.Field(default="+0%")
    pitch: str = sa.Field(default="+0Hz")
    duration: int = sa.Field(default=0, description="Duration in seconds")
    audio_artifact_id: Optional[str] = sa.Field(
        default=None, foreign_key="artifacts.id", ondelete="SET NULL", nullable=True
    )
    srt_artifact_id: Optional[str] = sa.Field(
        default=None, foreign_key="artifacts.id", ondelete="SET NULL", nullable=True
    )
