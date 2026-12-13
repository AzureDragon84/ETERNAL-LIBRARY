from typing import List, Optional

from pydantic import BaseModel, Field

from ...dao import Volume


class TocChapter(BaseModel):
    id: str = Field(description="Chapter id")
    serial: int = Field(description="Chapter number within the novel")
    title: str = Field(description="Chapter title")
    url: str = Field(
        default="",
        description="Source page of the chapter, empty when the source has none",
    )
    volume_id: Optional[str] = Field(
        default=None,
        description="Volume id when the source groups chapters; null for ungrouped chapters",
    )
    updated_at: int = Field(description="Last modification timestamp")
    is_available: bool = Field(description="Whether the chapter content is stored locally")
    is_done: bool = Field(
        default=False,
        description="Crawler marked the chapter finished; done without content means it failed",
    )


class NovelToc(BaseModel):
    novel_id: str = Field(description="Novel id")
    volumes: List[Volume] = Field(
        description="Real volumes exposed by the source, in reading order"
    )
    chapters: List[TocChapter] = Field(description="Every chapter, in reading order")
