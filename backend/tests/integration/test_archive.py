"""Backups and restoring them: export → restore → export
gives an identical result, and a bad archive changes nothing."""

import errno
import hashlib
import json
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid7
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest
from neo4j import AsyncDriver
from PIL import Image

from ancestree.config import Settings
from ancestree.exchange.backup import create_backup
from ancestree.main import create_app
from ancestree.services.context import Context
from tests.integration.conftest import create_person, link

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def png() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (400, 300), (40, 120, 90)).save(buffer, "PNG")
    return buffer.getvalue()


async def snapshot(ctx: Context) -> tuple[dict[str, Any], dict[str, str]]:
    """Everything, as a backup holds it: the graph, and a checksum for every file."""
    backup = await create_backup(ctx.driver, ctx.database, ctx.data_dir, ctx.data_dir / "exports")
    with ZipFile(backup.path) as archive:
        graph = json.loads(archive.read("graph.json"))
        manifest = json.loads(archive.read("manifest.json"))
    backup.path.unlink()  # only taken to compare
    files = {name: digest for name, digest in manifest["sha256"].items() if name != "graph.json"}
    return graph, files


async def build_tree(client: httpx.AsyncClient) -> dict[str, str]:
    """A small tree made through the app: links, a photo, a story, settings and the Trash."""
    hassan = await create_person(client, "Hassan bin Ismail", gender="male", birth_date="12/3/1938")
    mariam = await create_person(client, "Mariam binti Salleh", gender="female")
    yusof = await create_person(client, "Yusof bin Hassan", gender="male")
    zul = await create_person(client, "Zul")
    assert (await link(client, hassan["id"], mariam["id"], "spouse")).status_code == 201
    for parent in (hassan, mariam):
        assert (await link(client, parent["id"], yusof["id"], "parent")).status_code == 201
    photo = await client.put(
        f"/api/persons/{hassan['id']}/photo", files={"file": ("h.png", png(), "image/png")}
    )
    assert photo.status_code == 200, photo.text
    story = {"story": "He worked on the railway.", "sources": ["A letter"], "base_version": "none"}
    assert (await client.put(f"/api/persons/{hassan['id']}/biography", json=story)).is_success
    centre = {"centre": hassan["id"], "colours": "generation"}
    assert (await client.put("/api/settings", json=centre)).is_success
    assert (await client.delete(f"/api/persons/{zul['id']}")).is_success
    return {"hassan": hassan["id"], "mariam": mariam["id"], "yusof": yusof["id"]}


async def test_restoring_a_backup_brings_back_exactly_what_it_holds(
    client: httpx.AsyncClient, driver: AsyncDriver, settings: Settings
) -> None:
    ctx = Context(driver, settings.neo4j_database, settings.data_dir)
    ids = await build_tree(client)
    made = await client.post("/api/exports", json={"format": "archive"})
    assert made.status_code == 201, made.text
    before = await snapshot(ctx)
    # Then everything changes: someone new, a story rewritten, a link gone, other settings.
    await create_person(client, "Aminah")
    version = (await client.get(f"/api/persons/{ids['hassan']}/biography")).json()["version"]
    rewrite = {"story": "Rewritten.", "sources": [], "base_version": version}
    await client.put(f"/api/persons/{ids['hassan']}/biography", json=rewrite)
    [spouse] = (await client.get(f"/api/persons/{ids['hassan']}")).json()["spouses"]
    await client.delete(f"/api/relationships/{spouse['link_id']}")
    await client.put("/api/settings", json={"centre": None, "colours": "off"})
    changed = await snapshot(ctx)
    assert changed != before

    restored = await client.post(f"/api/backups/{made.json()['name']}/restore")

    assert restored.status_code == 200, restored.text
    after = await snapshot(ctx)
    assert after[0] == before[0]  # people, links and kinds, timestamps included
    assert after[1] == before[1]  # every file, byte for byte
    body = restored.json()
    assert (body["people"], body["links"]) == (len(before[0]["people"]), len(before[0]["links"]))
    # What was replaced is kept: the backup made just before holds the changed tree.
    with ZipFile(settings.data_dir / "exports" / body["backup"]) as archive:
        graph = json.loads(archive.read("graph.json"))
    assert "Aminah" in {person["full_name"] for person in graph["people"]}
    leftovers = [p.name for p in settings.data_dir.iterdir() if p.name.startswith(".")]
    assert leftovers == []
    # And the app works on it: the story reads back, the photo is served.
    story = (await client.get(f"/api/persons/{ids['hassan']}/biography")).json()
    assert story["story"] == "He worked on the railway."
    avatar = await client.get(f"/api/persons/{ids['hassan']}/photo/avatar?size=128")
    assert avatar.status_code == 200


async def test_a_backup_with_copies_to_edit_restores_without_their_records(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    """Backups made while there were copies to edit hold copies/, what each started from.
    They restore as ever, and the records are left out: nothing reads them now."""
    good = await a_backup(client, settings)
    older = good.with_name("ancestree-backup-with-copies.zip")
    name = f"copies/{uuid7()}/about.json"
    record = json.dumps({"for": "Mak Long"}).encode()
    with ZipFile(good) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    manifest["sha256"][name] = hashlib.sha256(record).hexdigest()
    rezip(good, older, {name: record, "manifest.json": json.dumps(manifest).encode()})

    restored = await client.post(f"/api/backups/{older.name}/restore")

    assert restored.status_code == 200, restored.text
    assert not (settings.data_dir / "copies").exists()


async def test_a_backup_from_an_older_database_is_brought_up_to_date(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    """One made before the kinds of parent had Malay and Javanese words."""

    async def words() -> dict[str, Any]:
        kinds = (await client.get("/api/relationship-kinds")).json()
        return {kind["key"]: kind["words"] for kind in kinds}

    before = await words()
    assert set(before["adoptive"]) == {"ms", "jv"}
    good = await a_backup(client, settings)
    with ZipFile(good) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        graph = json.loads(archive.read("graph.json"))
    for kind in graph["relationship_kinds"]:
        for name in [name for name in kind if name.endswith(("_ms", "_jv"))]:
            del kind[name]
    graph["schema_version"] = manifest["schema_version"] = 2
    data = json.dumps(graph).encode()
    manifest["sha256"]["graph.json"] = hashlib.sha256(data).hexdigest()
    older = good.with_name("older.zip")
    rezip(good, older, {"graph.json": data, "manifest.json": json.dumps(manifest).encode()})

    restored = await client.post(f"/api/backups/{older.name}/restore")

    assert restored.status_code == 200, restored.text
    assert await words() == before


async def test_restoring_into_an_empty_tree_backs_nothing_up(
    client: httpx.AsyncClient, settings: Settings, driver: AsyncDriver
) -> None:
    good = await a_backup(client, settings)
    async with driver.session(database=settings.neo4j_database) as session:
        await session.run("MATCH (p:Person) DETACH DELETE p")
    before = sorted(p.name for p in (settings.data_dir / "exports").glob("*.zip"))

    restored = await client.post(f"/api/backups/{good.name}/restore")

    assert restored.status_code == 200, restored.text
    assert restored.json()["backup"] == ""  # nothing to keep
    assert sorted(p.name for p in (settings.data_dir / "exports").glob("*.zip")) == before


async def test_a_family_from_a_backup_is_filled_with_it_only_while_no_ones_there(
    client: httpx.AsyncClient, driver: AsyncDriver, settings: Settings
) -> None:
    """Tried again at a second start, when the first was stopped, it never takes the place of
    anyone there by then."""
    archive = await a_backup(client, settings)
    held = {person["id"] for person in (await client.get("/api/graph")).json()["people"]}
    async with driver.session(database=settings.neo4j_database) as session:
        await session.run("MATCH (p:Person) DETACH DELETE p")

    added = ""
    for expected in (held, held):
        app = create_app(settings.model_copy(update={"restore_first": archive}))
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as opened:
                people = (await opened.get("/api/graph")).json()["people"]
                assert {person["id"] for person in people} == expected | {added} - {""}
                if not added:
                    added = (await create_person(opened, "Added since"))["id"]


async def test_a_restore_that_cant_back_up_first_says_why_in_plain_words(
    client: httpx.AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = await a_backup(client, settings)

    async def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr("ancestree.exchange.restore.create_backup", full)
    message = await refused(client, settings, good)
    assert message.endswith(": the disk is full."), message


def rezip(source: Path, target: Path, change: dict[str, bytes | None]) -> None:
    """A copy of an archive with some entries replaced, added, or (None) left out."""
    with ZipFile(source) as old, ZipFile(target, "w", compression=ZIP_DEFLATED) as new:
        for info in old.infolist():
            if info.filename not in change:
                new.writestr(info.filename, old.read(info.filename))
        for name, data in change.items():
            if data is not None:
                new.writestr(name, data)


async def refused(client: httpx.AsyncClient, settings: Settings, archive: Path) -> str:
    """Restore `archive` (in the exports folder); it must be refused with nothing changed.
    Returns the message."""
    zips_before = sorted(p.name for p in (settings.data_dir / "exports").glob("*.zip"))
    graph_before = (await client.get("/api/graph")).json()

    response = await client.post(f"/api/backups/{archive.name}/restore")

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "bad_archive"
    assert (await client.get("/api/graph")).json() == graph_before
    # Refused before anything was backed up, replaced or unpacked.
    assert sorted(p.name for p in (settings.data_dir / "exports").glob("*.zip")) == zips_before
    assert [p.name for p in settings.data_dir.iterdir() if p.name.startswith(".")] == []
    message: str = response.json()["detail"]["message"]
    return message


async def a_backup(client: httpx.AsyncClient, settings: Settings) -> Path:
    await build_tree(client)
    made = (await client.post("/api/exports", json={"format": "archive"})).json()
    return settings.data_dir / "exports" / str(made["name"])


async def test_a_damaged_archive_changes_nothing(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    good = await a_backup(client, settings)
    with ZipFile(good) as archive:
        story = next(n for n in archive.namelist() if n.endswith("biography.md"))
    damaged = good.with_name("damaged.zip")
    rezip(good, damaged, {story: b"Not what was saved."})

    assert "doesn't match its checksum" in await refused(client, settings, damaged)


async def test_an_archive_cannot_put_files_outside_the_data_folder(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    good = await a_backup(client, settings)
    with ZipFile(good) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    evil = b"not yours"
    manifest["sha256"]["people/../../outside.txt"] = hashlib.sha256(evil).hexdigest()
    crafted = good.with_name("crafted.zip")
    rezip(
        good,
        crafted,
        {"people/../../outside.txt": evil, "manifest.json": json.dumps(manifest).encode()},
    )

    assert "unexpected place" in await refused(client, settings, crafted)
    assert not (settings.data_dir.parent / "outside.txt").exists()


async def test_an_archive_that_doesnt_hang_together_is_refused(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    good = await a_backup(client, settings)
    with ZipFile(good) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        graph = json.loads(archive.read("graph.json"))
    graph["links"][0]["target"] = "01a0e0c2-0000-7000-8000-000000000000"  # nobody
    data = json.dumps(graph).encode()
    manifest["sha256"]["graph.json"] = hashlib.sha256(data).hexdigest()
    broken = good.with_name("broken.zip")
    rezip(good, broken, {"graph.json": data, "manifest.json": json.dumps(manifest).encode()})

    assert "points to someone who isn't there" in await refused(client, settings, broken)


async def test_an_archive_from_a_newer_ancestree_is_refused(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    good = await a_backup(client, settings)
    with ZipFile(good) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    manifest["schema_version"] = 99
    newer = good.with_name("newer.zip")
    rezip(good, newer, {"manifest.json": json.dumps(manifest).encode()})

    assert "newer AncesTree" in await refused(client, settings, newer)


async def test_a_backup_damaged_inside_is_said_to_be_damaged(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    """A disk that fails changes bytes inside the archive: they no longer unpack, and Python
    raises zlib's own error for them, not the archive's."""
    good = await a_backup(client, settings)
    data = bytearray(good.read_bytes())
    with ZipFile(good) as archive:
        info = archive.getinfo("graph.json")
    start = info.header_offset + 30 + len(info.filename)
    data[start : start + 20] = b"\xff" * 20
    damaged = good.with_name("damaged-inside.zip")
    damaged.write_bytes(data)

    assert "damaged" in await refused(client, settings, damaged)
    checked = await client.post(f"/api/backups/{damaged.name}/check")
    assert checked.status_code == 422, checked.text


@pytest.mark.parametrize(
    ("at", "value"),
    [(6, 1), (8, 99)],  # locked with a zip's own password; packed in a way no one knows
    ids=["locked", "packed oddly"],
)
async def test_an_archive_ancestree_never_makes_is_refused(
    client: httpx.AsyncClient, settings: Settings, at: int, value: int
) -> None:
    good = await a_backup(client, settings)
    data = bytearray(good.read_bytes())
    entry = data.find(b"PK\x01\x02")  # the list at the archive's end: graph.json is its first
    assert data[30:40] == data[entry + 46 : entry + 56] == b"graph.json"
    data[at] = data[entry + at + 2] = value
    odd = good.with_name("odd.zip")
    odd.write_bytes(data)

    assert "damaged" in await refused(client, settings, odd)


async def test_a_backup_whose_day_has_no_time_zone_leaves_the_others_in_the_list(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    good = await a_backup(client, settings)
    with ZipFile(good) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    manifest["created_at"] = "2026-01-01T00:00:00"
    odd = good.with_name("ancestree-backup-2026-01-01T00-00-00.zip")
    rezip(good, odd, {"manifest.json": json.dumps(manifest).encode()})

    listed = await client.get("/api/backups")

    assert listed.status_code == 200, listed.text
    assert good.name in [backup["name"] for backup in listed.json()["backups"]]


async def test_a_file_thats_no_backup_is_refused_by_no_name_of_the_apps_own(
    client: httpx.AsyncClient,
) -> None:
    sent = await client.post("/api/backups", files={"file": ("holiday.zip", b"not a zip at all")})
    assert sent.status_code == 422, sent.text
    message = sent.json()["detail"]["message"]
    assert "isn't an AncesTree backup" in message
    assert ".partial" not in message


@pytest.mark.parametrize(
    ("of", "changed"),
    [
        ("people", {"created_at": "not a time"}),
        ("people", {"something": 2**70}),
        ("people", {"something": {"nested": 1}}),
        ("relationship_kinds", {"label": None}),
    ],
    ids=["no time", "too big a number", "nested", "a kind with no name"],
)
async def test_what_the_database_or_the_app_couldnt_hold_is_refused(
    client: httpx.AsyncClient, settings: Settings, of: str, changed: dict[str, Any]
) -> None:
    good = await a_backup(client, settings)
    with ZipFile(good) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        graph = json.loads(archive.read("graph.json"))
    before = (await client.get("/api/graph")).json()
    graph[of][0] |= changed
    data = json.dumps(graph).encode()
    manifest["sha256"]["graph.json"] = hashlib.sha256(data).hexdigest()
    odd = good.with_name("odd.zip")
    rezip(good, odd, {"graph.json": data, "manifest.json": json.dumps(manifest).encode()})

    response = await client.post(f"/api/backups/{odd.name}/restore")

    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "bad_archive"
    assert (await client.get("/api/graph")).json() == before
