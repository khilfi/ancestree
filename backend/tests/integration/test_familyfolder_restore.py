"""The family through the family folder: the keeper's family as entries, and a relative's
computer restoring it, with a real database. The made-up family, with a photo and a story."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any

import pytest
from neo4j import AsyncDriver
from PIL import Image

from ancestree.config import Settings
from ancestree.exchange.restore import ChangedMeanwhileError, restore_archive
from ancestree.familyfolder.changes import family_to_send, own_changes, rebased
from ancestree.familyfolder.entries import build_archive, family_entries
from ancestree.media.metadata import without_metadata
from ancestree.media.photos import process_photo
from ancestree.migrations.runner import apply_migrations
from ancestree.repo.export import export_graph
from ancestree.seed.loader import load_seed
from ancestree.services.context import Context
from ancestree.storage import files

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


NOTE = b"\xff\xeb\x00\x10a made-up note"  # a part of a JPEG this version leaves as it is


def _photo_with_a_note(colour: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (400, 300), colour).save(buffer, "JPEG")
    data = buffer.getvalue()
    return data[:2] + NOTE + data[2:]


async def _everyone(driver: AsyncDriver, settings: Settings) -> list[dict[str, Any]]:
    graph = await export_graph(driver, settings.neo4j_database)
    return sorted(
        (person for person in graph["people"] if not person.get("placeholder")),
        key=lambda person: str(person["id"]),
    )


def _plain(graph: dict[str, Any]) -> dict[str, Any]:
    def text(value: object) -> str:
        return str(value.iso_format())  # type: ignore[attr-defined]

    found: dict[str, Any] = json.loads(json.dumps(graph, default=text))
    return found


async def test_a_relatives_computer_restores_the_family_as_the_keeper_has_it(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    await apply_migrations(driver, settings.neo4j_database)
    await load_seed(driver, settings.neo4j_database)
    keeper_dir = settings.data_dir
    graph = await export_graph(driver, settings.neo4j_database)
    someone = graph["people"][0]["id"]
    folder = keeper_dir / "people" / someone
    (folder / "photos").mkdir(parents=True)
    (folder / "photos" / "portrait.jpg").write_bytes(b"\xff\xd8 a made-up photo")
    (folder / "biography.md").write_text("# A made-up story\n", encoding="utf-8")
    (keeper_dir / "settings").mkdir(parents=True, exist_ok=True)
    (keeper_dir / "settings" / "app.json").write_text(
        json.dumps(
            {
                "kinship": {"language": "ms", "titles": ["long", "ngah", "chik"], "youngest": "su"},
                "places": {"pins": []},
                "me": {"person": someone},
            }
        ),
        encoding="utf-8",
    )

    blobs: dict[str, bytes] = {}

    def store(data: bytes) -> str:
        name = hashlib.sha256(data).hexdigest()[:32]
        blobs[name] = data
        return name

    named: dict[str, tuple[int, int, str, str]] = {}
    entries = family_entries(graph, keeper_dir, "Keluarga Contoh", store, named)
    assert entries["setting/kinship"] == {"titles": ["long", "ngah", "chik"], "youngest": "su"}
    assert "me" not in json.dumps(entries["setting/kinship"])  # "Me" stays on each computer
    stored = len(blobs)
    family_entries(graph, keeper_dir, "Keluarga Contoh", store, named)
    assert len(blobs) == stored  # unchanged files aren't read or stored again

    # The relative's computer: its own data folder, its own choices, the database emptied.
    relative_dir = tmp_path / "relative"
    (relative_dir / "settings").mkdir(parents=True)
    (relative_dir / "settings" / "app.json").write_text(
        json.dumps({"kinship": {"language": "jv"}, "tree": {"colours": "generation"}}),
        encoding="utf-8",
    )
    await driver.execute_query(
        "MATCH (n) WHERE n:Person OR n:RelationshipKind DETACH DELETE n",
        database_=settings.neo4j_database,
    )
    tomb = relative_dir / "trash" / "2026-10-03T10-00-00_someone" / "tombstone.json"
    tomb.parent.mkdir(parents=True)
    tomb.write_text('{"format": 1}', encoding="utf-8")  # someone this computer deleted
    received = tmp_path / "received"
    received.mkdir()
    archive = build_archive(entries, blobs.get, relative_dir, received, keep_trash=True)
    assert archive is not None
    ctx = Context(driver, settings.neo4j_database, relative_dir)
    restored = await restore_archive(ctx, archive, backup_first=False)

    # Something here changed since: nothing is replaced.
    async def changed() -> bool:
        return False

    assert restored.backup == ""
    now = _plain(await export_graph(driver, settings.neo4j_database))
    with pytest.raises(ChangedMeanwhileError):
        await restore_archive(ctx, archive, backup_first=False, still=changed)
    assert _plain(await export_graph(driver, settings.neo4j_database)) == now
    assert not [path for path in relative_dir.iterdir() if path.name.startswith(".")]
    assert not (relative_dir / "exports").exists()  # no backup made before it
    again = await export_graph(driver, settings.neo4j_database)
    assert _plain(again) == _plain(graph)
    here = relative_dir / "people" / someone
    assert (here / "photos" / "portrait.jpg").read_bytes() == b"\xff\xd8 a made-up photo"
    assert (here / "biography.md").read_text(encoding="utf-8") == "# A made-up story\n"
    kept = json.loads((relative_dir / "settings" / "app.json").read_text(encoding="utf-8"))
    assert kept["kinship"] == {
        "language": "jv",
        "titles": ["long", "ngah", "chik"],
        "youngest": "su",
    }
    assert kept["tree"] == {"colours": "generation"}
    assert "me" not in kept  # the keeper's "Me" never travels
    assert tomb.read_text(encoding="utf-8") == '{"format": 1}'  # its own Trash stays (0.3.1)


async def test_a_change_taken_in_writes_no_photo_again(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    """Each change of the keeper's is taken in whole. The photos here already stay the files
    they are; one that isn't as it should be, and a story, are written."""
    await apply_migrations(driver, settings.neo4j_database)
    await load_seed(driver, settings.neo4j_database)
    keeper_dir = settings.data_dir
    graph = await export_graph(driver, settings.neo4j_database)
    first, second = (str(person["id"]) for person in graph["people"][:2])
    photos = {pid: os.urandom(100_000) for pid in (first, second)}
    for pid, data in photos.items():
        (keeper_dir / "people" / pid / "photos").mkdir(parents=True)
        (keeper_dir / "people" / pid / "photos" / "1.jpg").write_bytes(data)
    story = "A made-up story\n" * 5000
    (keeper_dir / "people" / first / "biography.md").write_text(story, encoding="utf-8")
    blobs: dict[str, bytes] = {}

    def store(data: bytes) -> str:
        name = hashlib.sha256(data).hexdigest()[:32]
        blobs[name] = data
        return name

    entries = family_entries(graph, keeper_dir, "Keluarga Contoh", store, {})
    relative_dir, received = tmp_path / "relative", tmp_path / "received"
    relative_dir.mkdir()
    received.mkdir()
    ctx = Context(driver, settings.neo4j_database, relative_dir)
    asked: list[str] = []

    def fetch(name: str) -> bytes | None:
        asked.append(name)
        return blobs.get(name)

    async def take_in() -> None:
        archive = build_archive(entries, fetch, relative_dir, received, keep_trash=True)
        assert archive is not None
        await restore_archive(ctx, archive, backup_first=False)
        archive.unlink()

    await take_in()
    here = {pid: relative_dir / "people" / pid / "photos" / "1.jpg" for pid in photos}
    told = relative_dir / "people" / first / "biography.md"
    was = {path: path.stat().st_ino for path in (*here.values(), told)}
    here[second].write_bytes(b"spoilt" + photos[second][6:])
    asked.clear()
    await take_in()

    assert here[first].stat().st_ino == was[here[first]]  # the same file, never written again
    assert here[first].stat().st_nlink == 1  # and with no other name left
    assert entries[f"file/people/{first}/photos/1.jpg"]["blob"] not in asked
    assert here[second].stat().st_ino != was[here[second]]
    assert told.stat().st_ino != was[told]
    assert {pid: path.read_bytes() for pid, path in here.items()} == photos
    assert told.read_text(encoding="utf-8") == story

    here[first].chmod(0o444)  # copied back from a disc, say: Windows takes no name of it away
    await take_in()
    assert here[first].read_bytes() == photos[first]
    assert os.access(here[first], os.W_OK)
    assert list(received.iterdir()) == []


def test_an_archive_waits_for_every_file(tmp_path: Path) -> None:
    entries: dict[str, dict[str, Any]] = {
        "schema": {"version": 9},
        "file/people/x/photo.jpg": {
            "size": 3,
            "sha256": hashlib.sha256(b"abc").hexdigest(),
            "blob": "b1",
        },
    }
    assert build_archive(entries, lambda name: None, tmp_path, tmp_path) is None
    assert list(tmp_path.iterdir()) == []  # nothing left behind


@pytest.mark.parametrize("cleaning", ["the same", "stricter"])
async def test_a_family_just_received_is_never_a_change_of_this_computers(
    driver: AsyncDriver,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cleaning: str,
) -> None:
    """Nothing touched since it arrived, nothing to send: whatever the restore did to it on
    the way in, and whatever the version on either side."""
    await apply_migrations(driver, settings.neo4j_database)
    await load_seed(driver, settings.neo4j_database)
    keeper_dir = settings.data_dir
    people = await _everyone(driver, settings)
    whole = {
        "nickname": "Tok Su",
        "birth_year": 1950,
        "birth_month": 3,
        "birth_day": 12,
        "birth_qualifier": "exact",
        "residence_address": "12 Jalan Contoh",
        "residence_lat": 3.139003,
        "residence_lon": 101.686855,
        "residence_exact": "hand",
        "has_photo": True,
        "photo_version": 2,
    }
    first, second = people[0]["id"], people[1]["id"]
    for pid, props in ((first, whole), (second, {"has_photo": True, "photo_version": 1})):
        await driver.execute_query(
            "MATCH (p:Person {id: $id}) SET p += $props",
            id=pid,
            props=props,
            database_=settings.neo4j_database,
        )
    for pid, colour in ((first, "red"), (first, "blue"), (second, "green")):
        original = _photo_with_a_note(colour)
        files.store_photo(keeper_dir, pid, original, process_photo(original))
    (keeper_dir / "people" / first / "biography.md").write_bytes(b"# A made-up story\n")

    graph = await export_graph(driver, settings.neo4j_database)
    blobs: dict[str, bytes] = {}

    def store(data: bytes) -> str:
        name = hashlib.sha256(data).hexdigest()[:32]
        blobs[name] = data
        return name

    received = family_entries(graph, keeper_dir, "Keluarga Contoh", store, {})
    originals = [key for key in received if "original." in key]
    assert len(originals) == 3  # one of them an earlier photo

    if cleaning == "stricter":

        def stricter(data: bytes, extension: str) -> bytes:
            return without_metadata(data, extension).replace(NOTE, b"")

        monkeypatch.setattr("ancestree.storage.files.without_metadata", stricter)
    relative_dir = tmp_path / "relative"
    relative_dir.mkdir()
    archive = build_archive(received, blobs.get, relative_dir, tmp_path)
    assert archive is not None
    ctx = Context(driver, settings.neo4j_database, relative_dir)
    await restore_archive(ctx, archive, backup_first=False)
    graph = await export_graph(driver, settings.neo4j_database)
    here = family_entries(graph, relative_dir, "Keluarga Contoh", store, {})
    assert (here != received) == (cleaning == "stricter")

    assert own_changes(received, here) == {}
    assert family_to_send(here, received, relative_dir)["photos"] == {}
    # Nor does it hold the keeper's next photo back.
    newer = {**received, originals[0]: {**received[originals[0]], "blob": "b" * 32}}
    assert rebased(received, here, newer)[originals[0]] == newer[originals[0]]

    # A photo changed here is, with its original.
    original = _photo_with_a_note("white")
    files.store_photo(relative_dir, second, original, process_photo(original))
    changed = family_entries(graph, relative_dir, "Keluarga Contoh", store, {})
    assert f"file/people/{second}/profile/original.jpg" in own_changes(received, changed)
    assert list(family_to_send(changed, received, relative_dir)["photos"]) == [second]
