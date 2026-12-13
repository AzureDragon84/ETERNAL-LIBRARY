"""Delete artifacts in output formats the binder can no longer build

The fifteen Calibre-only formats (pdf, mobi, docx, rtf, fb2, azw3, lit, lrf,
pdb, rb, tcr, htmlz, kepub, pmlz, snb) are no longer members of OutputFormat,
so a stored row holding one can no longer be read: the artifact model coerces
the format name on load and raises. Remove those rows and the files they point
at, so no listing serves a row it cannot parse and nothing is left orphaned on
disk. Those files came from a conversion backend that is gone and cannot be
rebuilt, so nothing recoverable is lost.

Revision ID: f9a1c3e5b7d2
Revises: e8b2d4f6a1c3
Create Date: 2026-12-07 09:00:00.000000

"""

from pathlib import Path
from typing import Optional, Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "f9a1c3e5b7d2"
down_revision: Union[str, Sequence[str], None] = "e8b2d4f6a1c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The formats the binder and narration still write. Everything else is legacy.
KEPT_FORMATS = ("json", "epub", "text", "mp3", "srt", "zip")


def _artifact_file(root: Path, novel_id: str, file_name: str) -> Optional[Path]:
    """Path of one artifact file, or None if it would leave the data home."""
    if not novel_id or not file_name:
        return None
    # `output_file` is always novels/<id>/artifacts/<file_name>; a stored name
    # with a directory part is ignored rather than followed.
    path = (root / "novels" / str(novel_id) / "artifacts" / Path(str(file_name)).name).resolve()
    if path != root and root not in path.parents:
        return None
    return path


def _data_root() -> Optional[Path]:
    """The data home, when this migration runs inside a configured context."""
    try:
        from lncrawl.context import ctx

        return Path(ctx.files.root).resolve()
    except Exception:
        # A bare alembic run has no config; the rows still go.
        return None


def upgrade() -> None:
    """Remove legacy artifact rows and the files they own."""
    bind = op.get_bind()
    if "artifacts" not in set(sa.inspect(bind).get_table_names()):
        return

    kept = ", ".join(f"'{name}'" for name in KEPT_FORMATS)
    rows = (
        bind.execute(
            sa.text(f"SELECT novel_id, file_name FROM artifacts WHERE format NOT IN ({kept})")
        )
        .mappings()
        .all()
    )

    # Files first: after the delete their paths are unrecoverable.
    root = _data_root()
    if root is not None:
        for row in rows:
            file = _artifact_file(root, row["novel_id"], row["file_name"])
            if file is None:
                continue
            try:
                file.unlink(missing_ok=True)
            except OSError:
                continue
            try:
                # Drop the artifact folder once its last file is gone; the
                # novel's own chapters and files stay.
                file.parent.rmdir()
            except OSError:
                pass

    op.execute(f"DELETE FROM artifacts WHERE format NOT IN ({kept})")


def downgrade() -> None:
    """Deleted rows and files cannot be restored; only the enum can regain members."""
    pass
