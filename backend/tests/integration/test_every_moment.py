"""The power goes at each moment of a change: every file written, renamed, removed, every folder
made. Started again, the family is wholly as it was before, or wholly as it was to be, with
nothing left over. Names are the fictional family's."""

import asyncio
import io
import json
import os
import re
import shutil
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest
from neo4j import AsyncDriver
from neo4j.exceptions import ServiceUnavailable
from PIL import Image

from ancestree.config import Settings
from ancestree.exchange import restore as restoring
from ancestree.exchange.backup import create_backup
from ancestree.repo.export import export_graph
from ancestree.services import people as people_service
from ancestree.services import photos as photos_service
from ancestree.services.context import Context, write
from ancestree.storage import files
from tests.integration.test_crashes_and_locks import opened_again, with_a_photo_and_a_story

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class PowerCutError(BaseException):
    """Nothing after it is written, tidying up included."""


_RANDOM = re.compile(r"\.[a-z0-9_]{8}\.tmp|\d{4}-[\dT-]+")


class _Moments:
    """Every change made under a folder, counted; from the `cut`th on, none is made."""

    def __init__(self) -> None:
        self.root = ""
        self.cut = 0
        self.seen: list[str] = []

    def hear(self, event: str, args: tuple[Any, ...]) -> None:
        if not self.root:
            return
        if event == "open":
            writing = os.O_WRONLY | os.O_RDWR | os.O_CREAT
            if not (isinstance(args[2], int) and args[2] & writing):
                return
        elif event not in ("os.rename", "os.remove", "os.mkdir", "os.rmdir"):
            return
        if not str(args[0]).startswith(self.root):
            return
        top, *rest = Path(str(args[0])).relative_to(self.root).parts or ("",)
        # A restore unpacks and clears each file alike: one of a kind is enough.
        name = f"{top[:9]}..." if top.startswith(".re") else "/".join([top, *rest[1:]])
        self.seen.append(f"{event} {_RANDOM.sub('*', name)}")
        if len(self.seen) > self.cut:
            raise PowerCutError(self.seen[-1])

    def watch(self, folder: Path, cut: int) -> None:
        self.root, self.cut, self.seen = str(folder), cut, []

    def stop(self) -> list[str]:
        self.root = ""
        return self.seen


_moments = _Moments()
sys.addaudithook(_moments.hear)  # one can't be taken away: it hears nothing but while watching


def picture(colour: str) -> bytes:
    made = io.BytesIO()
    Image.new("RGB", (40, 40), colour).save(made, "PNG")
    return made.getvalue()


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(files, "_WAITS", (0.0,))


@pytest.fixture(autouse=True)
def an_hour_since_the_folders_began_to_move(monkeypatch: pytest.MonkeyPatch) -> None:
    """A large family on a slow disk. Whatever a restore writes from then on is newer than its
    note of it, and is never taken for what the family saved since."""

    def then_an_hour(path: Path, value: object) -> None:
        files.write_json(path, value)
        before = time.time() - 60 * 60
        for file in path.parent.rglob("*"):
            os.utime(file, (before, before))

    monkeypatch.setattr(restoring, "write_json", then_an_hour)


class Family:
    """Siti in a backup, Hassan added since; and everything as it is now, to begin again from."""

    def __init__(self, ctx: Context, settings: Settings, kept: Path) -> None:
        self.ctx, self.settings, self.kept = ctx, settings, kept
        self.graph: dict[str, Any] = {}

    async def keep(self) -> None:
        graph = await export_graph(self.ctx.driver, self.ctx.database)
        self.graph = json.loads(json.dumps(graph, default=lambda when: when.iso_format()))
        shutil.copytree(self.ctx.data_dir, self.kept)

    async def again(self) -> None:
        shutil.rmtree(self.ctx.data_dir)
        shutil.copytree(self.kept, self.ctx.data_dir)
        await write(self.ctx, lambda tx: restoring._replace_graph(tx, self.graph))

    async def now(self) -> tuple[object, object, object]:
        """Who's in the tree, with a photo or not; their files, but for the photos kept from
        before; and the Trash. person.json and the journal only tell of the rest."""
        graph = await export_graph(self.ctx.driver, self.ctx.database)
        people = {person["id"]: person.get("has_photo") for person in graph["people"]}

        def held(folder: str) -> dict[tuple[str, ...], bytes]:
            root = self.ctx.data_dir / folder
            return {
                (path.relative_to(root).parts[0][-36:], *path.relative_to(root).parts[1:]): (
                    path.read_bytes() if path.name != "tombstone.json" else b""
                )
                for path in root.rglob("*")
                if path.is_file()
                and path.parent.name != "previous"
                and path.name not in ("person.json", "journal.json")
                and not path.name.startswith(".")
            }

        return people, held("people"), held("trash")

    def left_over(self) -> list[str]:
        return [path.name for path in self.ctx.data_dir.iterdir() if path.name.startswith(".")]


@pytest.fixture
async def family(
    client: httpx.AsyncClient, driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> Family:
    backups = tmp_path / "backups"
    ctx = Context(driver, settings.neo4j_database, settings.data_dir, backups)
    await with_a_photo_and_a_story(client, "Siti binti Hassan")
    await create_backup(ctx.driver, ctx.database, ctx.data_dir, backups)
    return Family(ctx, settings, tmp_path / "kept")


def changes(family: Family, hassan: str, entry: str) -> dict[str, Callable[[], Awaitable[object]]]:
    ctx = family.ctx
    [backup] = ctx.backups.glob("*.zip")
    new = picture("red")
    return {
        "a backup restored": lambda: restoring.restore_archive(ctx, backup, backup_first=False),
        "moved to the Trash": lambda: people_service.delete_person(ctx, UUID(hassan)),
        "back from the Trash": lambda: people_service.restore(ctx, entry),
        "a new photo": lambda: photos_service.upload_photo(ctx, UUID(hassan), new, None),
    }


@pytest.mark.parametrize(
    "what", ["a backup restored", "moved to the Trash", "back from the Trash", "a new photo"]
)
async def test_a_change_stopped_at_any_moment_is_all_done_or_not_at_all(
    client: httpx.AsyncClient, family: Family, what: str
) -> None:
    hassan, entry = await with_a_photo_and_a_story(client, "Hassan bin Ali"), ""
    if what == "back from the Trash":
        entry = (await client.delete(f"/api/persons/{hassan}")).json()["entry"]
    change = changes(family, hassan, entry)[what]
    await family.keep()
    before = await family.now()
    _moments.watch(family.ctx.data_dir, 10**6)
    await change()
    moments = _moments.stop()
    after = await family.now()
    assert after != before

    seen: set[str] = set()
    spoiled = []
    for cut, moment in enumerate(moments):
        if moment in seen:
            continue
        seen.add(moment)
        await family.again()
        await stopped(family, change, cut)
        await opened_again(family.settings)
        if await family.now() not in (before, after) or family.left_over():
            spoiled.append((cut, moment, family.left_over()))
    assert spoiled == []


async def stopped(family: Family, change: Callable[[], Awaitable[object]], cut: int) -> None:
    _moments.watch(family.ctx.data_dir, cut)
    try:
        await change()
    except PowerCutError:
        pass
    finally:
        _moments.stop()


@pytest.mark.parametrize("saved", [False, True], ids=["put back", "finished"])
async def test_settling_a_restore_stopped_at_any_moment_is_settled_at_the_start_after(
    client: httpx.AsyncClient, family: Family, saved: bool
) -> None:
    """The power goes again as the app starts, before it's put right."""
    restore = changes(family, await with_a_photo_and_a_story(client, "Hassan bin Ali"), "")[
        "a backup restored"
    ]
    await family.keep()
    before = await family.now()
    _moments.watch(family.ctx.data_dir, 10**6)
    await restore()
    moments = _moments.stop()
    after = await family.now()
    # As the last folder moves; or as what was there before begins to be cleared away.
    half_way = (
        next(at for at, moment in enumerate(moments) if moment == "os.remove .replaced...")
        if saved
        else max(at for at, moment in enumerate(moments) if moment.startswith("os.rename"))
    )

    async def settle() -> None:
        await restoring.settle_restore(family.ctx)

    spoiled = []
    for cut in range(40):
        await family.again()
        await stopped(family, restore, half_way)
        _moments.watch(family.ctx.data_dir, cut)
        try:
            await settle()
            break  # nothing was left to stop
        except PowerCutError:
            pass
        finally:
            moment = _moments.stop()[-1:]
        await opened_again(family.settings)
        if await family.now() != (after if saved else before) or family.left_over():
            spoiled.append((cut, moment, family.left_over()))
    assert spoiled == []
    assert cut > 2


async def test_a_restore_stopped_as_the_app_closes_is_settled_at_the_next_start(
    client: httpx.AsyncClient, family: Family, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A relative's computer closed just as the family arrives gives its last round up while the
    folders move, on a thread that goes on: its tree was the old family's, its folders the new
    one's, half of them deleted, and nothing said so."""
    await with_a_photo_and_a_story(client, "Hassan bin Ali")
    before = await family.now()
    [backup] = family.ctx.backups.glob("*.zip")
    restoring_now = asyncio.create_task(restoring.restore_archive(family.ctx, backup))
    loop, swap_in, done = asyncio.get_running_loop(), restoring._swap_in, threading.Event()

    def then_closed(*folders: Path) -> object:
        moved = swap_in(*folders)
        loop.call_soon_threadsafe(restoring_now.cancel)
        time.sleep(0.2)
        done.set()
        return moved

    monkeypatch.setattr(restoring, "_swap_in", then_closed)
    with pytest.raises(asyncio.CancelledError):
        await restoring_now
    await asyncio.to_thread(done.wait, 20)
    monkeypatch.undo()

    await opened_again(family.settings)

    assert await family.now() == before
    assert family.left_over() == []


async def test_a_restore_saved_whose_answer_is_lost_is_done_all_the_same(
    client: httpx.AsyncClient, family: Family, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The database saved the backup's family and the connection broke before it said so: the
    folders were put back as they were, under the new family's tree."""
    hassan = await with_a_photo_and_a_story(client, "Hassan bin Ali")
    restore = changes(family, hassan, "")["a backup restored"]
    await family.keep()
    await restore()
    after = await family.now()
    await family.again()

    async def then_lost(ctx: Context, work: Callable[[Any], Awaitable[object]]) -> object:
        await write(ctx, work)
        raise ServiceUnavailable("connection lost")

    monkeypatch.setattr(restoring, "write", then_lost)
    await restore()

    assert await family.now() == after
    assert family.left_over() == []
