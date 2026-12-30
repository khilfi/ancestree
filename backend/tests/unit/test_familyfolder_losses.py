"""The family's computers losing things, in any order: someone's folder, a photo, a story, the
settings or the database; what a computer keeps for the family folder, gone or all zeroes; files
gone from Google Drive; a clock put back a day. And that in the middle of the family's big
moments, any of which the app may end half-way through: the family handed over, the keeper back
with the recovery code, a role changed, the family folder made again. Everyone does what they're
then asked to. In the end there's one keeper, whose family is on every computer it let in; nobody
and nothing is gone from everyone that nobody took out; and whatever of someone's own couldn't be
kept was said to them, and is in a backup. Every database stands aside, and so does Google Drive.
Names are the fictional family's.

A few orders are tried, always the same: each does the same things every time, though which of the
family folder's files goes can differ, as their names are made up anew. `ANCESTREE_LOSSES=100:40`
tries the forty from the 100th instead."""

from __future__ import annotations

import contextlib
import io
import json
import os
import random
import shutil
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zipfile import ZipFile

import pytest
from PIL import Image

from ancestree.domain.familyfolder import (
    Admit,
    BringIn,
    ChangeRole,
    FolderChanges,
    Invite,
    JoinFamily,
    OfferFamily,
    Recover,
    TurnDown,
)
from ancestree.exchange.restore import ChangedMeanwhileError
from ancestree.exchange.returned import webp_bytes
from ancestree.familyfolder import computers as computers_module
from ancestree.familyfolder import mirror as mirror_module
from ancestree.importing.returned import (
    AddPerson,
    Photo,
    Remove,
    SetDetail,
    Story,
    TreeNow,
    Unlink,
    Words,
)
from ancestree.media.photos import process_photo
from ancestree.services import familyfolder as service
from ancestree.services import returns
from ancestree.services.context import Context, NotFoundError, RuleError
from ancestree.services.familyfolder import (
    ARRIVING,
    CHANGING,
    IN_USE,
    UNFINISHED,
    FamilyFolder,
)
from ancestree.storage import files
from tests.unit.test_familyfolder_service import (
    ALI,
    HASSAN,
    OUR_PROJECT,
    SITI,
    Family,
    device_of,
    someone,
)
from tests.unit.test_familyfolder_stopped import EndedError, Everyone, Stops, stops

__all__ = ["stops"]  # the fixture

pytestmark = pytest.mark.anyio

# The most different things are lost in the first; each of the others found something to put right.
CHOSEN = (5, 6, 120, 146, 213)
STEPS = 45
MARYAM = "00000000-0000-4000-8000-000000000004"
YUSOF = "00000000-0000-4000-8000-000000000005"
PEOPLE = (HASSAN, SITI, ALI, MARYAM, YUSOF)
DETAILS = ("nickname", "occupation", "notes")
TITLES = ["long", "ngah", "su"]
Graph = dict[str, Any]


class Clock:
    """Everyone's clock: a minute on with each thing done, and each computer's own as far out as
    it was put."""

    def __init__(self) -> None:
        self.on, self.out = timedelta(0), timedelta(0)

    def now(self, tz: tzinfo | None = None) -> datetime:
        return datetime.now(tz) + self.on + self.out


class Database(Family):
    """One computer's family, replaced whole by a restore, as the app's is; what was in each
    backup made just before; and when its database was made, if no backup came into it since."""

    def __init__(self, data_dir: Path, graph: Graph | None = None) -> None:
        super().__init__(data_dir, graph)
        self.made: datetime | None = None
        self.backups: list[str] = []
        self.stops: Stops | None = None

    def words(self) -> str:
        """All that's written here: everyone's details, and their stories."""
        stories = sorted((self.data_dir / "people").glob("*/biography.md"))
        told = [story.read_bytes().decode(errors="replace") for story in stories]
        return "\n".join([json.dumps(self.graph), *told])

    async def restore(
        self,
        archive: Path,
        backup_first: bool,
        still: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        if still is not None and not await still():
            raise ChangedMeanwhileError("Something here changed meanwhile")
        if backup_first:
            self.backups.append(self.words())
        assert self.stops is not None
        at, self.stops.at = self.stops.at, 0  # all of it or none, as the app's own is
        shutil.rmtree(self.data_dir / "people", ignore_errors=True)
        await super().restore(archive, backup_first)
        self.made, self.stops.at = None, at


@dataclass
class Written:
    """Something someone wrote: on whose computer, about whom, and what was there before."""

    words: str
    by: str
    person: str
    name: str
    detail: str
    before: str
    out: bool = False  # it went out in a round, so another computer may have it
    gone: bool = False  # it was in what that computer lost, before it had gone out


@dataclass
class Losses(Everyone):
    """The family's computers, what's done on them and what they lose, in order."""

    root: Path
    stops: Stops
    order: int
    clock: Clock
    offline: set[str] = field(default_factory=set)
    clocks: dict[str, timedelta] = field(default_factory=dict)
    turned: set[str] = field(default_factory=set)  # whose clock was put back since a round there
    lossy: set[str] = field(default_factory=set)  # who lost something since a round there
    keeping: list[str] = field(default_factory=list)  # who keeps the family, the latest last
    codes: list[str] = field(default_factory=list)  # the recovery codes written down
    written: list[Written] = field(default_factory=list)
    taken_out: dict[str, set[str]] = field(default_factory=dict)  # whom, and on whose computer
    given: list[tuple[str, str]] = field(default_factory=list)  # photos: by whom, and of whom
    photographed: set[str] = field(default_factory=set)  # and those the keeper published
    heard: dict[str, list[str]] = field(default_factory=dict)
    backups: dict[str, Path] = field(default_factory=dict)  # where each computer keeps its own
    away: dict[str, FamilyFolder] = field(default_factory=dict)  # lost, or out of the family
    settled: set[str] = field(default_factory=set)  # "<id>:<detail>", by whoever took the family
    done: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__init__(self.root, self.stops)
        self.random = random.Random(self.order)  # noqa: S311 - an order of doing things, no secret

    # The computers

    def start(self, who: str) -> FamilyFolder:
        family = self.families[who]
        assert isinstance(family, Database)
        family.stops = self.stops
        folder = super().start(who)

        async def made() -> datetime | None:
            return family.made

        folder._made = made
        self.backups[who] = folder.ctx.backups
        self.backups[who].mkdir(parents=True, exist_ok=True)
        return folder

    async def add(self, who: str, email: str, graph: Graph | None = None) -> FamilyFolder:
        self.accounts[who], self.families[who] = email, Database(self.root / who, graph)
        self.heard.setdefault(who, [])
        return self.start(who)

    async def begins(self) -> None:
        """Everyone in the family folder, with a few more people, photos and stories in it."""
        await self.joined()
        ours = self.families["keeper"]
        ours.graph["people"] += [
            {"id": ALI, "full_name": "Ali bin Hassan", "gender": "male"},
            {"id": MARYAM, "full_name": "Maryam binti Hassan", "gender": "female"},
            {"id": YUSOF, "full_name": "Yusof bin Hassan", "gender": "male"},
        ]
        for pid in (HASSAN, ALI):
            self.photo("keeper", pid)
            story = ours.data_dir / "people" / pid / "biography.md"
            story.write_bytes(b"The life of someone in the family.\n")
        settings = {"kinship": {"titles": TITLES, "youngest": "su"}, "places": {"home": "Muar"}}
        (ours.data_dir / "settings").mkdir(exist_ok=True)
        (ours.data_dir / "settings" / "app.json").write_text(json.dumps(settings), encoding="utf-8")
        await self.rounds()
        for who in self.on:
            await self.look(who)

    def keeps(self) -> str:
        return self.keeping[-1]

    @contextlib.contextmanager
    def at(self, who: str) -> Any:
        """Something done on one computer: with its internet, and by its clock."""
        self.clock.on += timedelta(minutes=1)
        self.cloud.offline, self.clock.out = who in self.offline, self.clocks.get(who, timedelta(0))
        try:
            yield
        finally:
            self.cloud.offline, self.clock.out, self.stops.at = False, timedelta(0), 0

    async def look(self, who: str) -> Any:
        """What a computer shows: a recovery code is written down, and what's said is heard."""
        status = await super().look(who)
        if status.recovery_code:
            if status.recovery_code not in self.codes:
                self.codes.append(status.recovery_code)
            self.on[who].recovery_seen()
        keeps = status.setup == "keeper" and not status.replaced
        if keeps and who not in self.keeping:
            self.keeping.append(who)
        elif not keeps and not status.broken and who in self.keeping:
            self.keeping.remove(who)
        said = [status.problem, *(word for a in status.answers for word in a.left_out)]
        if status.role_changed is not None and status.role_changed.backup:
            said.append("What was changed here is in a backup, as its role changed")
        self.heard[who] += [each for each in said if each and each not in self.heard[who]]
        self.on[who].answers_seen()
        return status

    async def does(
        self,
        who: str,
        what: str,
        moment: Callable[[FamilyFolder], Awaitable[object]],
        ends_in: int = 0,
    ) -> None:
        """Something done on a computer, and what came of it. `ends_in`: the app ends there at
        so many writes and calls to Drive from its beginning, and is started again."""
        ended = refused = ""
        with self.at(who):
            self.stops.begin(ends_in)
            try:
                await moment(self.on[who])
            except EndedError:
                ended = ", and the app ends half-way"
            except (RuleError, NotFoundError) as error:
                refused = f": {error}"
            self.stops.at = 0
            if ended:
                self.start(who)
            status = await self.look(who)
        self.done.append(f"{who} {what}{refused}{ended} [{status.problem[:90]}]")

    async def sync(self, who: str, ends_in: int = 0) -> None:
        await self.does(who, "keeps in step", lambda folder: folder.sync(), ends_in)
        folder = self.on[who]
        if not folder.went_through or folder.setup is None or folder.setup.recovering:
            return
        if folder.problem in (ARRIVING, CHANGING) or folder.setup.offer:
            return
        self.lossy.discard(who)
        self.turned.discard(who)
        if who == self.keeps():
            self.put_back(folder)
            self.photographed |= {pid for by, pid in self.given if by == who}
        self.given = [each for each in self.given if each[0] != who]
        for item in self.written:
            item.out = item.out or item.by == who

    def put_back(self, keeper: FamilyFolder) -> None:
        """Whether what was deleted in Drive is there again, which takes the keeper's computer
        some minutes: Drive can be slow to list a file just sent."""
        assert keeper.setup is not None
        root = keeper.setup.folder
        there = {
            self.cloud.path(id).split("/", 1)[1]
            for id in self.cloud.items
            if id != root and self.cloud.inside(self.cloud.items[id], root)
        }
        kept = keeper.dir / "computer" / "published"
        if all(
            path.relative_to(kept).as_posix() in there for path in kept.rglob("*") if path.is_file()
        ):
            self.lossy.discard("drive")

    # What's done on them

    def said(self, who: str, pid: str, detail: str) -> str:
        """What a computer has of a detail of someone, or of their story."""
        family = self.families[who]
        if detail == "story":
            story = family.data_dir / "people" / pid / "biography.md"
            return story.read_bytes().decode(errors="replace") if story.is_file() else ""
        return str(someone(family.graph, pid).get(detail) or "")

    def may_change(self, who: str) -> bool:
        """Whether the app lets anyone change the family there, and there's a family to change."""
        folder = self.on[who]
        if folder.broken or folder.setup is None or folder.still_to_arrive or folder.offering:
            return False
        return (folder.editing or folder.proposing) and not folder.setup.recovering

    async def write(self, who: str) -> None:
        there = [p["id"] for p in self.families[who].graph["people"] if p["id"] in PEOPLE]
        if not there or not self.may_change(who):
            return
        pid = self.random.choice(sorted(there)[:4])
        person, words = someone(self.families[who].graph, pid), f"{len(self.done)} by {who}"
        detail = self.random.choice([*DETAILS, "story", "photo"])
        if detail in ("story", "photo") and who in self.lossy:
            return  # the page shows theirs is gone
        if detail == "photo":
            self.photo(who, pid)
            self.done.append(f"{who} gives {person['full_name']} a photo")
            return
        before = self.said(who, pid, detail)
        if detail == "story":
            story = self.families[who].data_dir / "people" / pid / "biography.md"
            story.parent.mkdir(parents=True, exist_ok=True)
            story.write_bytes(f"{before}\n{words}\n".lstrip().encode())
        else:
            person[detail] = words
        self.written.append(Written(words, who, pid, person["full_name"], detail, before))
        self.done.append(f"{who} writes {words!r} in the {detail} of {person['full_name']}")

    def photo(self, who: str, pid: str) -> None:
        buffer, person = io.BytesIO(), someone(self.families[who].graph, pid)
        Image.new("RGB", (32, 24), (len(self.done) * 7 % 256, 90, 90)).save(buffer, "JPEG")
        data = buffer.getvalue()
        files.store_photo(self.families[who].data_dir, pid, data, process_photo(data))
        person["has_photo"] = True
        person["photo_version"] = int(person.get("photo_version") or 0) + 1
        self.given.append((who, pid))

    async def take_out(self, who: str) -> None:
        graph = self.families[who].graph
        there = sorted(person["id"] for person in graph["people"])
        if len(there) < 5 or not self.may_change(who):
            return
        pid = self.random.choice(there[1:4])
        self.taken_out.setdefault(pid, set()).add(who)
        self.done.append(f"{who} takes out {someone(graph, pid)['full_name']}")
        taken_out(self.families[who], pid)

    async def review(self, turned_down: float) -> None:
        """The keeper looks at what waits: brings in what's ticked, or turns it all down."""
        keeps = self.keeps()
        if keeps in self.offline or keeps not in self.on:
            return
        for waiting in (await self.on[keeps].status()).changes:
            if self.random.random() >= turned_down:
                await self.answers(keeps, waiting, takes=True)
            if waiting.device in {each.device for each in self.on[keeps].waiting}:
                await self.answers(keeps, waiting, takes=False)

    async def answers(self, keeps: str, waiting: FolderChanges, *, takes: bool) -> None:
        async def answered(folder: FamilyFolder) -> None:
            if takes:
                await folder.bring_in(waiting.device, BringIn(proposal=waiting.proposal))
            else:
                await folder.turn_down(waiting.device, TurnDown(proposal=waiting.proposal))

        await self.does(keeps, f"{'takes' if takes else 'turns down'} {waiting.name}'s", answered)

    # The big moments

    def ends(self) -> int:
        """Whether the app ends during it, and where."""
        return self.random.randint(1, 120) if self.random.random() < 0.4 else 0

    async def hand_over(self) -> None:
        """The family offered to another computer, or an offer that's waiting answered."""
        keeps = self.keeps()
        offered = [who for who, folder in self.on.items() if (await folder.status()).offer_here]
        if offered:
            who, chance = self.random.choice(offered), self.random.random()
            if chance < 0.75:
                await self.take_the_family(who, self.ends())
            elif chance < 0.9:
                await self.does(who, "turns the family down", lambda f: f.decline(), self.ends())
            else:
                await self.does(keeps, "withdraws its offer", lambda f: f.withdraw(), self.ends())
            return
        others = [who for who in self.on if who != keeps and self.on[who].computer is not None]
        if not others:
            return
        to = self.random.choice(others)
        after = self.random.choice(["trusted", "contributor"])
        await self.sync(keeps)
        await self.review(0)
        offer = OfferFamily(device=device_of(self.on[to]), after=after)  # type: ignore[arg-type]
        await self.does(keeps, f"offers {to} the family", lambda f: f.offer(offer), self.ends())
        if self.random.random() < 0.6:
            await self.sync(to)

    async def take_the_family(self, who: str, ends_in: int = 0) -> None:
        """What they changed themselves, and the keeper too, is theirs to keep from now on."""
        clashes = self.on[who]._clashes()
        await self.does(who, "takes the family", lambda f: f.accept(), ends_in)
        if self.keeps() == who:
            self.settled |= clashes

    async def change_role(self) -> None:
        keeps = self.keeps()
        who = self.random.choice([who for who in self.on if who != keeps] or [keeps])
        if who == keeps or self.on[who].computer is None:
            return
        role = self.random.choice(["trusted", "contributor", "viewer"])
        change = ChangeRole(device=device_of(self.on[who]), role=role)  # type: ignore[arg-type]
        await self.does(keeps, f"makes {who} {role}", lambda f: f.change_role(change), self.ends())

    async def come_back(self) -> None:
        """The keeper's computer is lost, with whatever hadn't gone out from it, and the family
        is kept from a new one, with the recovery code. The old one may turn up later."""
        old = self.keeps()
        if len(self.families) > 7 or {old, "drive"} & (self.lossy | self.offline) or not self.codes:
            return
        self.away[old] = self.on.pop(old)
        self.keeping.remove(old)
        for item in self.written:
            item.gone = item.gone or (item.by == old and not item.out)
        new = f"{old.split(' ')[0]} {len(self.families)}"
        self.done.append(f"{old} is lost, and {new} takes its place")
        await self.with_the_code(await self.add(new, self.accounts[old]), new, self.ends())

    async def with_the_code(self, folder: FamilyFolder, who: str, ends_in: int = 0) -> None:
        """The keeper again on a computer that takes part in no family folder: whichever of the
        codes written down opens it, the newest first; and once more, if the app ended."""
        for _ in range(3):
            if self.on[who].client is None:
                await self.on[who].use_project(OUR_PROJECT)
            if self.on[who].session is None:
                self.sign_in(who)
            for code in reversed(self.codes):
                recover = partial(FamilyFolder.recover, request=Recover(code=code))
                await self.does(who, "uses the code", recover, ends_in)
                ends_in = 0
                if self.on[who].setup is not None or self.on[who].broken:
                    self.lossy.discard(who)
                    return
        raise AssertionError(f"No code opens the family folder for {who}\n" + self.story())

    async def turn_up(self) -> None:
        """A computer the keeper lost comes on again after all."""
        if self.away:
            who = self.random.choice(sorted(self.away))
            del self.away[who]
            self.done.append(f"{who} turns up again")
            self.start(who)
            for item in self.written:
                item.gone = item.gone and item.by != who
            await self.sync(who)

    async def move(self) -> None:
        if "drive" not in self.lossy:
            await self.does(
                self.keeps(), "makes the family folder again", lambda f: f.rebuild(), self.ends()
            )

    # What's lost

    def lose(self, who: str) -> None:
        """Something of one computer's: of the family itself, or of what it keeps to stay in
        step. Nothing more of it until a round has gone through there."""
        folder = self.on[who]
        if self.lossy & {who} or (who == self.keeps() and "drive" in self.lossy):
            return
        if folder.setup is None or folder.broken or folder.setup.recovering:
            return
        kind = self.random.choice(list(OF_THE_FAMILY if self.random.random() < 0.5 else OF_ITS_OWN))
        what = {**OF_THE_FAMILY, **OF_ITS_OWN}[kind](self, who)
        if what is None:
            return
        self.lossy.add(who)
        self.done.append(f"{who} LOSES {kind}: {what}")
        if kind in ("the database", "its setup", "its keys") or self.random.random() < 0.5:
            self.start(who)

    def lose_in_drive(self) -> None:
        """A file or a folder deleted in Google Drive, by its owner or by accident."""
        if self.lossy & {self.keeps(), "drive"}:
            return
        items = sorted(self.cloud.items.values(), key=lambda item: item.id)
        choice = [item for item in items if item.parent is not None or self.random.random() < 0.3]
        if not choice:
            return
        item = self.random.choice(choice)
        self.done.append(f"Drive LOSES {self.cloud.path(item.id)} ({item.owner})")
        self.cloud.as_account(item.owner).delete(item.id)
        self.lossy.add("drive")

    def turn_clock(self, who: str) -> None:
        out = self.random.choice([timedelta(days=-1), timedelta(days=1), timedelta(0)])
        self.clocks[who] = out
        self.turned.add(who)
        self.done.append(f"{who}'s clock is put {out.days} days on")

    # An order

    async def anything(self) -> None:
        who, chance = self.random.choice(sorted(self.on)), self.random.random()
        if chance < 0.28:
            await self.write(who)
        elif chance < 0.31:
            await self.take_out(who)
        elif chance < 0.53:
            await self.sync(who)
        elif chance < 0.59:
            await self.sync(who, ends_in=self.random.randint(1, 60))
        elif chance < 0.62:
            self.offline ^= {who}
        elif chance < 0.67:
            await self.review(turned_down=0.3)
        elif chance < 0.79:
            self.lose(who)
        elif chance < 0.83:
            self.lose_in_drive()
        elif chance < 0.85:
            self.turn_clock(who)
        elif chance < 0.93:
            await self.hand_over()
        elif chance < 0.95:
            await self.change_role()
        elif chance < 0.97:
            await self.move()
        elif chance < 0.99:
            await self.come_back()
        else:
            await self.turn_up()
        await self.heeds(who)

    async def heeds(self, who: str) -> None:
        """Whoever sits at a computer does what it asks of them, sooner or later."""
        if who not in self.on or who in self.offline:
            return
        folder, status = self.on[who], await self.look(who)
        if folder.broken in (IN_USE, UNFINISHED):
            return
        if status.broken:
            kept = who == self.keeps()  # not one that has yet to hear another keeps it
            await self.does(who, "leaves, as it can't be opened", lambda f: f.leave())
            self.heard[who].append("It couldn't be opened, and joined again: a backup first")
            if kept:
                await self.with_the_code(folder, who)
            else:
                await self.joins(who)
        elif status.replaced and status.may_leave:
            await self.does(who, "leaves, as it was replaced", lambda f: f.leave())
            await self.joins(who)
        elif status.lost and status.setup == "keeper":
            if status.offer_made is not None:
                await self.does(who, "withdraws its offer", lambda f: f.withdraw())
            await self.does(who, "makes the family folder again", lambda f: f.rebuild())
        elif status.setup == "member" and (status.trouble == "behind" or self.stays_lost(who)):
            self.done.append(f"{who} is told: {status.problem}")
            await self.does(who, "leaves, to join again", lambda f: f.leave())
            await self.joins(who)
        elif status.setup is None and not status.broken:
            await self.joins(who)

    def stays_lost(self, who: str) -> bool:
        """Whether a relative's computer can't find the family folder, though the keeper's can."""
        keeps = self.keeps()
        return self.on[who].lost and keeps in self.on and self.on[keeps].went_through

    async def joins(self, who: str) -> None:
        """A computer let into the family again: what's in it is backed up as the family comes."""
        keeps = self.keeps()
        keeper = self.on[keeps]
        if {who, keeps} & self.offline or not self.may_change(keeps):
            return
        email = self.accounts[who]
        if self.on[who].setup is None:
            await self.does(keeps, f"invites {who}", lambda f: f.invite(Invite(email=email)))
            text = keeper.invitation().text()
            await self.does(who, "takes the invitation", lambda f: f.take_invitation(text))
            if self.on[who].client is None:
                return
            self.sign_in(who)
            asks = JoinFamily(computer=f"{who}'s computer")
            await self.does(who, "asks to join", lambda f: f.join(asks))
        await self.sync(keeps)
        for asking in (await self.on[keeps].status()).asking:
            request = Admit(device=asking.device, role="contributor")
            admit = partial(FamilyFolder.admit, request=request)
            await self.does(keeps, f"lets {asking.name} in", admit)
        self.lossy.discard(who)
        self.heard[who].append("It joined again: what was here is backed up first")
        await self.sync(who)

    async def everyone_back(self) -> None:
        """Everyone online, with nothing more lost: rounds, and what each is asked to do, until
        three times round find nothing new. AncesTree is started again on each the next day, and
        looks then whether the family went on in another folder."""
        self.offline.clear()
        self.done.append("-- Everyone back --")
        seen: list[object] = []
        for n in range(12):
            for who in sorted(self.on):
                if who in self.on:
                    await self.sync(who)
                    await self.heeds(who)
            for who in sorted(self.on):
                if (await self.on[who].status()).offer_here:
                    await self.take_the_family(who)
            keeps = self.keeps()
            if n > 1 and (await self.on[keeps].status()).offer_made:  # nobody there to take it
                await self.does(keeps, "withdraws its offer", lambda f: f.withdraw())
            await self.review(turned_down=0)
            seen.append(
                {
                    who: (folder.problem, folder.pending, folder.computer._saved())
                    for who, folder in self.on.items()
                    if folder.computer is not None
                }
            )
            if n == 1:
                for who in list(self.on):
                    self.start(who)
            if n > 3 and seen[-1] == seen[-2] == seen[-3]:
                break

    # What must hold

    def story(self) -> str:
        return f"order {self.order}:\n" + "\n".join(self.done)

    async def wrong(self) -> list[str]:
        """What isn't as it must be, once everyone's back."""
        found: list[str] = []
        statuses = {who: await self.look(who) for who in self.on}
        keepers = [who for who, s in statuses.items() if s.setup == "keeper"]
        if len(keepers) != 1:
            return [f"keepers: {keepers}"]
        keeps = keepers[0]
        for who, status in statuses.items():
            if not status.through or status.trouble:
                found.append(f"{who} isn't in step: {status.problem}")
            if status.role == "waiting":
                found.append(f"{who} waits to be let in")
        theirs = as_kept(self.families[keeps])
        for who in statuses:
            for part, held in as_kept(self.families[who]).items():
                if held != theirs[part]:
                    apart = [k for k in held | theirs[part] if held.get(k) != theirs[part].get(k)]
                    found.append(f"{who} has other {part} than {keeps}: {sorted(apart)}")
        graph = self.families[keeps].graph
        here = {person["id"]: person for person in graph["people"]}
        found += [f"{pid} is gone" for pid in PEOPLE if pid not in here | self.taken_out]
        for pid in self.photographed & here.keys():
            if not here[pid].get("has_photo"):
                found.append(f"the photo of {pid} is gone")
        if theirs["settings"].get("titles") != TITLES:
            found.append(f"the titles are {theirs['settings']}")
        for item in self.written:
            if item.person in here:
                found += self.unaccounted(item, self.said(keeps, item.person, item.detail))
            elif item.person not in self.taken_out:
                found.append(f"{item.words!r} went with {item.name}")
        return found

    def unaccounted(self, item: Written, now: str) -> list[str]:
        """Something written that's gone, with nobody told, and nobody writing over it."""
        over, told = {item.words}, any(item.name in word for word in self.heard[item.by])
        for later in self.written:
            same = (later.person, later.detail) == (item.person, item.detail)
            if same and (later.by, later.before) == (item.by, item.words):
                return []  # written over by whoever wrote it: what they wrote then counts
            if same and later.before in over:
                over.add(later.words)
        settled = f"{item.person}:{item.detail}" in self.settled
        if item.words in now or now in over or item.gone or told or settled:
            return []
        if self.heard[item.by] and self.in_a_backup(item):
            return []
        return [f"{item.words!r}, in the {item.detail} of {item.name}: {now!r} is there"]

    def in_a_backup(self, item: Written) -> bool:
        """Whether it's in a backup on the computer it was written on."""
        family = self.families[item.by]
        assert isinstance(family, Database)
        if any(item.words in backup for backup in family.backups):
            return True
        for archive in sorted(self.backups[item.by].glob("*.zip")):
            with ZipFile(archive) as opened:
                for name in opened.namelist():
                    if name.endswith((".json", ".md")) and item.words.encode() in opened.read(name):
                        return True
        return False


def as_kept(family: Family) -> dict[str, dict[str, Any]]:
    """A computer's family, as every computer is to have it: its people, links, photos and
    stories, and its titles and places."""
    root = family.data_dir / "people"
    stored = family.data_dir / "settings" / "app.json"
    settings = json.loads(stored.read_bytes()) if stored.is_file() else {}
    return {
        "people": {
            person["id"]: {name: value for name, value in person.items() if value is not None}
            for person in family.graph["people"]
        },
        "links": {link["properties"]["id"]: link for link in family.graph["links"]},
        "files": {
            path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*")
            if path.is_file() and path.name != "person.json"  # made again from the tree
        },
        "settings": {
            "titles": (settings.get("kinship") or {}).get("titles"),
            "places": settings.get("places"),
        },
    }


def taken_out(family: Family, pid: str) -> None:
    """Someone taken out of the family, with their links, their photo and their story."""
    graph = family.graph
    graph["people"] = [person for person in graph["people"] if person["id"] != pid]
    graph["links"] = [
        link for link in graph["links"] if pid not in (link["source"], link["target"])
    ]
    shutil.rmtree(family.data_dir / "people" / pid, ignore_errors=True)


# --- What a computer can lose: each says what went, or None with nothing there to lose -----------


type Loss = Callable[[Losses, str], str | None]


def _of_someone(there: Losses, who: str, holding: str) -> Path | None:
    """The folder of someone in the tree there who has this."""
    root = there.families[who].data_dir / "people"
    people = sorted(person["id"] for person in there.families[who].graph["people"])
    have = [root / pid for pid in people if (root / pid / holding).exists()]
    return there.random.choice(have) if have else None


def _with_it(there: Losses, who: str, detail: str, pid: str = "") -> None:
    """What was written there and hadn't gone out: it went with what was lost."""
    for item in there.written:
        story = item.detail == "story"
        if item.by == who and not item.out and pid in ("", item.person):
            item.gone = item.gone or (story if detail == "story" else not story)


def _folder(there: Losses, who: str) -> str | None:
    if (folder := _of_someone(there, who, "")) is None:
        return None
    _with_it(there, who, "story", folder.name)
    pictured = (folder / "profile").exists()  # without, a story gone may have been taken out
    shutil.rmtree(folder)
    if pictured and there.random.random() < 0.4:  # made again since, with something changed
        folder.mkdir()
        (folder / "person.json").write_bytes(b"{}")
    return folder.name


def _photo(there: Losses, who: str) -> str | None:
    if (folder := _of_someone(there, who, "profile")) is None:
        return None
    shutil.rmtree(folder / "profile")
    return folder.name


def _story(there: Losses, who: str) -> str | None:
    if (folder := _of_someone(there, who, "biography.md")) is None:
        return None
    _with_it(there, who, "story", folder.name)
    zeroed(folder / "biography.md")
    return folder.name


def _people(there: Losses, who: str) -> str | None:
    _with_it(there, who, "story")
    shutil.rmtree(there.families[who].data_dir / "people", ignore_errors=True)
    return "every folder"


def _settings(there: Losses, who: str) -> str | None:
    stored = there.families[who].data_dir / "settings" / "app.json"
    if not stored.is_file():
        return None
    return damaged(there, stored)


def _database(there: Losses, who: str) -> str | None:
    if who in there.turned:
        return None  # a day out and a new database, between two rounds: nothing tells them apart
    family = there.families[who]
    assert isinstance(family, Database)
    _with_it(there, who, "details")
    family.graph = {**family.graph, "people": [], "links": []}
    with there.at(who):
        family.made = there.clock.now(UTC)
    if there.random.random() < 0.4:
        return f"and {_people(there, who)}"
    return "everyone in it"


def zeroed(path: Path) -> None:
    """A file all zeroes, as long as it was, as a power cut or a failing disk leaves one."""
    path.write_bytes(bytes(path.stat().st_size))


def damaged(there: Losses, path: Path) -> str:
    """A file gone, all zeroes, or half of it."""
    how = there.random.choice(["gone", "zeroes", "half"])
    if how == "gone":
        path.unlink()
    elif how == "zeroes":
        zeroed(path)
    else:
        path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    return f"{path.name} {how}"


def _one_of(folder: str, whose: str = "") -> Loss:
    """A file in one of the folders kept for the family folder, or the whole of it."""

    def loses(there: Losses, who: str) -> str | None:
        if whose and (who in there.keeping) != (whose == "keeper"):
            return None
        root = there.on[who].dir / folder
        found = [path for path in sorted(root.rglob("*")) if path.is_file()]
        if not found:
            return None
        if there.random.random() < 0.2:
            shutil.rmtree(root)
            return "all of it"
        return damaged(there, there.random.choice(found))

    return loses


def _file(name: str) -> Loss:
    """One of the files kept for the family folder."""

    def loses(there: Losses, who: str) -> str | None:
        path = there.on[who].dir / name
        return damaged(there, path) if path.is_file() else None

    return loses


OF_THE_FAMILY: Mapping[str, Loss] = {
    "someone's folder": _folder,
    "a photo": _photo,
    "a story": _story,
    "people's folders": _people,
    "the settings": _settings,
    "the database": _database,
}
OF_ITS_OWN: Mapping[str, Loss] = {
    "its copy of the family folder": _one_of("folder"),
    "a sealed copy": _one_of("folder/files"),
    "its copy of the record": _one_of("folder/record"),
    "what it published": _one_of("computer/published", "keeper"),
    "what it sent": _one_of("sent", "relative"),
    "what arrived": _file("received.json"),
    "what it knew of Drive": _file("mirror.json"),
    "its files' names": _file("named.json"),
    "what clashed": _file("clashes.json"),
    "its setup": _file("setup.json"),
    "its keys": _file("computer/computer.bin"),
}


# --- Bringing in what relatives sent, with no database --------------------------------------------


def stands_aside(monkeypatch: pytest.MonkeyPatch, there: Losses) -> None:
    """The keeper's review as it is, on the families here: only what it writes to the database
    is written to theirs."""

    def of(ctx: Context) -> Database:
        [family] = [each for each in there.families.values() if each.data_dir == ctx.data_dir]
        assert isinstance(family, Database)
        return family

    async def tree_now(ctx: Context, stories_of: set[str]) -> TreeNow:
        graph = of(ctx).graph
        links = [
            {
                **{"kind": None, "status": None},
                **link["properties"],
                "type": "parent" if link["type"] == "PARENT_OF" else "spouse",
                "source": link["source"],
                "target": link["target"],
            }
            for link in graph["links"]
        ]
        stories = {pid: ctx.data_dir / "people" / pid / "biography.md" for pid in stories_of}
        return TreeNow(
            people={person["id"]: person for person in graph["people"]},
            links=links,
            kinds={},
            stories={
                pid: path.read_bytes().decode() if path.is_file() else None
                for pid, path in stories.items()
            },
        )

    async def run_sent(
        ctx: Context, _: object, sent: returns.Sent, answers: Mapping[str, str], chosen: Any = None
    ) -> Any:
        family, plan = of(ctx), await returns.plan_sent(ctx, sent)
        carried = plan.carried_out(chosen)
        if not carried:
            raise RuleError("nothing_chosen", "Nothing is ticked, so there's nothing to bring in.")
        family.backups.append(family.words())
        for change in plan.changes:
            operation = plan.operations.get(change.id)
            if change.id not in carried:
                continue
            match operation:
                case AddPerson(props=props):
                    family.graph["people"].append(dict(props))
                case SetDetail(person=pid, props=props):
                    person = someone(family.graph, pid) | dict(props)
                    kept = {name: value for name, value in person.items() if value is not None}
                    someone(family.graph, pid).clear()
                    [empty] = [each for each in family.graph["people"] if not each]
                    empty.update(kept)
                case Remove(person=pid):
                    taken_out(family, pid)
                case Unlink(link=gone):
                    family.graph["links"] = [
                        link for link in family.graph["links"] if link["properties"]["id"] != gone
                    ]
                case Story():
                    returns._write_story(ctx, operation, sent.returned)
                case Words():
                    returns._write_words(ctx, operation)
                case Photo(person=pid, display=display) if display is not None:
                    data = webp_bytes(display)
                    assert data is not None
                    files.store_photo(ctx.data_dir, pid, data, process_photo(data, operation.crop))
                    person = someone(family.graph, pid)
                    person["has_photo"] = True
                    person["photo_version"] = int(person.get("photo_version") or 0) + 1
                case _:
                    raise AssertionError(f"This stand-in knows nothing of {operation}")
        left = [returns._in_words(each) for each in plan.changes if each.id not in carried]
        return SimpleNamespace(done=None, left_out=left)

    monkeypatch.setattr(returns, "_tree_now", tree_now)
    monkeypatch.setattr(returns, "run_sent", run_sent)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """The family folder's clock, on whichever computer something is done."""
    shifted = Clock()

    class Shifted(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
            return shifted.now(tz)

    monkeypatch.setattr(os, "fsync", lambda _: None)  # no power is cut here: far quicker
    monkeypatch.setattr(service, "datetime", Shifted)
    monkeypatch.setattr(computers_module, "_now", lambda: shifted.now(UTC).isoformat())
    monkeypatch.setattr(
        mirror_module,
        "time",
        SimpleNamespace(
            time=lambda: shifted.now(UTC).timestamp(),
            time_ns=time.time_ns,
            monotonic=time.monotonic,
        ),
    )
    return shifted


def orders() -> Iterable[int]:
    """Those chosen, or as many as are asked for."""
    first, _, many = os.environ.get("ANCESTREE_LOSSES", "").partition(":")
    return range(int(first), int(first) + int(many)) if first else CHOSEN


@pytest.mark.parametrize("order", orders())
async def test_whatever_is_lost_the_family_is_whole_again_on_every_computer(
    tmp_path: Path, stops: Stops, clock: Clock, monkeypatch: pytest.MonkeyPatch, order: int
) -> None:
    there = Losses(tmp_path, stops, order, clock)
    stands_aside(monkeypatch, there)
    await there.begins()
    for _ in range(STEPS):
        await there.anything()
    await there.everyone_back()
    wrong = await there.wrong()
    assert not wrong, "\n".join([there.story(), "-- Wrong --", *wrong])
