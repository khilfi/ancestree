"""Several computers changing one family in any order: writing, giving photos, taking
people out, going offline, keeping in step, and stopping half-way through a round. Once
everyone's back, they all hold the same family; nothing anyone wrote is gone without a word;
and, with nothing touched since, no computer has anything to send. The keeper's computer has a
real database; relatives' stand in for theirs. The made-up family.

Each order is the same every time. `ANCESTREE_ORDERS=100:40` tries the forty from the 100th."""

from __future__ import annotations

import io
import json
import os
import random
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from neo4j import AsyncDriver
from PIL import Image

from ancestree.config import Settings
from ancestree.domain.familyfolder import (
    Admit,
    BringIn,
    Invite,
    JoinFamily,
    StartFamily,
    TurnDown,
)
from ancestree.familyfolder.computers import Computer, Keeper
from ancestree.familyfolder.google import Client, OfflineError, Session, Tokens
from ancestree.media.photos import process_photo
from ancestree.migrations.runner import apply_migrations
from ancestree.repo.export import export_graph
from ancestree.seed.loader import load_seed
from ancestree.services import people, photos
from ancestree.services.context import Context, NotFoundError, RuleError
from ancestree.services.familyfolder import FamilyFolder
from ancestree.services.history import History
from ancestree.storage import files
from tests.fake_drive import Cloud, FakeDrive
from tests.unit.test_familyfolder_service import KEEPER, Family

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

FIRST, ORDERS = (int(part) for part in os.environ.get("ANCESTREE_ORDERS", "0:4").split(":"))
STEPS = 45
DETAILS = ("nickname", "occupation", "notes")
ROLES = (("trusted",), ("trusted", "contributor"), ("contributor",), ("trusted", "trusted"))
CLIENT = Client("made-up-client", "made-up-secret")
Graph = dict[str, Any]


class StoppedError(BaseException):
    """The app ended just here."""


class Relatives(Family):
    """A relative's family, replaced whole by a restore: the files of anyone gone go too."""

    async def restore(
        self,
        archive: Path,
        backup_first: bool,
        still: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        if still is None or await still():
            shutil.rmtree(self.data_dir / "people", ignore_errors=True)
        await super().restore(archive, backup_first)


@dataclass
class Written:
    """Something someone wrote: whose computer, about whom, and what was there before."""

    words: str
    by: str
    person: str
    name: str
    detail: str
    before: str
    came: bool = False  # the keeper has had it, whatever became of it since


class Computers:
    """The keeper's computer and its relatives', and all that was done on them, in order."""

    def __init__(self, driver: AsyncDriver, settings: Settings, folder: Path, order: int) -> None:
        self.driver, self.database, self.folder = driver, settings.neo4j_database, folder
        self.ctx = Context(driver, settings.neo4j_database, settings.data_dir)
        self.random = random.Random(order)  # noqa: S311 - an order of doing things, no secret
        self.cloud = Cloud()
        self.roles = {f"relative-{n}": role for n, role in enumerate(ROLES[order % len(ROLES)])}
        self.families = {who: Relatives(folder / who) for who in self.roles}
        self.on: dict[str, FamilyFolder] = {}
        self.offline: set[str] = set()
        self.stops_in: int | None = None  # this many calls to Drive, or files, from now
        self.written: list[Written] = []
        self.taken_out: dict[str, set[str]] = {}  # whom, and on whose computer
        self.heard: dict[str, list[str]] = {who: [] for who in self.roles}
        self.done: list[str] = []

    # One computer

    def tick(self) -> None:
        if self.stops_in is not None:
            self.stops_in -= 1
            if self.stops_in < 0:
                self.stops_in = None
                raise StoppedError

    def start(self, who: str) -> FamilyFolder:
        """The app started on someone's computer, for the first time or again."""
        computers = self

        class Drive(FakeDrive):
            def _touch(self, call: str) -> None:
                if who in computers.offline:
                    raise OfflineError("no internet")
                computers.tick()
                super()._touch(call)

        def drive(session: Session) -> Drive:  # always the stand-in, never Google's
            return Drive(self.cloud, session.email)

        if who == "keeper":
            folder = FamilyFolder(self.ctx, client=CLIENT, drive=drive, history=History())
            folder._signed_in(CLIENT, Tokens("r", KEEPER))
        else:
            family = self.families[who]
            folder = FamilyFolder(
                Context(None, "neo4j", family.data_dir),  # type: ignore[arg-type]
                client=CLIENT,
                drive=drive,
                graph=family.export,
                restore=family.restore,
            )
            folder._signed_in(CLIENT, Tokens("r", f"{who}@example.com"))
        folder._make_mirror()
        self.on[who] = folder
        return folder

    async def everyone_joins(self) -> None:
        keeper = self.start("keeper")
        await keeper.start(StartFamily(family="Keluarga Contoh", computer="Keeper's PC"))
        keeper.recovery_seen()
        for who, role in self.roles.items():
            await keeper.invite(Invite(email=f"{who}@example.com"))
            relative = self.start(who)
            [shared] = await relative.shared()
            await relative.join(JoinFamily(folder=shared.id, computer=who))
            await keeper.sync()
            [asking] = (await keeper.status()).asking
            await keeper.admit(Admit(device=asking.device, role=role))  # type: ignore[arg-type]
            await relative.sync()

    def data_dir(self, who: str) -> Path:
        return self.ctx.data_dir if who == "keeper" else self.families[who].data_dir

    async def graph(self, who: str) -> Graph:
        if who != "keeper":
            return self.families[who].graph
        found: Graph = json.loads(
            json.dumps(await export_graph(self.driver, self.database), default=str)
        )
        return found

    async def named(self, who: str) -> dict[str, Graph]:
        people = (await self.graph(who))["people"]
        return {person["id"]: person for person in people if not person.get("placeholder")}

    def said(self, who: str, pid: str, person: Graph, detail: str) -> str:
        """What a computer has of a detail of someone, or of their story."""
        if detail != "story":
            return str(person.get(detail) or "")
        story = self.data_dir(who) / "people" / pid / "biography.md"
        return story.read_text(encoding="utf-8") if story.is_file() else ""

    # What's done on it

    async def write(self, who: str) -> None:
        everyone = await self.named(who)
        pid = self.random.choice(sorted(everyone)[:4])
        person, words = everyone[pid], f"{len(self.done)} by {who}"
        if self.random.random() < 0.15:
            await self.photo(who, pid, person)
            return
        detail = self.random.choice([*DETAILS, "story"])
        before = self.said(who, pid, person, detail)
        if detail == "story":
            story = self.data_dir(who) / "people" / pid / "biography.md"
            story.parent.mkdir(parents=True, exist_ok=True)
            story.write_bytes(f"{before}\n{words}\n".lstrip().encode())
        elif who == "keeper":
            await self.driver.execute_query(
                "MATCH (p:Person {id: $id}) SET p += $props, p.updated_at = datetime()",
                id=pid,
                props={detail: words},
                database_=self.database,
            )
        else:
            person[detail] = words
        self.written.append(Written(words, who, pid, person["full_name"], detail, before))
        self.done.append(f"{who} writes {words!r} in the {detail} of {person['full_name']}")

    async def photo(self, who: str, pid: str, person: Graph) -> None:
        buffer = io.BytesIO()
        Image.new("RGB", (64, 48), (len(self.done) * 7 % 256, 90, 90)).save(buffer, "JPEG")
        data = buffer.getvalue()
        if who == "keeper":
            await photos.upload_photo(self.ctx, UUID(pid), data, None)
        else:
            files.store_photo(self.data_dir(who), pid, data, process_photo(data))
            person["has_photo"] = True
            person["photo_version"] = int(person.get("photo_version") or 0) + 1
        self.done.append(f"{who} gives {person['full_name']} a photo")

    async def take_out(self, who: str) -> None:
        everyone = await self.named(who)
        if len(everyone) < 6:
            return
        pid = self.random.choice(sorted(everyone)[:4])
        self.taken_out.setdefault(pid, set()).add(who)
        self.done.append(f"{who} takes out {everyone[pid]['full_name']}")
        if who == "keeper":
            await people.delete_person(self.ctx, UUID(pid))
            return
        graph = self.families[who].graph
        graph["people"] = [person for person in graph["people"] if person["id"] != pid]
        graph["links"] = [
            link for link in graph["links"] if pid not in (link["source"], link["target"])
        ]
        shutil.rmtree(self.data_dir(who) / "people" / pid, ignore_errors=True)

    async def sync(self, who: str, stops_in: int | None = None) -> None:
        folder, self.stops_in = self.on[who], stops_in
        try:
            await folder.sync()
            self.done.append(f"{who} keeps in step: {folder.problem or 'all well'}")
        except StoppedError:
            self.done.append(f"{who}'s app ends half-way through a round")
            folder = self.start(who)
        finally:
            self.stops_in = None
        if who == "keeper":
            await self.arrived()
            return
        answers = (await folder.status()).answers
        self.heard[who] += [folder.problem, *(word for a in answers for word in a.left_out)]
        folder.answers_seen()

    async def arrived(self) -> None:
        everyone = await self.named("keeper")
        for item in self.written:
            person = everyone.get(item.person)
            if person is not None:
                has = self.said("keeper", item.person, person, item.detail)
                item.came = item.came or item.words in has

    async def review(self, turned_down: float) -> None:
        """The keeper looks at what waits: brings in what's ticked, or turns it all down."""
        keeper = self.on["keeper"]
        if "keeper" in self.offline:
            return
        for waiting in (await keeper.status()).changes:
            takes = self.random.random() >= turned_down
            self.done.append(f"the keeper {'takes' if takes else 'turns down'} {waiting.name}'s")
            try:
                if takes:
                    await keeper.bring_in(waiting.device, BringIn(proposal=waiting.proposal))
                    continue
            except NotFoundError, RuleError:
                pass  # nothing of it ticked, say
            await keeper.turn_down(waiting.device, TurnDown(proposal=waiting.proposal))
        await self.arrived()

    async def anything(self) -> None:
        who, chance = self.random.choice(["keeper", *self.roles]), self.random.random()
        if chance < 0.38:
            await self.write(who)
        elif chance < 0.41:
            await self.take_out(who)
        elif chance < 0.80:
            await self.sync(who)
        elif chance < 0.88:
            await self.sync(who, stops_in=self.random.randint(0, 30))
        elif chance < 0.94:
            self.offline ^= {who}
        else:
            await self.review(turned_down=0.3)

    async def everyone_back(self) -> None:
        self.offline.clear()
        for _ in range(6):
            for who in [*self.roles, "keeper"]:
                await self.sync(who)
            await self.review(turned_down=0)
        for who in self.roles:
            await self.sync(who)

    # What must hold

    async def apart(self) -> list[str]:
        """Where a relative's family isn't the keeper's."""
        found: list[str] = []
        here_only = {"layout_x", "layout_y", "updated_at", "created_at"}

        def as_kept(graph: Graph) -> tuple[Graph, Graph]:
            return (
                {
                    person["id"]: {
                        name: value
                        for name, value in person.items()
                        if name not in here_only and value is not None
                    }
                    for person in graph["people"]
                },
                {
                    link["properties"]["id"]: (link["type"], link["source"], link["target"])
                    for link in graph["links"]
                },
            )

        def pictures(who: str) -> dict[str, bytes]:
            root = self.data_dir(who) / "people"
            return {
                path.relative_to(root).as_posix(): path.read_bytes()
                for path in root.rglob("*")
                if path.is_file() and path.suffix in (".md", ".webp", ".jpg")
            }

        keepers, kept = as_kept(await self.graph("keeper")), pictures("keeper")
        for who in self.roles:
            if as_kept(await self.graph(who)) != keepers:
                found.append(f"{who} has another family than the keeper")
            if pictures(who) != kept:
                found.append(f"{who} has other stories or photos than the keeper")
        return found

    async def lost(self) -> list[str]:
        """What someone wrote that's gone, with nobody told, and nobody writing over it."""
        found: list[str] = []
        everyone = await self.named("keeper")
        for item in self.written:
            told = item.by != "keeper" and any(item.name in word for word in self.heard[item.by])
            person = everyone.get(item.person)
            if person is None:
                by_whom = self.taken_out.get(item.person, set())
                if not (told or item.came or item.by == "keeper" or item.by in by_whom):
                    found.append(f"{item.words!r}, about {item.name}, taken out since")
                continue
            now = self.said("keeper", item.person, person, item.detail)
            if item.words in now or told or self.written_over(item, now):
                continue
            found.append(f"{item.words!r}, in the {item.detail} of {item.name}: {now!r} is there")
        return found

    def written_over(self, item: Written, now: str) -> bool:
        """Whether what's there now was written by someone who had `item` before them."""
        over = {item.words}
        for later in self.written:
            same = (later.person, later.detail) == (item.person, item.detail)
            if same and later.before in over:
                over.add(later.words)
        return now in over


@pytest.mark.parametrize("order", range(FIRST, FIRST + ORDERS))
async def test_everyone_ends_with_the_same_family_and_nothing_goes_without_a_word(
    driver: AsyncDriver,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    order: int,
) -> None:
    await apply_migrations(driver, settings.neo4j_database)
    await load_seed(driver, settings.neo4j_database)
    computers = Computers(driver, settings, tmp_path, order)
    write = Computer._write

    def stoppable(self: Computer, relative: str, blob: bytes) -> None:
        computers.tick()
        write(self, relative, blob)
        computers.tick()

    monkeypatch.setattr(Computer, "_write", stoppable)
    await computers.everyone_joins()
    for _ in range(STEPS):
        await computers.anything()
    await computers.everyone_back()

    done = "\n".join(computers.done)
    keeper = computers.on["keeper"]
    assert isinstance(keeper.computer, Keeper), done
    assert not (await keeper.status()).replaced, done
    assert await computers.apart() == [], done
    assert await computers.lost() == [], done

    # Nothing touched since: nothing to send, on any computer.
    def sent() -> dict[str, tuple[int, int]]:
        return {
            who: (folder.computer.sent, folder.pending)
            for who, folder in computers.on.items()
            if folder.computer is not None
        }

    before = sent()
    for who in ["keeper", *computers.roles, "keeper", *computers.roles]:
        await computers.sync(who)
    assert sent() == before, done
    assert {pending for _, pending in before.values()} == {0}, done
