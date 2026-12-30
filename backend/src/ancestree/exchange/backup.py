"""Full backup archive: every person, link and file."""

import asyncio
import contextlib
import hashlib
import json
import os
import re
import time
from collections.abc import Container
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePath
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from neo4j import AsyncDriver

from ancestree import __version__
from ancestree.config import WhichFamily
from ancestree.repo.export import export_graph
from ancestree.repo.mapping import place_props
from ancestree.storage.files import files_under, moved, not_the_familys, unused_path

ARCHIVE_FORMAT = 1

# DATA_DIR folders worth keeping. `exports/` is left out: it holds the archives themselves.
DATA_FOLDERS = ("people", "settings", "trash")

_README = """\
AncesTree backup archive
========================

graph.json     every person, relationship and relationship kind
people/        one folder per person, named by ID (below)
settings/      app settings
trash/         deleted people that can still be restored
manifest.json  when and by which version this was made, counts, and a SHA-256 per file

Everything inside is plain JSON, Markdown and images: readable without AncesTree, with any
text editor, web browser or picture viewer. In graph.json, a PARENT_OF link goes from the
parent (source) to the child (target), and a SPOUSE_OF link joins a couple.

In a person's folder:

person.json    who they are, in words too: their names, dates, places, parents, spouses and
               children. To find someone's folder, search these files for their name
biography.md   their life story, their sources, and what relatives have said about them
profile/       their photo: "original" is the one given, at its full size, and the others are
               smaller copies of it. Photos they had before are in previous/
media/         the pictures in their life story

To restore it: in AncesTree, Settings > Backups; or `uv run ancestree restore <this file>`.
"""


# In an automatic backup's name. Every backup is kept for 3 months, by keeping.py.
AUTOMATIC = "-automatic"
# Two made in one second are "...-automatic.zip", then "...-automatic-2.zip".
AUTOMATIC_NAME = re.compile(
    r"ancestree-backup-(\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d)-automatic(?:-(\d+))?\.zip"
)


@dataclass(frozen=True)
class BackupResult:
    path: Path
    people: int
    links: int
    files: int
    unknown_parents: int = 0


async def create_backup(
    driver: AsyncDriver,
    database: str,
    data_dir: Path,
    dest_dir: Path,
    family: WhichFamily | None = None,
    *,
    unplaced: bool = False,
) -> BackupResult:
    """`unplaced`: with no place of death, for a view-only copy."""
    graph = await export_graph(driver, database)
    # Zipping and hashing files is blocking work: keep it off the event loop.
    return await asyncio.to_thread(
        write_archive, graph, data_dir, dest_dir, family=family, unplaced=unplaced
    )


def is_automatic(name: str) -> bool:
    """An archive made by the daily automatic backup, by its name."""
    return AUTOMATIC_NAME.fullmatch(name) is not None


def write_archive(
    graph: dict[str, Any],
    data_dir: Path,
    dest_dir: Path,
    *,
    automatic: bool = False,
    family: WhichFamily | None = None,
    unplaced: bool = False,
) -> BackupResult:
    """The archive, in `dest_dir`. `family`: which family it is, of several on the computer
    (0.4.0), so it can't be restored into another. `unplaced`: the place of death left out
    of everything in it, for a view-only copy's; your own backups keep it."""
    if unplaced:
        graph = _unplaced(graph)
    graph_json = json.dumps(graph, ensure_ascii=False, indent=2, default=_json_value).encode()
    created = datetime.now().astimezone()
    dest_dir.mkdir(parents=True, exist_ok=True)
    _clear_partials(dest_dir)
    kind = AUTOMATIC if automatic else ""
    final = unused_path(dest_dir / f"ancestree-backup-{created:%Y-%m-%dT%H-%M-%S}{kind}.zip")
    partial = final.with_name(final.name + ".partial")
    try:
        for more in range(_TRIES - 1, -1, -1):
            try:
                counts = _write(partial, graph, graph_json, created, data_dir, family, unplaced)
                break
            except _GoneError:
                # Someone moved to the Trash meanwhile, say: from the start again, with their
                # files where they are now.
                if not more:
                    raise
        moved(partial, final)  # only a complete archive ever gets the .zip name
    finally:
        partial.unlink(missing_ok=True)
    return BackupResult(final, **counts)


_TRIES = 5


class _GoneError(OSError):
    """A file moved or went between being listed and being read."""


def _clear_partials(folder: Path) -> None:
    """Backups cut short by a crash or a power cut: never whole, and as big as one."""
    old = time.time() - 24 * 60 * 60
    for path in folder.glob("ancestree-backup-*.zip.partial"):
        with contextlib.suppress(OSError):
            if path.stat().st_mtime < old:
                path.unlink()


def _write(
    partial: Path,
    graph: dict[str, Any],
    graph_json: bytes,
    created: datetime,
    data_dir: Path,
    family: WhichFamily | None,
    unplaced: bool,
) -> dict[str, int]:
    """The archive, whole, at `partial`, and safely on the disk; what it holds, counted."""
    checksums = {"graph.json": hashlib.sha256(graph_json).hexdigest()}
    # Not strict: a file of the family's own dated before 1980 is dated 1980, not refused.
    with ZipFile(partial, "w", compression=ZIP_DEFLATED, strict_timestamps=False) as archive:
        archive.writestr("graph.json", graph_json)
        for path in _data_files(data_dir):
            name = kept_as(path.relative_to(data_dir), checksums)
            if unplaced and path.suffix == ".json":
                # A person.json or a Trash tombstone holds it too. One that can't be read
                # is left out, rather than sent as it is.
                try:
                    held = json.loads(path.read_bytes())
                except OSError, ValueError:
                    continue
                data = (json.dumps(_unplaced(held), ensure_ascii=False, indent=2) + "\n").encode()
                archive.writestr(name, data)
                checksums[name] = hashlib.sha256(data).hexdigest()
                continue
            checksums[name] = _add(archive, path, name)
        unknown = sum(1 for person in graph["people"] if person.get("placeholder"))
        counts = {
            "people": len(graph["people"]) - unknown,  # as the app counts them
            "unknown_parents": unknown,
            "links": len(graph["links"]),
            "files": len(checksums) - 1,
        }
        manifest = {
            "format": ARCHIVE_FORMAT,
            "app_version": __version__,
            "schema_version": graph["schema_version"],
            "created_at": created.isoformat(timespec="seconds"),
            "counts": counts,
            "sha256": checksums,
        }
        if family is not None:
            manifest["family"] = {"id": family.id, "name": family.name}
        archive.writestr("manifest.json", json.dumps(manifest, indent=2))
        archive.writestr("README.txt", _README)
    with partial.open("rb+") as whole:
        os.fsync(whole.fileno())
    return counts


# What a name can't hold, or be, on every system: as a restore checks (restore.py).
_NOT_IN_NAMES = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_DEVICES = re.compile(r"(?:CON|PRN|AUX|NUL|COM\d|LPT\d)(?:\..*)?", re.IGNORECASE)


def plain_name(name: str) -> str:
    """A file's or folder's name as every system can keep it: a document of the family's own on a
    Mac, "Birth: Siti.pdf", would otherwise make a backup no computer can restore."""
    name = _NOT_IN_NAMES.sub("_", name).rstrip(". ") or "_"
    return f"_{name}" if _DEVICES.fullmatch(name) else name


def kept_as(path: PurePath, taken: Container[str]) -> str:
    """Where a file goes in an archive, or in the family folder: where it is in the data folder,
    plainly named, and never as one that's `taken`."""
    name = "/".join(plain_name(part) for part in path.parts)
    if name not in taken:
        return name
    where, dot, kind = name.rpartition(".")
    stem, suffix = (where, f".{kind}") if dot and "/" not in kind else (name, "")
    number = 2
    while f"{stem}-{number}{suffix}" in taken:
        number += 1
    return f"{stem}-{number}{suffix}"


# Photos, packed already: packing them again takes most of the time a backup does, for nothing.
_PACKED = frozenset({".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"})


def _add(archive: ZipFile, path: Path, name: str) -> str:
    """Put a file in the archive; the SHA-256 of just what went in, as it's read once: read
    again for it, a file saved in between would never match, and the backup be refused."""
    digest = hashlib.sha256()
    try:
        info = ZipInfo.from_file(path, name, strict_timestamps=False)
        source = path.open("rb")
    except FileNotFoundError as error:
        raise _GoneError(error.errno, error.strerror, str(path)) from error
    with source:
        info.compress_type = ZIP_STORED if path.suffix.lower() in _PACKED else ZIP_DEFLATED
        with archive.open(info, "w") as out:
            while chunk := source.read(1 << 20):
                digest.update(chunk)
                out.write(chunk)
    return digest.hexdigest()


# What holds a place of death: a person.json's, or the database's properties.
_DEATH_PLACE = {"death_place", *place_props("death", None)}


def _unplaced(value: Any) -> Any:
    """JSON with every place of death in it emptied, however deep."""
    if isinstance(value, dict):
        return {k: None if k in _DEATH_PLACE else _unplaced(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_unplaced(item) for item in value]
    return value


def _data_files(data_dir: Path) -> list[Path]:
    """Every file a backup holds. OSError for a folder that can't be read: the backup would be
    without what's in it, and be listed as good."""
    files = (Path(file.path) for name in DATA_FOLDERS for file in files_under(data_dir / name))
    return sorted(path for path in files if not not_the_familys(path))


def _json_value(value: object) -> str:
    """Neo4j temporal values (such as created_at) are written as ISO 8601 text."""
    iso_format = getattr(value, "iso_format", None)
    if callable(iso_format):
        return str(iso_format())
    raise TypeError(f"cannot write {type(value).__name__} to JSON")
