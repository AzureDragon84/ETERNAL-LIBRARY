"""Remove all image storage

Chapter images, covers, favicons and image jobs are no longer part of the app.
This removes the chapter-images table, the novel cover URL column, cached
library cover paths and the image files they point at. It also removes legacy
image job rows and clears any job that depends on them.

Revision ID: a7c9e1b3d5f8
Revises: f9a1c3e5b7d2
Create Date: 2026-12-09 12:00:00.000000

"""

import json
from pathlib import Path
import shutil
from typing import Optional, Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "a7c9e1b3d5f8"
down_revision: Union[str, Sequence[str], None] = "f9a1c3e5b7d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _data_root() -> Optional[Path]:
    """The data home, when this migration runs inside a configured context."""
    try:
        from lncrawl.context import ctx

        return Path(ctx.files.root).resolve()
    except Exception:
        return None


def _delete_image_files() -> None:
    root = _data_root()
    if root is None:
        return

    novels = root / "novels"
    if novels.is_dir():
        for folder in novels.iterdir():
            if not folder.is_dir():
                continue
            try:
                (folder / "cover.jpg").unlink(missing_ok=True)
            except OSError:
                pass
            try:
                shutil.rmtree(folder / "images", ignore_errors=True)
            except OSError:
                pass

    try:
        shutil.rmtree(root / "images", ignore_errors=True)
    except OSError:
        pass


def _clear_library_covers(bind) -> None:
    tables = set(sa.inspect(bind).get_table_names())
    if "libraries" not in tables:
        return

    rows = bind.execute(sa.text("SELECT id, extra FROM libraries")).mappings().all()
    for row in rows:
        extra = row["extra"]
        if isinstance(extra, str):
            try:
                extra = json.loads(extra)
            except ValueError:
                continue
        if not isinstance(extra, dict) or "novel_cover" not in extra:
            continue
        extra = dict(extra)
        extra.pop("novel_cover", None)
        bind.execute(
            sa.text("UPDATE libraries SET extra = :extra WHERE id = :id"),
            {"extra": extra, "id": row["id"]},
        )


def _delete_image_jobs(bind) -> None:
    """Delete legacy image jobs after clearing references to them.

    ``depends_on`` is a foreign key with ON DELETE CASCADE. Clearing it first
    keeps a non-image job alive when its image dependency is removed. The
    numeric types are used because the old JobType enum no longer defines them.
    """
    tables = set(sa.inspect(bind).get_table_names())
    if "jobs" not in tables:
        return

    columns = {column["name"] for column in sa.inspect(bind).get_columns("jobs")}
    if "type" not in columns:
        return

    if "depends_on" in columns:
        bind.execute(
            sa.text(
                "UPDATE jobs SET depends_on = NULL "
                "WHERE depends_on IN (SELECT id FROM jobs WHERE type IN (30, 31))"
            )
        )
    bind.execute(sa.text("DELETE FROM jobs WHERE type IN (30, 31)"))


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())

    _delete_image_files()
    _clear_library_covers(bind)
    _delete_image_jobs(bind)

    if "novels" in tables:
        columns = {column["name"] for column in sa.inspect(bind).get_columns("novels")}
        if "cover_url" in columns:
            op.drop_column("novels", "cover_url")

    if "chapter_images" in tables:
        op.drop_table("chapter_images")


def downgrade() -> None:
    """Image storage is intentionally unrecoverable."""
    pass
