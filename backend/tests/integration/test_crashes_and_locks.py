"""A family survives what a computer does to it: a file open in another program, a damaged one,
the power going half way through a change. Names are the fictional family's."""

import asyncio
import io
import json
import os
import shutil
import sys
import threading
import time
from collections.abc import Callable, Coroutine
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest
from neo4j import AsyncDriver
from PIL import Image

from ancestree.config import Settings
from ancestree.exchange import backup
from ancestree.exchange import restore as restoring
from ancestree.exchange.backup import create_backup
from ancestree.familyfolder.entries import family_entries
from ancestree.main import create_app
from ancestree.media import photos
from ancestree.media.photos import process_photo
from ancestree.repo.export import export_graph
from ancestree.services import journal, snapshots
from ancestree.services import people as people_service
from ancestree.services import photos as photos_service
from ancestree.services.context import Context, write
from ancestree.storage import files
from tests.integration.conftest import create_person

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

windows = pytest.mark.skipif(
    sys.platform != "win32", reason="only Windows keeps an open file where it is"
)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(files, "_WAITS", (0.0,), raising=False)


@pytest.fixture
def ctx(driver: AsyncDriver, settings: Settings) -> Context:
    return Context(driver, settings.neo4j_database, settings.data_dir)


def picture(colour: str = "teal") -> bytes:
    made = io.BytesIO()
    Image.new("RGB", (300, 300), colour).save(made, "PNG")
    return made.getvalue()


async def with_a_photo_and_a_story(client: httpx.AsyncClient, name: str) -> str:
    pid = str((await create_person(client, name))["id"])
    photo = {"file": ("photo.png", picture(), "image/png")}
    assert (await client.put(f"/api/persons/{pid}/photo", files=photo)).is_success
    story = {"story": "Her story.", "sources": [], "base_version": "none"}
    assert (await client.put(f"/api/persons/{pid}/biography", json=story)).is_success
    return pid


def held(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


async def opened_again(settings: Settings, *pages: str) -> list[Any]:
    """What these addresses answer once the app has been started again."""
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return [await client.get(page) for page in pages]


DAMAGED = [
    "",
    '{"format": 1, "per',
    "\0" * 64,
    "{}",
    "[]",
    "[" * 100_000,
    '{"deleted_at": "2026-12-01T10:00:00+08:00"}',
    '{"deleted_at": "0001-01-01T00:00:00", "person": {"id": 1, "full_name": "A"}, "links": []}',
    '{"deleted_at": "9999-12-31T00:00:00+00:00", "person": {"id": 1}, "links": 1}',
]


# --- The Trash ----------------------------------------------------------------------------------


@pytest.mark.parametrize("damage", DAMAGED, ids=lambda text: text[:12] or "empty")
async def test_a_damaged_item_in_the_trash_stops_nothing(
    client: httpx.AsyncClient, settings: Settings, damage: str
) -> None:
    siti = await create_person(client, "Siti binti Hassan")
    ali = await create_person(client, "Ali bin Hassan")
    entry = (await client.delete(f"/api/persons/{siti['id']}")).json()["entry"]
    await client.delete(f"/api/persons/{ali['id']}")
    (settings.data_dir / "trash" / entry / "tombstone.json").write_text(damage, encoding="utf-8")

    [trash, tree] = await opened_again(settings, "/api/trash", "/api/graph")

    # And it's said: she dropped out of the list with nothing said.
    assert [(each["full_name"], each["damaged"]) for each in trash.json()] == [
        ("Ali bin Hassan", False),
        ("Siti binti Hassan", True),
    ]
    assert tree.status_code == 200
    assert (settings.data_dir / "trash" / entry).is_dir()  # never deleted for being damaged
    refused = await client.post(f"/api/trash/{entry}/restore")
    assert refused.status_code == 404
    assert "is damaged, so they can't be restored" in refused.json()["detail"]["message"]


@windows
async def test_an_old_item_in_the_trash_with_a_file_open_waits_for_a_later_start(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    entry = (await client.delete(f"/api/persons/{pid}")).json()["entry"]
    folder = settings.data_dir / "trash" / entry
    tombstone = json.loads((folder / "tombstone.json").read_text(encoding="utf-8"))
    tombstone["deleted_at"] = (datetime.now().astimezone() - timedelta(days=40)).isoformat()
    (folder / "tombstone.json").write_text(json.dumps(tombstone), encoding="utf-8")

    with (folder / "files" / "biography.md").open("rb"):
        [tree] = await opened_again(settings, "/api/graph")
    assert tree.status_code == 200
    assert (folder / "tombstone.json").is_file()

    await opened_again(settings)
    assert not folder.exists()


@windows
@pytest.mark.parametrize("open_file", ["biography.md", "profile/original.png"])
async def test_someone_whose_file_is_open_goes_to_the_trash_whole_or_not_at_all(
    client: httpx.AsyncClient, settings: Settings, open_file: str
) -> None:
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    folder = settings.data_dir / "people" / pid
    before = held(folder)

    with (folder / open_file).open("rb"):
        refused = await client.delete(f"/api/persons/{pid}")

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "folder_in_use"
    assert "Siti binti Hassan" in refused.json()["detail"]["message"]
    assert held(folder) == before
    assert (await client.get("/api/trash")).json() == []
    # Closed, it goes, and comes back, with everything.
    entry = (await client.delete(f"/api/persons/{pid}")).json()["entry"]
    assert (await client.post(f"/api/trash/{entry}/restore")).status_code == 200
    assert held(folder) == before


@windows
@pytest.mark.parametrize("how", ["restore", "undo"])
async def test_someone_whose_file_is_open_comes_back_whole_or_not_at_all(
    client: httpx.AsyncClient, settings: Settings, how: str
) -> None:
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    before = held(settings.data_dir / "people" / pid)
    entry = (await client.delete(f"/api/persons/{pid}")).json()["entry"]
    back = f"/api/trash/{entry}/restore" if how == "restore" else "/api/history/undo"

    with (settings.data_dir / "trash" / entry / "files" / "biography.md").open("rb"):
        refused = await client.post(back)

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "folder_in_use"
    assert (await client.get(f"/api/persons/{pid}")).status_code == 404
    assert len((await client.get("/api/trash")).json()) == 1
    # Closed, the same again works: Undo was never cleared.
    assert (await client.post(back)).status_code == 200
    assert held(settings.data_dir / "people" / pid) == before
    assert (await client.get("/api/trash")).json() == []


class PowerCutError(BaseException):
    """Nothing after it runs."""


@pytest.mark.parametrize("way", ["to the Trash", "back"])
async def test_a_move_to_or_from_the_trash_cut_short_is_settled_at_the_next_start(
    client: httpx.AsyncClient,
    settings: Settings,
    ctx: Context,
    monkeypatch: pytest.MonkeyPatch,
    way: str,
) -> None:
    """The folder moves, then the tree is written: a power cut between left the photo and the
    story in the Trash of someone still in the tree, gone for good 30 days later."""
    half_way: Coroutine[Any, Any, object]
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    folder = settings.data_dir / "people" / pid
    before = held(folder)

    async def cut(*_: object) -> None:
        raise PowerCutError

    def nothing(*_: object) -> None:
        raise PowerCutError  # nor is anything put back

    if way == "back":
        entry = (await client.delete(f"/api/persons/{pid}")).json()["entry"]
        half_way = people_service.restore(ctx, entry)
    else:
        half_way = people_service.delete_person(ctx, UUID(pid))
    with monkeypatch.context() as patched:
        patched.setattr(people_service, "write", cut)
        patched.setattr(people_service, "take_out_of_trash", nothing)
        patched.setattr(people_service, "files_back_to_trash", nothing, raising=False)
        with pytest.raises(PowerCutError):
            await half_way

    [person, trash] = await opened_again(settings, f"/api/persons/{pid}", "/api/trash")

    if way == "back":  # still gone, and everything of theirs waits in the Trash
        assert person.status_code == 404
        [item] = trash.json()
        assert held(settings.data_dir / "trash" / item["entry"] / "files") == before
        assert not folder.exists()
    else:  # still here, with everything of theirs
        assert person.status_code == 200
        assert trash.json() == []
        assert held(folder) == before


async def test_someone_the_database_couldnt_take_out_keeps_everything_of_theirs(
    client: httpx.AsyncClient, settings: Settings, ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Put back at once, not at the next start: meanwhile they'd have no photo and no story."""
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    before = held(settings.data_dir / "people" / pid)

    async def refused(*_: object) -> None:
        raise ConnectionError

    monkeypatch.setattr(people_service, "write", refused)
    with pytest.raises(ConnectionError):
        await people_service.delete_person(ctx, UUID(pid))

    assert held(settings.data_dir / "people" / pid) == before
    assert files.list_trash(settings.data_dir) == []


async def test_an_old_trash_entry_of_someone_back_in_the_tree_is_left_alone(
    client: httpx.AsyncClient, settings: Settings, ctx: Context
) -> None:
    """On a relative's computer: they moved her to the Trash, the keeper said no, so she came
    back with the family, and the keeper has since taken her photo and story away. Nothing was
    cut short: her old files here would have come back, and gone to the keeper as new."""
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    entry = (await client.delete(f"/api/persons/{pid}")).json()["entry"]
    tombstone = files.read_trash_item(settings.data_dir, entry).tombstone
    await write(ctx, lambda tx: people_service.put_person_back(tx, tombstone))
    waiting = held(settings.data_dir / "trash" / entry / "files")

    [trash] = await opened_again(settings, "/api/trash")

    assert [item["entry"] for item in trash.json()] == [entry]
    assert held(settings.data_dir / "trash" / entry / "files") == waiting
    assert not (settings.data_dir / "people" / pid).exists()


async def test_no_move_is_left_marked_once_its_done(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    entry = (await client.delete(f"/api/persons/{pid}")).json()["entry"]
    assert files.moves_cut_short(settings.data_dir) == []

    assert (await client.post(f"/api/trash/{entry}/restore")).is_success
    assert files.moves_cut_short(settings.data_dir) == []


# --- Photos -------------------------------------------------------------------------------------


async def test_a_photo_made_ready_as_someone_goes_to_the_trash_leaves_nothing_behind(
    client: httpx.AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It takes a second to make a photo ready. Moved to the Trash meanwhile, they'd a new folder
    with only the photo in it, and bringing them back failed, their story left in the Trash."""
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    before = held(settings.data_dir / "people" / pid)
    ready, going = threading.Event(), threading.Event()
    process = photos.process_photo

    def slowly(*args: Any) -> Any:
        going.set()
        ready.wait(10)
        return process(*args)

    monkeypatch.setattr(photos_service, "process_photo", slowly)
    photo = {"file": ("photo.png", picture(), "image/png")}
    upload = asyncio.create_task(client.put(f"/api/persons/{pid}/photo", files=photo))
    await asyncio.to_thread(going.wait, 10)
    entry = (await client.delete(f"/api/persons/{pid}")).json()["entry"]
    ready.set()

    assert (await upload).status_code == 404
    assert not (settings.data_dir / "people" / pid).exists()
    assert (await client.post(f"/api/trash/{entry}/restore")).status_code == 200
    assert held(settings.data_dir / "people" / pid) == before


async def test_a_new_photo_that_doesnt_fit_on_the_disk_leaves_the_old_one_shown(
    client: httpx.AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    folder = settings.data_dir / "people" / pid
    before = held(folder)
    write = files.atomic_write

    def full(path: Path, data: bytes) -> None:
        if path.name == "display.webp":
            raise OSError(28, "No space left on device")
        write(path, data)

    photo = {"file": ("photo.png", picture(), "image/png")}
    with monkeypatch.context() as patched:
        patched.setattr(files, "atomic_write", full)
        answer = await client.put(f"/api/persons/{pid}/photo", files=photo)
    assert answer.status_code == 500
    assert "the disk is full" in answer.json()["detail"]["message"]

    assert held(folder) == before
    assert (await client.get(f"/api/persons/{pid}/photo/display")).status_code == 200


@windows
@pytest.mark.parametrize("how", ["changed", "taken off"])
@pytest.mark.parametrize("open_file", ["original.png", "crop.json", "display.webp"])
async def test_a_photo_with_a_file_open_is_changed_whole_or_not_at_all(
    client: httpx.AsyncClient, settings: Settings, open_file: str, how: str
) -> None:
    """The old one had gone to previous/ already when its picture, being shown, couldn't be
    deleted: they'd neither photo, and nothing in the app brings the old one back."""
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    folder = settings.data_dir / "people" / pid
    before = held(folder)
    photo = {"file": ("photo.png", picture(), "image/png")}

    with (folder / "profile" / open_file).open("rb"):
        if how == "changed":
            refused = await client.put(f"/api/persons/{pid}/photo", files=photo)
        else:
            refused = await client.delete(f"/api/persons/{pid}/photo")

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "folder_in_use"
    assert held(folder) == before
    assert (await client.put(f"/api/persons/{pid}/photo", files=photo)).status_code == 200


@windows
async def test_a_crop_with_the_photo_open_is_changed_whole_or_not_at_all(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    """The new crop was kept and the pictures made from it weren't, with a failure for an answer."""
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    profile = settings.data_dir / "people" / pid / "profile"
    before = {path.name: path.read_bytes() for path in profile.iterdir()}
    crop = {"x": 10, "y": 10, "width": 40, "height": 40}

    with (profile / "display.webp").open("rb"):
        refused = await client.put(f"/api/persons/{pid}/photo/crop", json=crop)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "folder_in_use"
    assert {path.name: path.read_bytes() for path in profile.iterdir()} == before

    assert (await client.put(f"/api/persons/{pid}/photo/crop", json=crop)).is_success
    assert json.loads((profile / "crop.json").read_bytes()) == crop


async def test_two_photos_for_one_person_go_in_one_after_the_other(
    client: httpx.AsyncClient,
    driver: AsyncDriver,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both were written in the one folder a new photo comes through."""
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    ctx = Context(driver, settings.neo4j_database, settings.data_dir)
    store, going_in, most = files.store_photo, list[int](), list[int]()

    def slowly(*args: Any) -> str | None:
        going_in.append(1)
        most.append(len(going_in))
        time.sleep(0.2)
        try:
            return store(*args)
        finally:
            going_in.pop()

    monkeypatch.setattr(files, "store_photo", slowly)
    await asyncio.gather(
        *(photos_service.upload_photo(ctx, UUID(pid), picture(), None) for _ in range(2))
    )

    assert most == [1, 1]
    assert (await client.get(f"/api/persons/{pid}/photo/display")).status_code == 200


async def test_a_photo_still_being_written_goes_to_no_backup_nor_relative(
    client: httpx.AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Beside the one shown until it was whole, a backup or a round in that second took it too,
    and one a crash left there went to every relative for good."""
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    people = settings.data_dir / "people"
    before = held(people)
    seen = []

    def cut(_: Path) -> None:
        seen.append(held(people))
        raise PowerCutError

    with monkeypatch.context() as patched:
        patched.setattr(files, "_free", cut)
        patched.setattr(shutil, "rmtree", lambda *_, **__: None)
        with pytest.raises(PowerCutError):
            files.store_photo(settings.data_dir, pid, picture(), process_photo(picture(), None))
    half = people / pid / "profile" / ".original.png.x1y2.tmp"
    half.write_bytes(b"half a photo")
    graph = {"schema_version": 1, "people": [], "links": [], "relationship_kinds": []}
    sent = family_entries(graph, settings.data_dir, "Contoh", lambda _: "blob", {})

    assert seen == [before]
    assert {name for name in sent if name.startswith("file/")} == {
        f"file/people/{name}" for name in before
    }
    [shown] = await opened_again(settings, f"/api/persons/{pid}/photo/display")
    assert shown.status_code == 200
    assert held(people) == before
    assert not list(settings.data_dir.glob(".coming*"))


# --- Backups ------------------------------------------------------------------------------------


async def test_a_backup_made_as_someone_is_added_hangs_together(
    client: httpx.AsyncClient, driver: AsyncDriver, settings: Settings
) -> None:
    """The people were read, then the links: someone added between the two was in a link and not
    among the people, and a restore refused the backup, months later perhaps."""
    tok = await create_person(client, "Ismail bin Ahmad")
    adding = True

    async def reading() -> list[str]:
        spoiled = []
        while adding:
            graph = await export_graph(driver, settings.neo4j_database)
            ids = {person["id"] for person in graph["people"]}
            spoiled += [
                link["properties"]["id"]
                for link in graph["links"]
                if not {link["source"], link["target"]} <= ids
            ]
        return spoiled

    readers = [asyncio.create_task(reading()) for _ in range(2)]
    for number in range(30):
        child = {"relation": "child", "person": {"full_name": f"Anak {number} binti Ismail"}}
        added = await client.post(f"/api/persons/{tok['id']}/relatives", json=child)
        assert added.status_code == 201
    adding = False

    assert [await reader for reader in readers] == [[], []]


# --- Restoring ----------------------------------------------------------------------------------


class _PowerCutError(BaseException):
    """The computer goes off here: nothing after it runs, tidying up included."""


@pytest.mark.parametrize("moment", ["folders half moved", "folders moved", "saved"])
async def test_a_restore_cut_short_is_settled_at_the_next_start(
    client: httpx.AsyncClient,
    settings: Settings,
    ctx: Context,
    monkeypatch: pytest.MonkeyPatch,
    moment: str,
) -> None:
    """The folders were the backup's and the tree wasn't, or the other way round: everyone added
    since had lost their photo and their story, with nothing said."""
    siti = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    backup = await create_backup(ctx.driver, ctx.database, ctx.data_dir, ctx.backups)
    hassan = await with_a_photo_and_a_story(client, "Hassan bin Ali")

    def cut(*_: object) -> None:
        raise _PowerCutError

    if moment == "folders half moved":
        moves: list[Path] = []

        def one_move(source: Path, target: Path) -> None:
            if len(moves) == 1:
                raise _PowerCutError
            moves.append(source)
            source.rename(target)

        monkeypatch.setattr(restoring, "moved", one_move, raising=False)
    elif moment == "folders moved":
        swap_in = restoring._swap_in

        def then_cut(*folders: Path) -> None:
            swap_in(*folders)
            raise _PowerCutError

        monkeypatch.setattr(restoring, "_swap_in", then_cut)
    else:
        monkeypatch.setattr(restoring, "_catch_up", cut)
    monkeypatch.setattr(restoring, "_remove", lambda _: None)
    monkeypatch.setattr(Path, "unlink", _unless(Path.unlink, ".restoring.json"))
    with pytest.raises(_PowerCutError):
        await restoring.restore_archive(ctx, backup.path)
    monkeypatch.undo()

    pages = [
        f"/api/persons/{pid}/{what}"
        for pid in (siti, hassan)
        for what in ("photo/display", "biography")
    ]
    answers = [page.status_code for page in await opened_again(settings, *pages)]

    assert answers == ([200, 200, 404, 404] if moment == "saved" else [200] * 4)
    assert not [path.name for path in ctx.data_dir.iterdir() if path.name.startswith(".re")]


@pytest.mark.parametrize("what", ["photo", "biography"])
async def test_a_photo_or_a_story_saved_as_a_backup_is_restored_isnt_lost(
    client: httpx.AsyncClient,
    ctx: Context,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:
    """Or as the family arrives from the family folder: it went into the folders on their way
    out, and was gone the next moment, though it had been said to be saved."""
    siti = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    backup = await create_backup(ctx.driver, ctx.database, ctx.data_dir, ctx.backups)
    replacing, loop, swap_in = asyncio.Event(), asyncio.get_running_loop(), restoring._swap_in

    def slowly(*folders: Path) -> object:
        loop.call_soon_threadsafe(replacing.set)
        time.sleep(1.5)
        return swap_in(*folders)

    monkeypatch.setattr(restoring, "_swap_in", slowly)
    restored = asyncio.create_task(restoring.restore_archive(ctx, backup.path))
    await replacing.wait()
    if what == "photo":
        photo = {"file": ("photo.png", picture("red"), "image/png")}
        saved = await client.put(f"/api/persons/{siti}/photo", files=photo)
    else:
        version = (await client.get(f"/api/persons/{siti}/biography")).json()["version"]
        story = {"story": "Told anew.", "sources": [], "base_version": version}
        saved = await client.put(f"/api/persons/{siti}/biography", json=story)
    await restored

    assert saved.status_code == 200
    if what == "photo":
        assert files.read_original(ctx.data_dir, UUID(siti)) == picture("red")
    else:
        now = (await client.get(f"/api/persons/{siti}/biography")).json()
        assert now["story"].strip() == "Told anew."


def _unless(work: Callable[..., None], name: str) -> Callable[..., None]:
    def unless(self: Path, **kwargs: Any) -> None:
        if self.name != name:
            work(self, **kwargs)

    return unless


async def test_a_backup_with_a_damaged_item_in_its_trash_still_lets_the_family_open(
    client: httpx.AsyncClient, settings: Settings, ctx: Context
) -> None:
    """Restored without a word, it was the next start that failed, and every one after."""
    siti = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    entry = (await client.delete(f"/api/persons/{siti}")).json()["entry"]
    tombstone = settings.data_dir / "trash" / entry / "tombstone.json"
    tombstone.write_text("{}", encoding="utf-8")
    await create_person(client, "Hassan bin Ali")
    backup = await create_backup(ctx.driver, ctx.database, ctx.data_dir, ctx.backups)

    restored = await client.post(f"/api/backups/{backup.path.name}/restore")
    [graph, trash] = await opened_again(settings, "/api/graph", "/api/trash")

    assert restored.is_success
    assert len(graph.json()["people"]) == 1
    assert [(each["entry"], each["damaged"]) for each in trash.json()] == [(entry, True)]
    assert tombstone.exists()  # kept, for whoever can mend it


async def test_a_restore_whose_migrations_fail_isnt_half_put_back(
    client: httpx.AsyncClient, ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The database was the backup's already: putting only the folders back mixed the two."""
    siti = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    backup = await create_backup(ctx.driver, ctx.database, ctx.data_dir, ctx.backups)
    assert (await client.delete(f"/api/persons/{siti}")).is_success

    async def failed(*_: object) -> None:
        raise RuntimeError("a migration failed")

    monkeypatch.setattr(restoring, "_catch_up", failed)
    with pytest.raises(RuntimeError):
        await restoring.restore_archive(ctx, backup.path)

    assert (await client.get(f"/api/persons/{siti}/photo/display")).status_code == 200
    assert (await client.get(f"/api/persons/{siti}")).status_code == 200


async def test_a_restore_the_database_refuses_puts_the_folders_back_too(
    client: httpx.AsyncClient, ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At once: the family as it was, with the backup's photos and stories, would go on so."""
    backup = await create_backup(ctx.driver, ctx.database, ctx.data_dir, ctx.backups)
    siti = await with_a_photo_and_a_story(client, "Siti binti Hassan")
    before = held(ctx.data_dir / "people")

    async def refused(*_: object) -> None:
        raise ConnectionError

    monkeypatch.setattr(restoring, "_replace_graph", refused)
    with pytest.raises(ConnectionError):
        await restoring.restore_archive(ctx, backup.path)

    assert held(ctx.data_dir / "people") == before
    assert (await client.get(f"/api/persons/{siti}/photo/display")).status_code == 200
    assert not [path.name for path in ctx.data_dir.iterdir() if path.name.startswith(".re")]


async def test_a_backup_there_is_no_room_to_unpack_says_so(
    client: httpx.AsyncClient, ctx: Context, monkeypatch: pytest.MonkeyPatch
) -> None:
    await create_person(client, "Siti binti Hassan")
    backup = await create_backup(ctx.driver, ctx.database, ctx.data_dir, ctx.backups)

    def full(*_: object) -> bytes:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(restoring, "_copy_checked", full)
    with pytest.raises(restoring.ArchiveError, match="enough room"):
        await restoring.restore_archive(ctx, backup.path)


# --- What only explains a folder ----------------------------------------------------------------


async def test_a_change_thats_saved_never_says_it_failed(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a full disk, or with their person.json open elsewhere, someone was added and the
    answer said not: added again, they were there twice, and Undo knew of neither."""

    def full(*_: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(snapshots, "write_snapshot", full)
    answer = await client.post("/api/persons", json={"full_name": "Siti binti Hassan"})

    assert answer.status_code == 201
    assert (await client.get("/api/history")).json()["undo"]["label"] == "Add Siti binti Hassan"


TROUBLES = pytest.mark.parametrize(
    ("trouble", "why"),
    [
        (OSError(28, "No space left on device"), "the disk is full"),
        (OSError(13, "Access is denied", "C:/family"), "didn't let AncesTree use a file"),
    ],
    ids=["full", "refused"],
)


async def test_a_journal_in_use_keeps_nothing_else_waiting(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Who changed someone is noted once it's done, and waits for a program that has the note
    open: everything else in the app stood still meanwhile."""
    ali = await create_person(client, "Ali bin Abu")
    asked, answered, went_on = threading.Event(), threading.Event(), list[bool]()

    def in_use(*_: Any) -> None:
        asked.set()
        went_on.append(answered.wait(3))

    monkeypatch.setattr(journal, "add_change", in_use)
    change = asyncio.create_task(client.patch(f"/api/persons/{ali['id']}", json={"gender": "male"}))
    await asyncio.to_thread(asked.wait, 10)
    assert (await client.get("/api/history")).status_code == 200
    answered.set()
    assert (await change).status_code == 200
    assert went_on == [True]


@TROUBLES
async def test_a_computers_own_trouble_is_said_in_words(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, trouble: OSError, why: str
) -> None:
    """A story saved on a full disk said only that something went wrong in AncesTree's engine."""
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")

    def fails(*args: Any) -> None:
        raise trouble

    monkeypatch.setattr(os, "fsync", fails)
    photo = {"file": ("photo.png", picture(), "image/png")}
    said = await client.post(f"/api/persons/{pid}/media", files=photo)
    assert said.status_code == 500  # so it can be tried again
    assert why in said.json()["detail"]["message"]
    assert "C:" not in said.text


@TROUBLES
async def test_a_backup_that_fails_never_blames_the_folder_its_kept_in(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, trouble: OSError, why: str
) -> None:
    """On a full disk, or with one of the family's photos in use, Back up now said that its
    folder couldn't be reached, and asked whether its disk was connected."""

    def fails(*args: Any) -> None:
        raise trouble

    monkeypatch.setattr(backup, "_write", fails)
    said = await client.post("/api/exports", json={"format": "archive"})
    assert said.status_code == 409
    assert why in said.json()["detail"]["message"]
    assert "connected" not in said.text


async def test_files_marked_read_only_change_and_go_as_any_others(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    """A family copied back from a disc, every file marked read-only, as Windows leaves them:
    renamed they may be, but not deleted. A new photo stopped half-way, the old one gone and the
    new one not there; a story stayed; and one put back from the Trash was still listed in it."""
    pid = await with_a_photo_and_a_story(client, "Siti binti Hassan")

    def marked() -> None:
        for root in (settings.data_dir / "people", settings.data_dir / "trash"):
            for path in root.rglob("*"):
                if path.is_file():
                    path.chmod(0o444)

    marked()
    photo = {"file": ("photo.png", picture(), "image/png")}
    changed = await client.put(f"/api/persons/{pid}/photo", files=photo)
    assert changed.status_code == 200, changed.text
    assert not list(settings.data_dir.glob(".coming-*"))
    assert (await client.get(f"/api/persons/{pid}/photo/display")).status_code == 200

    marked()
    entry = (await client.delete(f"/api/persons/{pid}")).json()["entry"]
    marked()
    back = await client.post(f"/api/trash/{entry}/restore")
    assert back.status_code == 200, back.text
    assert (await client.get("/api/trash")).json() == []
    assert not (settings.data_dir / "trash" / entry).exists()

    marked()
    assert (await client.delete(f"/api/persons/{pid}/photo")).status_code in (200, 204)
    marked()
    version = (await client.get(f"/api/persons/{pid}/biography")).json()["version"]
    empty = {"story": "", "sources": [], "base_version": version}
    told = await client.put(f"/api/persons/{pid}/biography", json=empty)
    assert told.status_code == 200, told.text
    assert not (settings.data_dir / "people" / pid / "biography.md").exists()
