"""Novel URL slugs.

A slug is a readable URL handle, never an identity: the short id stays
authoritative, so nothing here touches foreign keys. Composition lives in this
one module so the rule can be changed (and the library re-backfilled) without
hunting through the crawler, the API or the UI.

Rules:

- the title comes first, then the first author (`Novel.authors` is a
  comma-separated free-text list, so the rest is dropped);
- authors that sources commonly leave blank ("Unknown", "Various", ...) are
  dropped instead of becoming part of every slug;
- `python-slugify` transliterates non-Latin scripts through text-unidecode, so
  a Chinese title becomes pinyin: 系统在搞事情 -> xi-tong-zai-gao-shi-qing;
- collisions are resolved with -2, -3, ... so a slug is always unique;
- a slug is assigned once and never regenerated when metadata is refreshed,
  because saved URLs must keep working.
"""

import re
from typing import List, Optional
import unicodedata

from slugify import slugify
from sqlalchemy.exc import IntegrityError
import sqlmodel as sq

from ..context import ctx
from ..dao import Novel

# Long enough to stay descriptive, short enough to paste into chat apps.
MAX_SLUG_LENGTH = 80
_TITLE_LIMIT = 60
_AUTHOR_LIMIT = 32

# Placeholders that would otherwise pollute every slug from sources that do not
# publish an author. Normalized with slugify's own rules before comparing.
_UNKNOWN_AUTHORS = {
    "unknown",
    "unknown-author",
    "various",
    "anonymous",
    "anon",
    "na",
    "n-a",
    "none",
    "null",
    "not-available",
}

_AUTHOR_SPLIT = re.compile(r",|;|&|\band\b|\+|\s/\s", re.IGNORECASE)


def _clean(text: str, limit: int) -> str:
    """Slug one component, transliterating any non-Latin script."""
    text = unicodedata.normalize("NFKC", text or "")
    return slugify(
        text,
        max_length=limit,
        separator="-",
        word_boundary=True,
    ).strip("-")


def _truncate(text: str, limit: int) -> str:
    """Cut to `limit`, preferring a word boundary over a half word."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit("-", 1)[0]
    return (cut or text[:limit]).strip("-")


def first_author(authors: Optional[str]) -> str:
    """The first meaningful name from a comma/ampersand separated list."""
    if not authors:
        return ""
    for part in _AUTHOR_SPLIT.split(authors):
        name = part.strip()
        if not name:
            continue
        if _clean(name, _AUTHOR_LIMIT) in _UNKNOWN_AUTHORS:
            continue
        return name
    return ""


def base_slug(title: str, authors: Optional[str] = None) -> str:
    """The preferred slug for a novel, before uniqueness is applied."""
    title_part = _clean(title, _TITLE_LIMIT)
    author_part = _clean(first_author(authors), _AUTHOR_LIMIT)
    if author_part and author_part != title_part:
        base = f"{title_part}-{author_part}" if title_part else author_part
    else:
        base = title_part
    return _truncate(base, MAX_SLUG_LENGTH) or "novel"


def _allocate(sess, base: str, exclude_id: Optional[str] = None) -> str:
    """Free slug derived from `base`, suffixing -2, -3, ... on collision."""
    base = _truncate(base, MAX_SLUG_LENGTH) or "novel"
    rows: List[tuple] = list(
        sess.exec(
            sq.select(Novel.id, Novel.slug).where(
                sq.or_(
                    sq.col(Novel.slug) == base,
                    sq.col(Novel.slug).like(f"{base}-%"),
                )
            )
        ).all()
    )
    taken = {slug for novel_id, slug in rows if slug and novel_id != exclude_id}
    if base not in taken:
        return base
    index = 2
    while f"{base}-{index}" in taken:
        index += 1
    return f"{base}-{index}"


def ensure(novel: Novel) -> str:
    """Assign a slug to `novel` if it has none. Existing slugs are kept."""
    if novel.slug:
        return novel.slug

    # Another writer may have won the race between our read and our write; the
    # unique index is the source of truth, not this loop.
    for _ in range(3):
        with ctx.db.session() as sess:
            stored = sess.get(Novel, novel.id)
            if stored and stored.slug:
                novel.slug = stored.slug
                return stored.slug
            novel.slug = _allocate(sess, base_slug(novel.title, novel.authors), novel.id)
            try:
                sess.merge(novel)
                sess.commit()
                return novel.slug
            except IntegrityError:
                sess.rollback()
                novel.slug = None
    raise RuntimeError(f"Could not assign a unique slug to novel {novel.id}")


def backfill(batch_size: int = 200) -> int:
    """Give every novel without a slug one. Safe to run repeatedly."""
    total = 0
    while True:
        with ctx.db.session() as sess:
            rows = list(
                sess.exec(
                    sq.select(Novel.id, Novel.title, Novel.authors)
                    .where(sq.col(Novel.slug).is_(None))
                    .limit(batch_size)
                ).all()
            )
        if not rows:
            break
        progress = 0
        for novel_id, title, authors in rows:
            with ctx.db.session() as sess:
                novel = sess.get(Novel, novel_id)
                if not novel:
                    progress += 1
                    continue
                if novel.slug:
                    # Another writer stored one first; this row is done.
                    progress += 1
                    continue
                novel.slug = _allocate(sess, base_slug(title, authors), novel_id)
                try:
                    sess.merge(novel)
                    sess.commit()
                    progress += 1
                    total += 1
                except IntegrityError:
                    sess.rollback()
        if not progress:
            # Every row in the batch lost the race for its slug; stop instead of
            # selecting the same rows forever.
            break
        if len(rows) < batch_size:
            break
    return total
