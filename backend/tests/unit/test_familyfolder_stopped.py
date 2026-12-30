"""The moments when the family could lose its keeper, stopped anywhere: handing the family over,
hearing that it was taken, rebuilding its folder, a new recovery code (M34, 0.3.1, 0.4.0). The
app ends at a write or a call to Drive; everyone starts again, keeps in step, and does what
they're then asked to. There's one keeper, every relative follows it and is heard, and the
recovery code someone was shown opens the family folder. Names are the fictional family's.

Five of each moment's stops are tried, spread over it; `ANCESTREE_STOPS=1000` tries every one."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import os
import shutil
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from ancestree.domain.familyfolder import (
    Admit,
    ChangeRole,
    Invite,
    JoinFamily,
    OfferFamily,
    Recover,
    StartFamily,
)
from ancestree.familyfolder.computers import Keeper, Member
from ancestree.familyfolder.google import OfflineError, Tokens
from ancestree.services.context import Context, RuleError
from ancestree.services.familyfolder import (
    HALF_TAKEN,
    LOST,
    NOT_TAKEN,
    REPLACED,
    TELLING,
    UNFINISHED,
    FamilyFolder,
)
from ancestree.storage import files
from tests.fake_drive import Cloud, FakeDrive
from tests.unit.test_familyfolder_service import (
    COUSIN,
    HASSAN,
    KEEPER,
    OUR_PROJECT,
    RELATIVE,
    SITI,
    Family,
    device_of,
    made_up_graph,
    opens,
    someone,
)

pytestmark = pytest.mark.anyio

TRIED = int(os.environ.get("ANCESTREE_STOPS", "5"))
CHANGES = {"create_folder", "upload", "replace", "trash", "share", "unshare"}


class EndedError(BaseException):
    """The app ended just here."""


class Stops:
    """Counts the writes here and the calls to Drive, while a moment is under way, and ends the
    app at the one asked for; or, `offline`, has every call to Drive fail from there."""

    def __init__(self) -> None:
        self.at, self.passed, self.reached, self.offline = 0, 0, False, False

    def begin(self, at: int, *, offline: bool = False) -> None:
        self.at, self.passed, self.reached, self.offline = at, 0, False, offline

    def tick(self, *, drive: bool = False) -> None:
        if not self.at or (self.offline and not drive):
            return
        self.passed += 1
        if self.offline and self.passed >= self.at:
            self.reached = True
            raise OfflineError("no internet")
        if self.passed == self.at:
            self.at, self.reached = 0, True
            raise EndedError


class Everyone:
    """The keeper's computer, two relatives', and the keeper's own laptop."""

    def __init__(self, root: Path, stops: Stops, cloud: Cloud | None = None) -> None:
        self.root, self.stops, self.cloud = root, stops, cloud or Cloud()
        self.accounts: dict[str, str] = {}
        self.families: dict[str, Family] = {}
        self.on: dict[str, FamilyFolder] = {}
        self.shown: dict[str, str] = {}  # the recovery code each computer last showed

    def start(self, who: str) -> FamilyFolder:
        """The app started on someone's computer: only what it kept is left of it."""
        stops, family = self.stops, self.families[who]

        class Drive(FakeDrive):
            def _touch(self, call: str) -> None:
                stops.tick(drive=True)
                super()._touch(call)

        for call in CHANGES:  # and as its answer comes back

            def answered(self: Drive, *given: Any, call: str = call) -> Any:
                result = getattr(FakeDrive, call)(self, *given)
                stops.tick()
                return result

            setattr(Drive, call, answered)
        folder = FamilyFolder(
            Context(None, "neo4j", family.data_dir),  # type: ignore[arg-type]
            drive=lambda session: Drive(self.cloud, session.email),
            graph=family.export,
            restore=family.restore,
        )
        self.on[who] = folder
        return folder

    async def add(self, who: str, email: str, graph: dict[str, Any] | None = None) -> FamilyFolder:
        self.accounts[who], self.families[who] = email, Family(self.root / who, graph)
        return self.start(who)

    def sign_in(self, who: str) -> None:
        folder = self.on[who]
        assert folder.client is not None
        tokens = Tokens("r", self.accounts[who])
        tokens.save(folder.dir / "google.bin")
        folder._signed_in(folder.client, tokens)
        folder._make_mirror()

    async def joined(self) -> None:
        keeper = await self.add("keeper", KEEPER, made_up_graph())
        photo = self.root / "keeper" / "people" / HASSAN / "photos" / "portrait.jpg"
        photo.parent.mkdir(parents=True)
        photo.write_bytes(b"\xff\xd8 a made-up photo")
        await keeper.use_project(OUR_PROJECT)
        self.sign_in("keeper")
        await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
        await self.look("keeper")
        keeper.recovery_seen()
        for who, email in (("relative", RELATIVE), ("cousin", COUSIN), ("laptop", KEEPER)):
            await keeper.invite(Invite(email=email))
            joining = await self.add(who, email)
            await joining.take_invitation(keeper.invitation().text())
            self.sign_in(who)
            await joining.join(JoinFamily(computer=f"{who}'s computer"))
            await keeper.sync()
            [asking] = (await keeper.status()).asking
            await keeper.admit(Admit(device=asking.device, role="contributor"))
            await joining.sync()
        await self.rounds()

    def copy(self, root: Path) -> Everyone:
        """The same, each computer started again, to try the next stop from."""
        cloud = Cloud()
        for theirs, ours in ((cloud.items, self.cloud.items), (cloud.binned, self.cloud.binned)):
            for item in ours.values():
                theirs[item.id] = type(item)(**{**vars(item), "shared": dict(item.shared)})
        cloud._ids = itertools.count(1000)
        copied = Everyone(root, self.stops, cloud)
        shutil.copytree(self.root, root)
        copied.accounts, copied.shown = dict(self.accounts), dict(self.shown)
        for who, family in self.families.items():
            copied.families[who] = Family(root / who, json.loads(json.dumps(family.graph)))
            copied.start(who)
        return copied

    async def look(self, who: str) -> Any:
        status = await self.on[who].status()
        if status.recovery_code:
            self.shown[who] = status.recovery_code
        return status

    async def rounds(self, times: int = 2) -> None:
        for _ in range(times):
            for who, folder in self.on.items():
                await folder.sync()
                await self.look(who)

    async def holds(self, keeps: str, relatives: set[str]) -> None:
        """One keeper; what it changes reaches everyone, and what they change reaches it; and a
        code that was shown brings the family back on a new computer."""
        keepers = [who for who in self.on if (await self.look(who)).setup == "keeper"]
        assert keepers == [keeps]
        keeper = self.on[keeps]
        someone(self.families[keeps].graph, SITI)["occupation"] = "Teacher"
        await keeper.sync()
        for who in sorted(relatives):
            folder = self.on[who]
            await folder.sync()
            assert someone(self.families[who].graph, SITI)["occupation"] == "Teacher", who
            someone(self.families[who].graph, HASSAN)["nickname"] = f"Pak Hassan, by {who}"
            await folder.sync()
            await keeper.sync()
            assert (await folder.status()).problem == "", who
            waiting = {changes.device for changes in (await keeper.status()).changes}
            assert device_of(folder) in waiting, who
        assert (await keeper.status()).problem == ""
        assert keeper.setup is not None
        root = keeper.setup.folder
        named = [item for item in self.cloud.items.values() if item.name == "family.json"]
        assert [item.parent for item in named] == [root]  # no other family folder
        [code] = {code for code in self.shown.values() if opens(self.cloud, root, code)}
        again = await self.add("new", self.accounts[keeps])
        await again.use_project(OUR_PROJECT)
        self.sign_in("new")
        await again.recover(Recover(code=code))
        assert someone(self.families["new"].graph, SITI)["occupation"] == "Teacher"


@pytest.fixture
def stops(monkeypatch: pytest.MonkeyPatch) -> Stops:
    """Every file kept whole is renamed into place, and every one that goes is unlinked: each is
    a place where the app can end."""
    stops, replace, unlink = Stops(), os.replace, os.unlink

    def replaced(*given: Any) -> None:
        stops.tick()
        replace(*given)

    def unlinked(*given: Any, **more: Any) -> None:
        stops.tick()
        unlink(*given, **more)

    monkeypatch.setattr(os, "replace", replaced)
    monkeypatch.setattr(os, "unlink", unlinked)
    monkeypatch.delenv("ANCESTREE_GOOGLE_CLIENT", raising=False)
    return stops


async def stopped_anywhere(
    base: Everyone,
    who: str,
    moment: Callable[[Everyone], Awaitable[object]],
    after: Callable[[Everyone, int], Awaitable[None]],
    *,
    offline: bool = False,
    first: int = 1,
) -> int:
    """The moment on `who`'s computer, stopped at one place after another, then what must hold;
    how many places there were, counted as it's done once with nothing in its way. Each of the
    `first` places is tried, and others spread over the rest."""
    places, tried = 0, [sys.maxsize]
    while tried:
        at = tried.pop()
        there = base.copy(base.root.with_name(f"stopped at {at}"))
        if offline:
            await there.on[who].sync()
        base.stops.begin(at, offline=offline)
        try:
            await moment(there)
        except EndedError, RuleError:
            pass
        finally:
            base.stops.at = 0
        if not places:
            places = base.stops.passed
            spread = {1 + n * (places - 1) // (TRIED - 1) for n in range(TRIED)}
            tried = sorted(spread | set(range(1, min(first, places) + 1)))
        if base.stops.reached and not offline:
            there.start(who)
        await after(there, at)
        shutil.rmtree(there.root)
    return places


@pytest.mark.parametrize(
    ("who", "offline"), [("relative", False), ("relative", True), ("laptop", False)]
)
async def test_the_family_taken_over_stopped_anywhere(
    tmp_path: Path, stops: Stops, who: str, offline: bool
) -> None:
    base = Everyone(tmp_path / "base", stops)
    await base.joined()
    await base.on["keeper"].offer(OfferFamily(device=device_of(base.on[who]), after="contributor"))
    await base.on[who].sync()

    async def after(there: Everyone, at: int) -> None:
        await there.rounds()
        status = await there.look(who)
        if status.setup == "member":  # nothing given up yet: the offer stands, to accept again
            assert (await there.on["keeper"].status()).offer_made is not None, at
            assert status.offer_here is not None, at
            await there.on[who].accept()
        await there.rounds()
        await there.holds(who, {"keeper", "relative", "cousin", "laptop"} - {who})

    stopped = await stopped_anywhere(
        base, who, lambda there: there.on[who].accept(), after, offline=offline
    )
    assert stopped > 40


@pytest.mark.parametrize(
    ("who", "then"), [("relative", "contributor"), ("relative", "leave"), ("laptop", "contributor")]
)
async def test_the_old_keeper_hears_it_was_taken_stopped_anywhere(
    tmp_path: Path, stops: Stops, who: str, then: Any
) -> None:
    base = Everyone(tmp_path / "base", stops)
    await base.joined()
    await base.on["keeper"].offer(OfferFamily(device=device_of(base.on[who]), after=then))
    await base.on[who].sync()
    await base.on[who].accept()
    await base.look(who)

    async def after(there: Everyone, _: int) -> None:
        await there.rounds()
        relatives = {"keeper", "relative", "cousin", "laptop"} - {who}
        if then == "leave":
            assert (await there.on["keeper"].status()).setup is None
            assert there.on["keeper"].broken == ""
            relatives -= {"keeper"}
            del there.on["keeper"]
        await there.holds(who, relatives)

    assert await stopped_anywhere(base, "keeper", lambda there: there.on["keeper"].sync(), after)


async def test_a_rebuild_stopped_anywhere(tmp_path: Path, stops: Stops) -> None:
    base = Everyone(tmp_path / "base", stops)
    await base.joined()
    keeper = base.on["keeper"]
    assert keeper.setup is not None
    base.cloud.as_account(KEEPER).delete(keeper.setup.folder)

    async def after(there: Everyone, at: int) -> None:
        await there.rounds()
        status = await there.on["keeper"].status()
        if status.lost:
            assert status.problem == LOST, at
            await there.on["keeper"].rebuild()
        await there.rounds()
        await there.holds("keeper", {"relative", "cousin", "laptop"})

    assert await stopped_anywhere(base, "keeper", lambda there: there.on["keeper"].rebuild(), after)


async def test_a_rebuild_stopped_at_its_end_never_asks_for_a_folder_long_gone(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deleted for good in Drive, and the app ended as it was to go to the bin: the keeper was
    asked at every round from then on to delete it there."""
    there = Everyone(tmp_path, stops)
    await there.joined()
    keeper = there.on["keeper"]
    assert keeper.setup is not None
    old, trash = keeper.setup.folder, FakeDrive.trash
    there.cloud.as_account(KEEPER).delete(old)

    def ended(self: FakeDrive, file_id: str) -> None:
        if file_id == old:
            raise EndedError
        trash(self, file_id)

    with monkeypatch.context() as patched:
        patched.setattr(FakeDrive, "trash", ended)
        with pytest.raises(EndedError):
            await keeper.rebuild()
    there.start("keeper")
    await there.rounds()
    await there.holds("keeper", {"relative", "cousin", "laptop"})


async def test_a_new_recovery_code_stopped_anywhere(tmp_path: Path, stops: Stops) -> None:
    base = Everyone(tmp_path / "base", stops)
    await base.joined()

    async def after(there: Everyone, _: int) -> None:
        await there.rounds()
        await there.holds("keeper", {"relative", "cousin", "laptop"})

    assert await stopped_anywhere(
        base, "keeper", lambda there: there.on["keeper"].new_recovery_code(), after, first=6
    )


# --- A computer left half-way by 0.9.3 or before ------------------------------------------------


async def as_it_was_taken_over(there: Everyone, who: str, *, told: bool) -> None:
    """What accepting left in 0.9.3 when the app ended before its last write: the keeper's keys
    in place of the relative's own, and "a relative's computer" still in its setup. `told`: its
    word was in its own folder already, as the family's new folder was in its Drive."""
    folder = there.on[who]
    member, setup, mirror = folder.computer, folder.setup, folder.mirror
    assert isinstance(member, Member)
    assert setup is not None
    assert mirror is not None
    offer = member.read_offer()
    assert offer is not None
    own = there.accounts[who] == KEEPER
    keeper, _ = Keeper.take_over(
        member, offer, setup.computer, folder.local, folder.data, new_code=not own
    )
    if told:
        drive = mirror.drive
        assert folder.session is not None
        root = setup.folder
        if own:
            mirror.bin(f"offers/{member.device}.bin")
        else:
            shutil.rmtree(folder.local / "offers")
            made = await folder._new_family_folder(drive, keeper.family, folder.session)
            root = made.root
            for email in (KEEPER, COUSIN):
                drive.share(root, email)
        keeper.adopt_folder()
        keeper.write_took(member.device, offer.id, "" if own else root)
        folder._relatives_mirror(drive, setup.own_folder, member.device).push()
    there.start(who)


@pytest.mark.parametrize("who", ["relative", "laptop"])
async def test_a_computer_0_9_3_left_half_way_goes_on_as_the_keeper(
    tmp_path: Path, stops: Stops, who: str
) -> None:
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    await there.on["keeper"].offer(OfferFamily(device=device_of(there.on[who])))
    await there.on[who].sync()
    await as_it_was_taken_over(there, who, told=True)
    status = await there.look(who)
    assert status.setup == "keeper"
    assert (status.recovery_code is None) == (who == "laptop")  # a new one, as none was shown
    await there.rounds()
    await there.holds(who, {"keeper", "relative", "cousin", "laptop"} - {who})


async def test_a_computer_0_9_3_left_too_early_says_how_to_come_back(
    tmp_path: Path, stops: Stops
) -> None:
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper = there.on["keeper"]
    await keeper.offer(OfferFamily(device=device_of(there.on["relative"])))
    await there.on["relative"].sync()
    await as_it_was_taken_over(there, "relative", told=False)
    relative = there.on["relative"]
    await relative.sync()
    status = await relative.status()
    assert (status.broken, status.may_leave, status.problem) == (True, True, HALF_TAKEN)

    # As it says: the offer withdrawn, the family folder left, and joined again.
    await keeper.withdraw()
    await relative.leave()
    await relative.take_invitation(keeper.invitation().text())
    there.sign_in("relative")
    await relative.join(JoinFamily(computer="Mak Long's laptop, again"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await there.rounds()
    await there.holds("keeper", {"relative", "cousin", "laptop"})


# --- What stands in the way of a handover, and what doesn't ---------------------------------------


async def test_half_a_file_left_here_never_stops_a_handover(tmp_path: Path, stops: Stops) -> None:
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper = there.on["keeper"]
    (keeper.local / "record" / "00000009-0badf00d.chg.part").write_bytes(b"half a ch")
    await keeper.offer(OfferFamily(device=device_of(there.on["relative"])))
    assert (await keeper.status()).offer_made is not None


async def test_the_family_is_accepted_only_once_all_of_it_has_arrived(
    tmp_path: Path, stops: Stops
) -> None:
    """Kept from here before it had, what's missing would be taken out for everyone."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper, relative = there.on["keeper"], there.on["relative"]
    photo = there.root / "keeper" / "people" / SITI / "photos" / "portrait.jpg"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"\xff\xd8 another made-up photo")
    someone(there.families["keeper"].graph, SITI)["occupation"] = "Teacher"
    before = {
        item.id for item in there.cloud.items.values() if "/files/" in there.cloud.path(item.id)
    }
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device_of(relative)))
    [late] = [
        item
        for item in there.cloud.items.values()
        if "/files/" in there.cloud.path(item.id) and item.id not in before
    ]
    del there.cloud.items[late.id]  # not listed yet, as Drive can be slow to
    await relative.sync()
    with pytest.raises(RuleError) as still:
        await relative.accept()
    assert still.value.code == "still_arriving"
    assert (await relative.status()).setup == "member"
    there.cloud.items[late.id] = late
    await relative.accept()
    await there.rounds()
    await there.holds("relative", {"keeper", "cousin", "laptop"})


async def test_a_handover_that_stopped_says_so_on_both_computers(
    tmp_path: Path, stops: Stops
) -> None:
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper = there.on["keeper"]
    await keeper.offer(OfferFamily(device=device_of(there.on["relative"])))
    await there.on["relative"].sync()
    stops.begin(60)
    with pytest.raises(EndedError):
        await there.on["relative"].accept()
    relative = there.start("relative")
    await relative.sync()
    assert (await relative.status()).problem == NOT_TAKEN
    mine = [item for item in there.cloud.items.values() if item.name == "family.json"]
    assert [item.owner for item in mine] == [KEEPER]  # the half-made one is in Drive's bin

    await relative.sync()
    there.cloud.failing = {"upload"}
    accepted = there.on["relative"]
    with pytest.raises(RuleError):
        await accepted.accept()
    there.cloud.failing = set()
    real = accepted._relatives_mirror

    def refused(*given: Any) -> Any:
        mirror = real(*given)
        there.cloud.failing = {"create_folder", "upload"}
        return mirror

    accepted._relatives_mirror = refused  # type: ignore[method-assign, assignment]
    await accepted.accept()  # whole, but its word can't go just now
    status = await there.look("relative")
    assert (status.setup, status.problem) == ("keeper", TELLING)
    await keeper.sync()
    assert (await keeper.status()).offer_made is not None  # still waiting, giving nothing up
    there.cloud.failing = set()
    accepted._relatives_mirror = real  # type: ignore[method-assign]
    await there.rounds()
    await there.holds("relative", {"keeper", "cousin", "laptop"})


# --- What's done by hand in Drive, or not listed there yet ---------------------------------------


async def test_a_family_folder_renamed_in_drive_is_still_found_with_the_code(
    tmp_path: Path, stops: Stops
) -> None:
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper = there.on["keeper"]
    assert keeper.setup is not None
    there.cloud.items[keeper.setup.folder].name = "Keluarga kami"
    await there.rounds()
    await there.holds("keeper", {"relative", "cousin", "laptop"})


@pytest.mark.parametrize(
    ("how", "offline"),
    [("started", False), ("joined", False), ("joined", True), ("brought back", False)],
)
async def test_a_part_begun_and_never_finished_is_begun_again(
    tmp_path: Path, stops: Stops, how: str, offline: bool
) -> None:
    """Starting a family folder, joining one, or coming back to it with the code, where the app
    ends or the internet goes: this computer has its keys and no more. Opened again, it takes
    part in none yet, rather than in one it can't open, and does it again."""
    base, who = Everyone(tmp_path / "base", stops), "new keeper"
    if how == "started":
        await base.add(who, KEEPER, made_up_graph())
        await base.on[who].use_project(OUR_PROJECT)
    elif how == "joined":
        who, keeper = "relative", await base.add("keeper", KEEPER, made_up_graph())
        await keeper.use_project(OUR_PROJECT)
        base.sign_in("keeper")
        await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
        await keeper.invite(Invite(email=RELATIVE))
        await base.add(who, RELATIVE)
        await base.on[who].take_invitation(keeper.invitation().text())
    else:
        await base.joined()
        await base.add(who, KEEPER)
        await base.on[who].use_project(OUR_PROJECT)
    base.sign_in(who)

    async def begin(there: Everyone, *, another: bool = False) -> None:
        folder = there.on[who]
        if how == "started":
            await folder.start(StartFamily(family="Keluarga", computer="PC", another=another))
        elif how == "joined":
            await folder.join(JoinFamily(computer="the relative's computer"))
        else:
            await folder.recover(Recover(code=base.shown["keeper"]))

    async def after(there: Everyone, _: int) -> None:
        folder = there.start(who)
        assert folder.broken == ""
        if folder.setup is None:
            await begin(there, another=True)
        await folder.sync()
        there.start(who)
        status = await there.look(who)
        assert (status.setup, status.problem) == ("member" if how == "joined" else "keeper", "")
        if how == "joined":
            await there.on["keeper"].sync()
            asking = {each.device for each in (await there.on["keeper"].status()).asking}
            assert device_of(there.on[who]) in asking
        else:
            keeper = there.on[who]
            assert keeper.setup is not None
            assert opens(
                there.cloud, keeper.setup.folder, there.shown.get(who) or base.shown["keeper"]
            )

    # As far as the keys are kept and a little on; joining, with few places, each of them.
    first = {"started": 45, "joined": 1000}.get(how, 1)
    await stopped_anywhere(base, who, begin, after, offline=offline, first=first)


async def test_a_part_put_in_place_as_the_app_ended_is_never_a_handover_that_stopped(
    tmp_path: Path, stops: Stops
) -> None:
    """What was left of the part made ready, all of it in place by then, was taken for a
    handover's: someone who had only just joined read that taking the family over had stopped."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    left = there.on["relative"].next / "cleared"
    left.parent.mkdir()
    left.touch()
    relative = there.start("relative")
    await relative.sync()
    assert (await there.look("relative")).problem == ""


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps an open file where it is")
async def test_a_part_put_in_place_waits_for_a_program_looking_at_it(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An antivirus opens each new file for a moment, and Windows won't rename a folder with one
    open: joining was said to have failed, when a moment later nothing was in its way."""
    there = Everyone(tmp_path / "base", stops)
    keeper = await there.add("keeper", KEEPER, made_up_graph())
    await keeper.use_project(OUR_PROJECT)
    there.sign_in("keeper")
    await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
    await keeper.invite(Invite(email=RELATIVE))
    relative = await there.add("relative", RELATIVE)
    await relative.take_invitation(keeper.invitation().text())
    there.sign_in("relative")
    replace, looked = os.replace, set[str]()

    def looking(source: Any, target: Any) -> None:
        if Path(source).parent == relative.next and str(target) not in looked:
            looked.add(str(target))
            raise PermissionError(13, "The process cannot access the file")
        replace(source, target)

    monkeypatch.setattr(files, "_WAITS", (0.0,))
    monkeypatch.setattr(os, "replace", looking)
    await relative.join(JoinFamily(computer="the relative's computer"))
    assert looked
    assert (relative.broken, (await there.look("relative")).setup) == ("", "member")


async def test_the_family_comes_back_only_from_the_whole_record(
    tmp_path: Path, stops: Stops
) -> None:
    """A change set just sent, not listed yet: kept from without it, this computer would see the
    record go on past it, and stop, taking itself for one that was replaced."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    late = sorted(
        (item for item in there.cloud.items.values() if item.name.endswith(".chg")),
        key=lambda item: item.name,
    )[-2]
    del there.cloud.items[late.id]
    new = await there.add("new keeper", KEEPER)
    await new.use_project(OUR_PROJECT)
    there.sign_in("new keeper")
    there.shown["new keeper"] = there.shown["keeper"]
    with pytest.raises(RuleError) as still:
        await new.recover(Recover(code=there.shown["keeper"]))
    assert (still.value.code, new.setup) == ("still_arriving", None)
    there.cloud.items[late.id] = late
    await new.recover(Recover(code=there.shown["keeper"]))
    await there.rounds()
    del there.on["keeper"]
    await there.holds("new keeper", {"relative", "cousin", "laptop"})


async def test_relatives_follow_the_family_folder_that_went_furthest(
    tmp_path: Path, stops: Stops
) -> None:
    """A handover that stopped half-way in 0.9.3 left a family folder in the other's Drive, with
    the family as it was then, shared with everyone: nobody follows it when the family moves."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper, drive = there.on["keeper"], there.cloud.as_account(RELATIVE)
    assert keeper.setup is not None
    left = drive.create_folder(there.cloud.items[keeper.setup.folder].name, None)
    record = drive.create_folder("record", left.id)
    for path in sorted((keeper.local / "record").glob("*.chg")):
        drive.upload(path.name, record.id, path.read_bytes())
    drive.upload("family.json", left.id, (keeper.local / "family.json").read_bytes())
    drive.share(left.id, COUSIN)
    someone(there.families["keeper"].graph, HASSAN)["occupation"] = "Tailor"
    await there.rounds()
    await keeper.rebuild()
    await there.rounds()
    cousin = there.on["cousin"].setup
    assert cousin is not None
    assert cousin.folder == keeper.setup.folder
    drive.delete(left.id)
    await there.holds("keeper", {"relative", "cousin", "laptop"})


@pytest.mark.parametrize("copied", ["before a change", "just before the move", "and followed"])
async def test_a_relatives_own_copy_of_the_family_folder_catches_nobody(
    tmp_path: Path, stops: Stops, copied: str
) -> None:
    """Anyone in the family can copy the family folder into their own Drive, share it, and put a
    file in it whose name says it went further than any. The family folder moves: everyone
    follows the keeper's all the same; and a computer that did follow the copy, as an earlier
    version could, comes back."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper, drive = there.on["keeper"], there.cloud.as_account(RELATIVE)
    assert keeper.setup is not None

    async def goes_on() -> None:
        someone(there.families["keeper"].graph, HASSAN)["occupation"] = "Tailor"
        await there.rounds()

    if copied == "just before the move":
        await goes_on()
    copy = drive.create_folder(there.cloud.items[keeper.setup.folder].name, None)
    record = drive.create_folder("record", copy.id)
    for path in sorted((there.on["relative"].local / "record").glob("*.chg")):
        drive.upload(path.name, record.id, path.read_bytes())
    drive.upload("99999999-0badf00d.chg", record.id, b"AFFF nothing the keeper wrote" * 9)
    drive.upload("family.json", copy.id, (keeper.local / "family.json").read_bytes())
    for email in (COUSIN, KEEPER):
        drive.share(copy.id, email)
    if copied != "just before the move":
        await goes_on()
    if copied == "and followed":
        cousin = there.on["cousin"]
        assert cousin.setup is not None
        cousin.setup.folder = copy.id
        cousin._save_setup()
        (cousin.dir / "mirror.json").unlink()
        there.start("cousin")
        someone(there.families["keeper"].graph, HASSAN)["occupation"] = "Baker"
    else:
        await keeper.rebuild()
    await there.rounds()
    for who in ("cousin", "laptop"):
        setup = there.on[who].setup
        assert setup is not None
        assert setup.folder == keeper.setup.folder, who
    drive.delete(copy.id)
    await there.holds("keeper", {"relative", "cousin", "laptop"})


async def test_the_old_folder_goes_to_the_bin_at_a_later_round(
    tmp_path: Path, stops: Stops
) -> None:
    """Drive said no as the family folder was rebuilt beside it, or the app ended just then:
    relatives read it until it's gone."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper = there.on["keeper"]
    there.cloud.failing = {"trash"}
    await keeper.rebuild()
    assert (await keeper.status()).old_folder_left
    there.cloud.failing = set()
    await there.rounds()
    assert not (await keeper.status()).old_folder_left
    await there.holds("keeper", {"relative", "cousin", "laptop"})


async def test_an_offer_withdrawn_while_the_family_goes_up_isnt_taken(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The family going up to the new keeper's Drive takes a while: the old keeper thinks better
    of it meanwhile, and goes on. It keeps the family, and what it changed since stays."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper, relative = there.on["keeper"], there.on["relative"]
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    real = relative._new_family_folder

    async def meanwhile(*given: Any) -> Any:
        made = await real(*given)
        await keeper.withdraw()
        someone(there.families["keeper"].graph, HASSAN)["occupation"] = "Tailor"
        await keeper.sync()
        return made

    monkeypatch.setattr(relative, "_new_family_folder", meanwhile)
    with pytest.raises(RuleError) as gone:
        await relative.accept()
    assert gone.value.code == "no_offer"
    await there.rounds()
    assert someone(there.families["relative"].graph, HASSAN)["occupation"] == "Tailor"
    await there.holds("keeper", {"relative", "cousin", "laptop"})


async def test_nothing_changes_on_the_old_keepers_computer_as_the_family_leaves_it(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While its part is put away it had none, and passed for a computer with no family folder:
    what was changed there in that second was lost as the family arrived from its new keeper."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    keeper, relative = there.on["keeper"], there.on["relative"]
    await keeper.offer(OfferFamily(device=device_of(relative), after="contributor"))
    await relative.sync()
    await relative.accept()
    seen: list[bool] = []
    real = shutil.rmtree

    def looked(path: Path, *given: Any, **more: Any) -> None:
        if Path(path) == keeper.local:
            seen.append(keeper.offering)
        real(path, *given, **more)

    monkeypatch.setattr(shutil, "rmtree", looked)
    await keeper.sync()
    assert seen
    assert all(seen)
    assert not keeper.offering
    assert not keeper.editing  # a relative's computer now


async def test_a_file_in_use_only_puts_the_handover_off(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another program has one of the relative's files open just as this computer's part as the
    keeper is put in place of it: said, tried again, and never left as neither."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    await there.on["keeper"].offer(OfferFamily(device=device_of(there.on["relative"])))
    relative = there.on["relative"]
    used, real = relative.local / "family.json", shutil.rmtree

    def in_use(path: Any, *given: Any, **more: Any) -> None:
        if Path(path) == used.parent and used.is_file():
            raise PermissionError(13, "The process cannot access the file", str(used))
        real(path, *given, **more)

    monkeypatch.setattr(shutil, "rmtree", in_use)
    await relative.sync()
    await relative.accept()
    status = await there.look("relative")
    assert (status.broken, status.problem, status.may_leave) == (True, UNFINISHED, False)
    there.start("relative")  # nor does starting again get past it
    await there.on["relative"].sync()
    assert (await there.look("relative")).problem == UNFINISHED
    monkeypatch.setattr(shutil, "rmtree", real)
    await there.rounds()
    await there.holds("relative", {"keeper", "cousin", "laptop"})


# --- The old keeper's computer, back after a while -----------------------------------------------


async def test_the_old_computer_never_rebuilds_a_family_another_keeps(
    tmp_path: Path, stops: Stops
) -> None:
    """Brought back on a new computer with the recovery code, which then rebuilt the family
    folder: the old computer sees its folder gone, and mustn't be asked to make it again."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    old = there.on.pop("keeper")
    new = await there.add("new keeper", KEEPER)
    await new.use_project(OUR_PROJECT)
    there.sign_in("new keeper")
    await new.recover(Recover(code=there.shown["keeper"]))
    await new.rebuild()
    await old.sync()
    status = await old.status()
    assert (status.replaced, status.lost, status.problem) == (True, False, REPLACED)
    with pytest.raises(RuleError) as refused:
        await old.rebuild()
    assert refused.value.code == "replaced"
    there.shown["new keeper"] = there.shown["keeper"]
    await there.holds("new keeper", {"relative", "cousin", "laptop"})


async def test_two_computers_brought_back_at_once_leave_one_keeper(
    tmp_path: Path, stops: Stops
) -> None:
    """The same recovery code used on two new computers at the same moment, neither having heard
    of the other: one keeps the family, and the other stops by itself."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    del there.on["keeper"]
    for who in ("one", "other"):
        new = await there.add(who, KEEPER)
        await new.use_project(OUR_PROJECT)
        there.sign_in(who)
        there.shown[who] = there.shown["keeper"]
        await new.recover(Recover(code=there.shown[who]))
        if who == "one":  # what it wrote, not listed yet when the other looks
            word = max((new.local / "record").glob("*.chg"))
            [id] = [id for id, item in there.cloud.items.items() if item.name == word.name]
            late = there.cloud.items.pop(id)
    there.cloud.items[late.id] = late
    await there.rounds()
    [stopped] = [who for who in ("one", "other") if (await there.on[who].status()).replaced]
    assert there.on.pop(stopped).problem == REPLACED
    await there.holds("one" if stopped == "other" else "other", {"relative", "cousin", "laptop"})


async def test_two_keepers_publishing_at_once_leave_one_keeper(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keeper brought back on a new computer just as the old one, still running, publishes a
    change of its own: the new one keeps the family, the old one stops by itself, and nobody is
    left behind on what didn't go on."""
    base = Everyone(tmp_path / "base", stops)
    await base.joined()
    new = await base.add("new keeper", KEEPER)
    await new.use_project(OUR_PROJECT)
    base.sign_in("new keeper")
    base.shown["new keeper"] = base.shown["keeper"]
    met, loop = 0, asyncio.get_running_loop()
    for name in ("pull", "push"):  # just before the old one looks, and just before it sends
        there = base.copy(tmp_path / f"at the {name}")
        old, coming = there.on["keeper"], there.on["new keeper"]
        assert old.mirror is not None
        someone(there.families["keeper"].graph, HASSAN)["occupation"] = "Tailor"
        real, asked = getattr(old.mirror, name), asyncio.Event()

        def meanwhile(
            *given: Any, real: Any = real, asked: asyncio.Event = asked, **more: Any
        ) -> Any:
            if not asked.is_set():
                loop.call_soon_threadsafe(asked.set)
                asyncio.run_coroutine_threadsafe(back(), loop).result()
            return real(*given, **more)

        async def back(coming: FamilyFolder = coming, there: Everyone = there) -> None:
            await coming.recover(Recover(code=there.shown["keeper"]))

        monkeypatch.setattr(old.mirror, name, meanwhile)
        await old.sync()
        met += asked.is_set()
        await there.on["relative"].sync()  # it may read what doesn't go on
        await there.rounds()
        status = await there.on["keeper"].status()
        assert (status.replaced, status.problem) == (True, REPLACED), name
        del there.on["keeper"]
        await there.holds("new keeper", {"relative", "cousin", "laptop"})
    assert met == 2


async def test_the_family_goes_out_again_after_what_changed_nobody_came_in(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same, but what the old one published is only someone's role: nothing in the family
    to bring in. The new one still waited for it, and would have published nothing more."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    coming = await there.add("new keeper", KEEPER)
    await coming.use_project(OUR_PROJECT)
    there.sign_in("new keeper")
    there.shown["new keeper"] = there.shown["keeper"]
    old, loop = there.on["keeper"], asyncio.get_running_loop()
    assert old.mirror is not None
    real, met = old.mirror.push, asyncio.Event()

    def meanwhile(*given: Any, **more: Any) -> Any:
        if not met.is_set():
            loop.call_soon_threadsafe(met.set)
            asyncio.run_coroutine_threadsafe(
                coming.recover(Recover(code=there.shown["keeper"])), loop
            ).result()
        return real(*given, **more)

    monkeypatch.setattr(old.mirror, "push", meanwhile)
    cousin = device_of(there.on["cousin"])
    with contextlib.suppress(RuleError):  # it may hear at once that it was replaced
        await old.change_role(ChangeRole(device=cousin, role="viewer"))
    assert met.is_set()
    await there.rounds()
    assert (await old.status()).replaced
    del there.on["keeper"]
    assert not (await coming.status()).coming_back
    await there.holds("new keeper", {"relative", "laptop"})
