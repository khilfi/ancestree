"""Life stories on disk: `biography.md` in the person's folder,
and the pictures used in it under `media/`.

The story is plain Markdown, readable in Notepad or Obsidian. Picture names are generated
here, never taken from uploads, and every write is atomic.
"""

import re
import secrets
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from uuid import UUID

from ancestree.domain.biography import lines_ended
from ancestree.storage.files import (
    atomic_write,
    bytes_when_free,
    person_dir,
    taken_away,
)

BIOGRAPHY = "biography.md"
MEDIA = "media"
_PICTURE = re.compile(r"^[0-9a-z][0-9a-z-]{0,80}\.webp$")
# A picture as a story shows it: ![caption](media/2026-09-27-4f3a9c.webp)
_SHOWN = re.compile(r"(?<![^\s(\"'])media/([0-9a-z][0-9a-z-]{0,80}\.webp)")


def read_story(data_dir: Path, person_id: UUID | str) -> str | None:
    """The file as it is now, however it was last written; None if there's none."""
    path = person_dir(data_dir, person_id) / BIOGRAPHY
    if not path.is_file():
        return None
    return lines_ended(story_text(bytes_when_free(path)))


def story_text(data: bytes) -> str:
    """A story as the program that saved it wrote it: UTF-8, maybe with Notepad's byte-order
    mark; or UTF-16 or Windows' own encoding, as older ones write. Never refused: one that
    can't be read would stop the whole family's exports."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def in_utf8(data: bytes) -> bytes:
    """A story's file for the family's other computers: as it is, or as UTF-8 if it was saved as
    anything else. An earlier version reads no other, and one such story there stopped everything
    that computer had to send."""
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return story_text(data).encode("utf-8")
    return data


def with_stories(data_dir: Path, ids: Iterable[str]) -> set[str]:
    """Which of these people have a life story: a `biography.md` with something in it.
    Read from the folders each time, as Notepad or Obsidian may have written one since."""
    return {
        pid
        for pid in ids
        if (path := person_dir(data_dir, pid) / BIOGRAPHY).is_file() and path.stat().st_size > 0
    }


def write_story(data_dir: Path, person_id: UUID | str, text: str) -> None:
    """Replace the story; an empty one removes the file."""
    path = person_dir(data_dir, person_id) / BIOGRAPHY
    if text.strip():
        atomic_write(path, lines_ended(text).encode("utf-8"))
    else:
        taken_away(path)


def store_picture(data_dir: Path, person_id: UUID | str, webp: bytes) -> str:
    """Keep a picture for the story; return its file name, e.g. "2026-09-27-4f3a9c.webp"."""
    media = person_dir(data_dir, person_id) / MEDIA
    while True:
        name = f"{date.today():%Y-%m-%d}-{secrets.token_hex(3)}.webp"
        if not (media / name).exists():
            atomic_write(media / name, webp)
            return name


def picture_file(data_dir: Path, person_id: UUID | str, name: str) -> Path | None:
    """One of the story's pictures, by the name the story uses; None for anything else."""
    if not _PICTURE.match(name):
        return None
    path = person_dir(data_dir, person_id) / MEDIA / name
    return path if path.is_file() else None


def pictures_in(story: str) -> list[str]:
    """The names of the pictures a story shows, in order. Pictures taken out of the story stay
    in media/, but aren't among them."""
    return list(dict.fromkeys(_SHOWN.findall(story)))
