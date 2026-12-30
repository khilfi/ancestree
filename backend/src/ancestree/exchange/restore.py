"""Restoring a backup archive: everything in AncesTree becomes
what the archive holds.

Nothing changes until the whole archive has been read and checked: every file against its
checksum, every path, every link; and everything a save would check: every date and place
read as the app reads them, no loop of parents, no one with three birth parents. A family
that fails is refused with a sentence, and nothing is replaced. Then everything as it is now
is backed up, the folders are swapped, and the database is replaced in one transaction. If
that fails, the folders are swapped back: a restore happens completely or not at all. One that
a crash or a power cut stops is finished, or put back, as the app next starts (`settle_restore`).
"""

import asyncio
import contextlib
import errno
import hashlib
import json
import logging
import re
import shutil
import tempfile
import zlib
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite
from pathlib import Path
from typing import IO, Any, LiteralString
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo

from neo4j import AsyncManagedTransaction as Tx
from neo4j.exceptions import ClientError
from pydantic import BaseModel, ValidationError, field_validator

from ancestree.domain.exports import BackupRestored
from ancestree.domain.links import Link, family_refusal
from ancestree.domain.plain import plainly
from ancestree.domain.relationship import BIOLOGICAL, SpouseStatus
from ancestree.exchange.backup import ARCHIVE_FORMAT, DATA_FOLDERS, create_backup
from ancestree.migrations.runner import load_migrations
from ancestree.repo.kinds import kind_from_props
from ancestree.repo.mapping import person_from_props, unreadable
from ancestree.services.context import Context, folders_still, read, write
from ancestree.storage.files import (
    bytes_when_free,
    clean_photos,
    files_under,
    moved,
    not_the_familys,
    shared_from,
    taken_away,
    write_json,
)

log = logging.getLogger("uvicorn.error")

_TIMES = ("created_at", "updated_at")  # stored as date-times, written as ISO 8601 text
_LINK_TYPES = ("PARENT_OF", "SPOUSE_OF")
# Backups made while there were copies to edit also hold copies/, what each started from
# (M21). Nothing reads them now: they're left out.
_RETIRED = ("copies",)
_SAFE_PART = re.compile(r'^[^\\/:*?"<>|\x00-\x1f]+$')  # a file or folder name, on Windows too
# Names Windows keeps for its devices, with any extension: "NUL.txt" is the device too.
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM\d|LPT\d)(?:\..*)?", re.IGNORECASE)


def safe_parts(parts: list[str]) -> bool:
    """Whether each part of a path is a plain file or folder name, on Windows too: not "." or
    "..", no separators or drive letters, no name Windows keeps for a device, and no ending
    in a dot or space, which Windows drops."""
    return all(
        part not in (".", "..")
        and _SAFE_PART.match(part)
        and not part.endswith((".", " "))
        and not _DEVICE.fullmatch(part)
        for part in parts
    )


class ArchiveError(Exception):
    """This archive can't be restored. Nothing was changed."""


class ChangedMeanwhileError(ArchiveError):
    """What's here changed while the archive was being made ready. Nothing was replaced."""


class _Manifest(BaseModel):
    format: int
    app_version: str
    schema_version: int
    created_at: datetime
    counts: dict[str, int]
    sha256: dict[str, str]
    family: dict[str, str] | None = None  # which family, of several on a computer (0.4.0)

    @field_validator("created_at")
    @classmethod
    def _in_a_zone(cls, made: datetime) -> datetime:
        """AncesTree always writes the zone. One without is taken as UTC: backups are listed
        by when they were made, and a time with no zone can't be put in order with the rest."""
        return made if made.tzinfo else made.replace(tzinfo=UTC)


@dataclass(frozen=True)
class ArchiveInfo:
    made_at: datetime
    app_version: str
    schema_version: int
    people: int
    links: int
    files: int
    family_id: str | None = None
    family_name: str = ""


# What an AncesTree archive can hold, at most: far beyond any family's, so that an archive made
# to fill the disk or the memory as it's read (a "zip bomb") is refused before it can.
MOST_MANIFEST = 16 * 1024 * 1024  # bytes: a checksum for each of the files below
MOST_GRAPH = 512 * 1024 * 1024  # bytes: graph.json, read into memory
MOST_FILES = 200_000
# Bytes, unpacked: all of them, or one alone, as a family's film may be long. They go straight
# to the disk, a little at a time.
MOST_TOTAL = 64 * 1024 * 1024 * 1024


# What reading a file inside a damaged archive raises.
_DAMAGED = (BadZipFile, EOFError, zlib.error)


def _as_made(info: ZipInfo) -> bool:
    """Whether a file is packed as AncesTree packs them: not locked with a zip's own password,
    nor packed in another way."""
    return info.compress_type in (ZIP_STORED, ZIP_DEFLATED) and not info.flag_bits & 0x1


def _manifest(archive: ZipFile, name: str) -> _Manifest:
    try:
        info = archive.getinfo("manifest.json")
        if info.file_size > MOST_MANIFEST or not _as_made(info):
            raise ArchiveError(f"{name} isn't an AncesTree backup archive.")
        with archive.open(info) as source:
            text = source.read(MOST_MANIFEST + 1)
        if len(text) > MOST_MANIFEST:
            raise ArchiveError(f"{name} isn't an AncesTree backup archive.")
        manifest = _Manifest.model_validate_json(text)
    except (KeyError, ValidationError, ValueError, *_DAMAGED) as error:
        raise ArchiveError(f"{name} isn't an AncesTree backup archive.") from error
    if len(manifest.sha256) > MOST_FILES:
        raise ArchiveError(f"{name} holds more files than any AncesTree backup.")
    if manifest.format != ARCHIVE_FORMAT:
        raise ArchiveError(f"{name} was made by a newer AncesTree. Update AncesTree first.")
    return manifest


def _family_id(found: object) -> str | None:
    """A manifest's family id, if it's one AncesTree makes (16 hex digits). One that isn't
    names no family: it's never used as a folder's name."""
    return found if isinstance(found, str) and re.fullmatch(r"[0-9a-f]{16}", found) else None


def read_info(path: Path, name: str | None = None) -> ArchiveInfo:
    """What an archive holds, from its manifest. Quick: the files aren't checked here. `name`:
    what a refusal calls it, when its file's own name is one only the app knows."""
    name = name or path.name
    try:
        with ZipFile(path) as archive:
            manifest = _manifest(archive, name)
    except (BadZipFile, OSError) as error:
        raise ArchiveError(f"{name} isn't an AncesTree backup archive.") from error
    family = manifest.family or {}
    return ArchiveInfo(
        made_at=manifest.created_at,
        app_version=manifest.app_version,
        schema_version=manifest.schema_version,
        people=manifest.counts.get("people", 0),
        links=manifest.counts.get("links", 0),
        files=manifest.counts.get("files", 0),
        family_id=_family_id(family.get("id")),
        family_name=family.get("name", ""),
    )


def _target(staging: Path, name: str) -> Path:
    """Where an archived file goes: only inside people/, settings/ or trash/."""
    parts = name.split("/")
    if len(parts) < 2 or parts[0] not in DATA_FOLDERS or not safe_parts(parts):
        raise ArchiveError(f"The archive has a file in an unexpected place: {name}")
    return staging.joinpath(*parts)


def _copy_checked(archive: ZipFile, name: str, expected: str, target: Path | None) -> bytes:
    """Read one file, checking it against the manifest. Written to `target` if given;
    otherwise returned."""
    try:
        info = archive.getinfo(name)
    except KeyError as error:
        raise ArchiveError(f"The archive is missing {name}.") from error
    most = MOST_TOTAL if target else MOST_GRAPH
    if info.file_size > most:
        raise ArchiveError(f"The archive's {name} is larger than any AncesTree backup holds.")
    if not _as_made(info):
        raise ArchiveError(f"The archive is damaged: {name} can't be read.")
    digest = hashlib.sha256()
    kept = bytearray()
    read = 0
    try:
        with archive.open(info) as source, target.open("wb") if target else nullcontext() as out:
            while chunk := source.read(1 << 20):
                read += len(chunk)
                if read > most:  # a size the archive misstates
                    raise ArchiveError(
                        f"The archive's {name} is larger than any AncesTree backup holds."
                    )
                digest.update(chunk)
                if out:
                    out.write(chunk)
                else:
                    kept += chunk
    except _DAMAGED as error:
        raise ArchiveError(f"The archive is damaged: {name} can't be read.") from error
    if digest.hexdigest() != expected:
        raise ArchiveError(f"The archive is damaged: {name} doesn't match its checksum.")
    return bytes(kept)


def _rows_of(graph: dict[str, Any], key: str) -> list[Any]:
    rows = graph.get(key)
    if not isinstance(rows, list):
        raise ArchiveError(f"The archive's graph.json has no {key.replace('_', ' ')}.")
    return rows


def _unshowable(person: dict[str, Any]) -> str | None:
    """Why someone can't be read as the app reads them, or None: one such person would stop
    the whole tree from being shown."""
    name = person["full_name"][:200] or "Someone"
    try:
        person_from_props(person)
    except ValidationError as error:
        part = ".".join(str(step) for step in error.errors()[0]["loc"])
        return f"{name}'s record can't be read ({part})"
    except (ValueError, TypeError, AttributeError) as error:
        return f"{name}'s record can't be read ({error})"
    if not all(_a_place(person.get(key)) for key in ("layout_x", "layout_y")):
        return f"where {name} was put on the tree can't be read"
    return None


def _a_place(value: object) -> bool:
    """Where someone was dragged to on the tree: a number, or none."""
    return value is None or (
        isinstance(value, int | float) and not isinstance(value, bool) and isfinite(value)
    )


def _link_reads(props: dict[str, Any]) -> bool:
    """Whether a link's own id, status and order are as the app reads them."""
    order = props.get("order")
    try:
        UUID(props["id"])
        SpouseStatus(props.get("status") or SpouseStatus.MARRIED)
    except ValueError:
        return False
    return order is None or (type(order) is int and abs(order) < 2**31)


def _check_graph(graph: Any) -> None:
    """Everything the database will hold must hang together, or nothing is restored."""

    def fail(problem: str) -> ArchiveError:
        return ArchiveError(f"The archive's graph.json doesn't hang together: {problem}.")

    if not isinstance(graph, dict):
        raise fail("it isn't a JSON object")
    people, links, kinds = (_rows_of(graph, k) for k in ("people", "links", "relationship_kinds"))
    ids: set[str] = set()
    for person in people:
        if not (isinstance(person, dict) and isinstance(person.get("id"), str)):
            raise fail("someone has no id")
        if not isinstance(person.get("full_name"), str):
            raise fail(f"{person['id']} has no name")
        if person["id"] in ids:
            raise fail(f"{person['id']} is there twice")
        ids.add(person["id"])
    keys = {kind.get("key") for kind in kinds if isinstance(kind, dict)}
    if len(keys) != len(kinds) or BIOLOGICAL not in keys:
        raise fail("the relationship kinds are incomplete")
    link_ids: set[str] = set()
    for link in links:
        props = link.get("properties") if isinstance(link, dict) else None
        if not isinstance(props, dict) or not isinstance(props.get("id"), str):
            raise fail("a link has no id")
        if link.get("type") not in _LINK_TYPES:
            raise fail(f"link {props['id']} is of an unknown type")
        if link.get("source") not in ids or link.get("target") not in ids:
            raise fail(f"link {props['id']} points to someone who isn't there")
        if link["type"] == "PARENT_OF" and props.get("kind", BIOLOGICAL) not in keys:
            raise fail(f"link {props['id']} is of a relationship kind that isn't there")
        if props["id"] in link_ids:
            raise fail(f"link {props['id']} is there twice")
        link_ids.add(props["id"])
    # What a save checks: a family that breaks it would break reading, or the tree.
    for person in people:
        if (problem := unreadable(person)) is not None:
            raise fail(problem)
        if (problem := _unshowable(person)) is not None:
            raise fail(problem)
    for link in links:
        if not _link_reads(link["properties"]):
            raise fail(f"link {link['properties']['id']} can't be read")
    blood = {kind["key"] for kind in kinds if isinstance(kind, dict) and kind.get("blood")}
    family = [
        Link(
            link["properties"]["id"],
            link["type"],
            link["source"],
            link["target"],
            link["properties"].get("kind", BIOLOGICAL) in blood,
        )
        for link in links
    ]
    names = {person["id"]: person["full_name"] for person in people}
    if (problem := family_refusal(family, names)) is not None:
        raise fail(problem)


def _stage(path: Path, staging: Path, here: Path | None = None) -> tuple[dict[str, Any], _Manifest]:
    """Unpack and check the whole archive into `staging`. Changes nothing else. `here`: the
    family's folder now, whose photos that are as the archive has them aren't unpacked again."""
    latest = max(migration.version for migration in load_migrations())
    try:
        with ZipFile(path) as archive:
            manifest = _manifest(archive, path.name)
            if manifest.schema_version > latest:
                raise ArchiveError(
                    f"{path.name} was made by a newer AncesTree. Update AncesTree first."
                )
            if "graph.json" not in manifest.sha256:
                raise ArchiveError(f"{path.name} has no graph.json.")
            listed = {info.filename: info.file_size for info in archive.infolist()}
            if sum(listed.get(name, 0) for name in manifest.sha256) > MOST_TOTAL:
                raise ArchiveError(f"{path.name} is larger than any AncesTree backup.")
            graph_bytes = _copy_checked(archive, "graph.json", manifest.sha256["graph.json"], None)
            for name, expected in manifest.sha256.items():
                if name == "graph.json" or name.split("/")[0] in _RETIRED:
                    continue
                target = _target(staging, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                if here is None or not shared_from(_target(here, name), expected, target):
                    _copy_checked(archive, name, expected, target)
    except (BadZipFile, OSError) as error:
        if isinstance(error, OSError) and error.errno == errno.ENOSPC:
            raise ArchiveError(
                f"There isn't enough room on this computer's disk to unpack {path.name}. "
                "Nothing was changed."
            ) from error
        raise ArchiveError(f"{path.name} can't be read as a backup archive.") from error
    graph = _parsed(graph_bytes)
    # What the backup doesn't have, it says so: no settings kept, or nobody's photo or story in
    # their folder. A file or folder that isn't there is taken for one lost (familyfolder).
    settings = staging / "settings" / "app.json"
    if not settings.exists():
        write_json(settings, {})
    for person in graph["people"]:
        if not person.get("placeholder") and safe_parts([person["id"]]):  # they have none
            (staging / "people" / person["id"]).mkdir(parents=True, exist_ok=True)
    if manifest.schema_version == latest:  # an older one's kinds are brought up to date after
        try:
            for kind in graph["relationship_kinds"]:
                kind_from_props(kind)
        except (KeyError, ValueError, TypeError) as error:
            raise ArchiveError("The archive's relationship kinds can't be read.") from error
    return graph, manifest


def _parsed(graph_bytes: bytes) -> dict[str, Any]:
    """graph.json, read, and checked to hang together."""
    try:
        graph: dict[str, Any] = json.loads(graph_bytes)
    except (ValueError, RecursionError) as error:
        raise ArchiveError("The archive's graph.json can't be read.") from error
    _check_graph(graph)
    return graph


def read_graph(source: IO[bytes], name: str) -> dict[str, Any]:
    """An archive's family alone: its graph.json read and checked as a restore reads it, with
    nothing unpacked, restored or kept. To look at a family without taking it in (S7)."""
    latest = max(migration.version for migration in load_migrations())
    try:
        with ZipFile(source) as archive:
            manifest = _manifest(archive, name)
            if manifest.schema_version > latest:
                raise ArchiveError(f"{name} was made by a newer AncesTree. Update AncesTree first.")
            if "graph.json" not in manifest.sha256:
                raise ArchiveError(f"{name} has no graph.json.")
            graph_bytes = _copy_checked(archive, "graph.json", manifest.sha256["graph.json"], None)
    except (BadZipFile, OSError) as error:
        raise ArchiveError(f"{name} can't be read as a backup archive.") from error
    return _parsed(graph_bytes)


def check_archive(path: Path) -> ArchiveInfo:
    """A backup read whole, as a restore reads it, every file against its checksum and every
    link checked, with nothing restored (0.4.0): so a copy kept elsewhere is known to be good."""
    with tempfile.TemporaryDirectory(prefix="ancestree-check-") as staging:
        _stage(path, Path(staging))
    return read_info(path)


class _Restoring(BaseModel):
    """A restore under way, in RESTORING, for the next start if this one is cut short."""

    stamp: str
    schema_version: int
    had: list[str]  # which of the folders were there before


RESTORING = ".restoring.json"


def _staging(data_dir: Path, stamp: str) -> Path:
    return data_dir / f".restore-{stamp}"


def _previous(data_dir: Path, stamp: str) -> Path:
    return data_dir / f".replaced-{stamp}"


async def settle_restore(ctx: Context) -> bool:
    """As the app starts: a restore that a crash or a power cut stopped after the folders
    began to move. If the database was replaced, what's left of it is done; if not, everything
    as it was is put back, so the family's files are never one backup's and its tree
    another's. Whether there was one."""
    settled = await _settled(ctx)
    await asyncio.to_thread(_clear_unpacked, ctx.data_dir)
    return settled


def _clear_unpacked(data_dir: Path) -> None:
    """What a restore stopped before the folders began to move leaves: copies from the archive
    alone, as big as the family."""
    for staging in data_dir.glob(".restore-*"):
        _remove(staging)
    for left in [*data_dir.glob(".replaced-*"), *data_dir.glob(f".{RESTORING}.*.tmp")]:
        with contextlib.suppress(OSError):  # one with anything of the family's in it stays
            left.rmdir() if left.is_dir() else left.unlink()


async def _settled(ctx: Context) -> bool:
    path = ctx.data_dir / RESTORING
    if not path.exists():
        return False
    try:
        restoring = _Restoring.model_validate_json(bytes_when_free(path))
    except ValueError:  # cut short as it was written: before anything had moved
        taken_away(path)
        return False
    previous = _previous(ctx.data_dir, restoring.stamp)
    staging = _staging(ctx.data_dir, restoring.stamp)
    if await read(ctx, lambda tx: _restored(tx, restoring.stamp)):
        await _catch_up(ctx, restoring.schema_version)
        with contextlib.suppress(OSError):
            await asyncio.to_thread(clean_photos, ctx.data_dir)
        await asyncio.to_thread(_remove, previous)
        taken_away(path)
    elif await asyncio.to_thread(_used_since, ctx.data_dir, path):
        # An earlier version, put back after this one, passes over it and goes on from there:
        # what was saved since is the family's, and what the restore replaced stays beside it.
        log.error("A restore was cut short, and the family changed since: %s is kept", previous)
        taken_away(path)
    else:
        try:
            await asyncio.to_thread(_put_back, ctx.data_dir, staging, previous, restoring.had)
        except OSError as error:
            # What was there stays in `previous`, for someone to put back by hand: not at a
            # later start, over what's been written since.
            log.error("What a restore replaced couldn't be put back from %s: %s", previous, error)
            taken_away(path)
            return True
        taken_away(path)
    return True


def _used_since(data_dir: Path, marker: Path) -> bool:
    """Whether anything in the folders was written after a restore was stopped. What came from
    its archive was written before it moved anything, and it writes nothing more there until
    the database is replaced; the minute is for a save that was under way as it did."""
    stopped = marker.stat().st_mtime + 60
    return any(
        file.stat().st_mtime > stopped
        for name in DATA_FOLDERS
        for file in files_under(data_dir / name)
        if not not_the_familys(Path(file.path))
    )


def _put_back(data_dir: Path, staging: Path, previous: Path, had: list[str]) -> None:
    """The folders as they were before the restore. What it had put there goes to `staging`,
    with the rest of what came from the archive."""
    staging.mkdir(exist_ok=True)
    for name in DATA_FOLDERS:
        live = data_dir / name
        if name in had and not (previous / name).exists():
            continue  # never moved
        if live.exists():
            moved(live, staging / f"{name}-put-back")
        if name in had:
            moved(previous / name, live)


async def _stamp(tx: Tx, stamp: str) -> None:
    """In the transaction that replaces everything: which restore it was, so it's there only
    if that was saved."""
    await tx.run("MERGE (r:Restore) SET r.stamp = $stamp", stamp=stamp)


async def _restored(tx: Tx, stamp: str) -> bool:
    found = await (
        await tx.run("MATCH (r:Restore {stamp: $stamp}) RETURN count(r) > 0 AS done", stamp=stamp)
    ).single()
    return bool(found and found["done"])


def _swap_in(data_dir: Path, staging: Path, previous: Path) -> Callable[[], None]:
    """Put the staged folders in place of the live ones, which move to `previous`.
    Returns how to put everything back."""
    moves: list[tuple[Path, Path]] = []
    made: list[Path] = []

    def undo() -> None:
        for folder in reversed(made):
            shutil.rmtree(folder, ignore_errors=True)
        for source, target in reversed(moves):
            moved(target, source)

    try:
        for name in DATA_FOLDERS:
            live = data_dir / name
            if live.exists():
                moved(live, previous / name)
                moves.append((live, previous / name))
            if (staging / name).exists():
                moved(staging / name, live)
                moves.append((staging / name, live))
            else:
                live.mkdir()
                made.append(live)
    except OSError as error:
        undo()
        raise ArchiveError(
            "The folders in the data folder couldn't be replaced. A program may have a file "
            "in them open, such as Obsidian: close it and try again. Nothing was changed."
        ) from error
    return undo


async def _replace_graph(tx: Tx, graph: dict[str, Any]) -> None:
    def rows(items: list[dict[str, Any]], **fields: str) -> list[dict[str, Any]]:
        return [
            {
                "props": {k: v for k, v in item.items() if k not in _TIMES},
                **{k: item.get(k) for k in _TIMES},
                **{name: item[key] for name, key in fields.items()},
            }
            for item in items
        ]

    await tx.run("MATCH (n) WHERE n:Person OR n:RelationshipKind DETACH DELETE n")
    await tx.run(
        "UNWIND $kinds AS kind CREATE (k:RelationshipKind) SET k = kind",
        kinds=graph["relationship_kinds"],
    )
    await tx.run(
        """
        UNWIND $rows AS row
        CREATE (p:Person)
        SET p = row.props,
            p.created_at = CASE WHEN row.created_at IS NULL THEN null
                                ELSE datetime(row.created_at) END,
            p.updated_at = CASE WHEN row.updated_at IS NULL THEN null
                                ELSE datetime(row.updated_at) END
        """,
        rows=rows(graph["people"]),
    )
    for link_type, query in _CREATE_LINKS.items():
        links = [link for link in graph["links"] if link["type"] == link_type]
        link_rows = [
            {**row, "source": link["source"], "target": link["target"]}
            for row, link in zip(rows([link["properties"] for link in links]), links, strict=True)
        ]
        await tx.run(query, rows=link_rows)


# A relationship's type can't be a query parameter, so each type has its own query.
_CREATE_LINKS: dict[str, LiteralString] = {
    "PARENT_OF": """
        UNWIND $rows AS row
        MATCH (a:Person {id: row.source}), (b:Person {id: row.target})
        CREATE (a)-[r:PARENT_OF]->(b)
        SET r = row.props,
            r.created_at = CASE WHEN row.created_at IS NULL THEN null
                                ELSE datetime(row.created_at) END
        """,
    "SPOUSE_OF": """
        UNWIND $rows AS row
        MATCH (a:Person {id: row.source}), (b:Person {id: row.target})
        CREATE (a)-[r:SPOUSE_OF]->(b)
        SET r = row.props,
            r.created_at = CASE WHEN row.created_at IS NULL THEN null
                                ELSE datetime(row.created_at) END
        """,
}


async def _catch_up(ctx: Context, schema_version: int) -> None:
    """An archive from an older AncesTree: redo the newer migrations on what it restored.
    Migrations are written to be run again safely (IF NOT EXISTS, MERGE)."""
    for migration in load_migrations():
        if migration.version > schema_version:
            for statement in migration.statements:
                # Trusted text from this package's own migration files, never user input.
                await ctx.driver.execute_query(statement, database_=ctx.database)


def _remove(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


async def anyone(tx: Tx) -> bool:
    """Whether there's anyone in the tree."""
    found = await (await tx.run("MATCH (p:Person) RETURN count(p) > 0 AS anyone")).single()
    return bool(found and found["anyone"])


@folders_still()  # a photo or a story saved meanwhile waits, and goes to who's there then
async def restore_archive(
    ctx: Context,
    path: Path,
    *,
    backup_first: bool = True,
    still: Callable[[], Awaitable[bool]] | None = None,
) -> BackupRestored:
    """Replace everything with what the archive at `path` holds. Everything as it was is
    backed up first, with the other backups, unless it can always be had again: a relative's
    family, as the family folder brings it once it has first arrived. An empty tree has
    nothing to keep, so it isn't backed up. `still`: asked last of all, whether everything here
    is as it was when the archive was made from it; if not, nothing is replaced."""
    stamp = datetime.now().strftime("%Y-%m-%dT%H-%M-%S-%f")
    staging = _staging(ctx.data_dir, stamp)
    previous = _previous(ctx.data_dir, stamp)
    marker = ctx.data_dir / RESTORING
    backup_name = ""
    try:
        graph, manifest = await asyncio.to_thread(_stage, path, staging, ctx.data_dir)
        if backup_first and await read(ctx, anyone):
            try:
                backup = await create_backup(
                    ctx.driver, ctx.database, ctx.data_dir, ctx.backups, ctx.family
                )
            except OSError as error:
                raise ArchiveError(
                    f"Nothing was restored: everything as it is now couldn't be backed up first "
                    f"to {ctx.backups}: {plainly(error)}."
                ) from error
            backup_name = backup.path.name
        if still is not None and not await still():
            raise ChangedMeanwhileError("Something here changed meanwhile: nothing was restored.")
        previous.mkdir()
        restoring = _Restoring(
            stamp=stamp,
            schema_version=manifest.schema_version,
            had=[name for name in DATA_FOLDERS if (ctx.data_dir / name).exists()],
        )

        async def replace(tx: Tx) -> None:
            await _replace_graph(tx, graph)
            await _stamp(tx, stamp)

        await asyncio.to_thread(write_json, marker, restoring.model_dump())
        try:
            undo = await asyncio.to_thread(_swap_in, ctx.data_dir, staging, previous)
        except ArchiveError:  # all put back. Stopped any other way, as by AncesTree closing,
            marker.unlink(missing_ok=True)  # they may be moving still: for the next start
            raise
        try:
            await write(ctx, replace)
        except BaseException as error:
            # Saved all the same, if only the answer was lost? With no answer to that either,
            # it's settled at the next start.
            if not await read(ctx, lambda tx: _restored(tx, stamp)):
                await asyncio.to_thread(undo)
                marker.unlink(missing_ok=True)
                if isinstance(error, (ClientError, OverflowError, TypeError, ValueError)):
                    raise ArchiveError(
                        f"{path.name} holds something AncesTree can't keep, so nothing was changed."
                    ) from error
                raise
        # From here on, everything is the backup's.
        await _catch_up(ctx, manifest.schema_version)
        # What the backup brings back loses its camera's metadata too (0.4.2): one made before
        # holds the photos as they were.
        with contextlib.suppress(OSError):
            await asyncio.to_thread(clean_photos, ctx.data_dir)
        await asyncio.to_thread(_remove, previous)  # kept in the backup just made
        marker.unlink(missing_ok=True)
    finally:
        if not marker.exists():  # or the next start settles it (`settle_restore`)
            await asyncio.to_thread(_remove, staging)  # only copies from the archive
            with contextlib.suppress(OSError):
                previous.rmdir()  # empty, unless what was there couldn't be put back
    return BackupRestored(
        made_at=manifest.created_at,
        people=sum(1 for person in graph["people"] if not person.get("placeholder")),
        links=len(graph["links"]),
        files=len(manifest.sha256) - 1,
        backup=backup_name,
    )
