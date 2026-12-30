"""What one part of the family folder's work leaves for another: a round at a time, whoever
asked for it; what's said while it's true, and until it's been seen; and Drive's "not found",
taken for what it's about. Names are the fictional family's."""

from __future__ import annotations

import asyncio
import errno
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from ancestree.domain.familyfolder import Admit, ChangeRole, Invite, JoinFamily, OfferFamily
from ancestree.exchange import backup, restore
from ancestree.familyfolder import entries, mirror
from ancestree.familyfolder.computers import Keeper
from ancestree.familyfolder.drive import DriveError
from ancestree.familyfolder.seals import Kind, seal
from ancestree.services import familyfolder
from ancestree.services.familyfolder import FILES_BACK, GAVE_WAY, IN_USE, LATE, UNFINISHED
from ancestree.storage.files import read_when_free
from tests.unit.test_familyfolder_crossing import AUNT, brought_back, everyone
from tests.unit.test_familyfolder_service import (
    HASSAN,
    KEEPER,
    RELATIVE,
    SITI,
    device_of,
    someone,
)
from tests.unit.test_familyfolder_stopped import EndedError, Stops, stops

__all__ = ["stops"]  # the fixture

pytestmark = pytest.mark.anyio


async def test_turning_the_family_down_waits_for_the_round_under_way(
    tmp_path: Path, stops: Stops
) -> None:
    """Its round ran beside the one that comes every minute: both sent the same things and wrote
    the same files at once, and one of them failed."""
    there = await everyone(tmp_path, stops)
    relative = there.on["relative"]
    await there.on["keeper"].offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    under_way, most, one_round = 0, 0, relative._round

    async def counted() -> None:
        nonlocal under_way, most
        under_way += 1
        most = max(most, under_way)
        try:
            await one_round()
        finally:
            under_way -= 1

    relative._round = counted  # type: ignore[method-assign]
    await asyncio.gather(relative.decline(), relative.sync())
    assert most == 1
    assert (await relative.status()).problem == ""


@pytest.mark.parametrize("lost", [False, True])
async def test_a_keeper_back_with_its_code_isnt_replaced_by_an_old_folder_of_its_own(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch, lost: bool
) -> None:
    """A rebuild that stopped half-way left a second family folder in the keeper's Drive, and
    then the computer was lost. Back on a new one with the recovery code, it wrote none of what
    was published before; so that folder, asked about as the family folder is made again, or
    can't be found, passed for another keeper's: this one stopped for good, and nobody kept the
    family."""
    there = await everyone(tmp_path, stops)
    keeper = there.on["keeper"]
    made = keeper._new_family_folder

    async def ended(*given: Any) -> Any:
        await made(*given)
        raise EndedError

    monkeypatch.setattr(keeper, "_new_family_folder", ended)
    with pytest.raises(EndedError):
        await keeper.rebuild()
    keeper = there.start("keeper")
    someone(there.families["keeper"].graph, HASSAN)["occupation"] = "Tailor"
    await there.rounds()
    del there.on["keeper"]
    new = await brought_back(there)
    await there.rounds()
    if lost:
        assert new.setup is not None
        there.cloud.as_account(KEEPER).delete(new.setup.folder)
        await new.sync()
        status = await new.status()
        assert (status.replaced, status.lost) == (False, True)
    await new.rebuild()
    await there.rounds()
    await there.holds("new keeper", {"relative", "cousin", "laptop"})


async def test_a_keeper_back_with_its_code_puts_back_what_was_there_before(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keeper came back with the recovery code, and wrote none of what was in the family
    folder before. A few of those files were deleted in Drive, and nobody ever put them back: a
    relative who hadn't read as far had nothing new any more, with nothing said on any computer,
    and a photo never came to whoever joined next."""
    there = await everyone(tmp_path, stops)
    cousin = there.on.pop("cousin")  # off for a while
    for occupation in ("Tailor", "Retired tailor"):
        someone(there.families["keeper"].graph, HASSAN)["occupation"] = occupation
        await there.rounds()
    del there.on["keeper"]
    new = await brought_back(there)
    await there.rounds()
    assert new.setup is not None
    assert cousin.computer is not None
    folder, applied = new.setup.folder, cousin.computer.applied
    gone = {
        path: item.data
        for item in there.cloud.items.values()
        if there.cloud.inside(item, folder)
        and (path := there.cloud.path(item.id)).split("/")[1] in ("record", "files")
        and not item.folder
    }
    assert any(f"/{applied + 1:08d}-" in path for path in gone)
    drive = there.cloud.as_account(KEEPER)
    for path in gone:
        drive.delete(there.cloud.find(path).id)
    monkeypatch.setattr(mirror, "GONE_AFTER", 0.0)  # minutes, as Drive can be slow to list one
    await there.rounds(3)
    back = {there.cloud.path(item.id): item.data for item in there.cloud.items.values()}
    assert {path: back.get(path) for path in gone} == gone
    there.on["cousin"] = cousin
    await there.rounds()
    assert someone(there.families["cousin"].graph, HASSAN)["occupation"] == "Retired tailor"
    await there.holds("new keeper", {"relative", "cousin", "laptop"})


@pytest.mark.parametrize("who", ["relative", "laptop"])
@pytest.mark.parametrize("how", ["gone", "zeroes"])
async def test_a_photo_lost_with_its_copy_comes_again_from_drive(
    tmp_path: Path, stops: Stops, who: str, how: str
) -> None:
    """A photo, and its sealed copy in this computer's copy of the family folder. The keeper's
    own laptop took what's in the keeper's Drive for its own, and never fetched it again; and on
    any computer a copy that didn't check out stopped every round, so nothing new arrived."""
    there = await everyone(tmp_path, stops)
    folder, theirs = there.on[who], there.families[who]
    portrait = theirs.data_dir / "people" / HASSAN / "photos" / "portrait.jpg"
    photo = portrait.read_bytes()
    for lost in (portrait, *(folder.local / "files").glob("*.bin")):
        if how == "gone" and lost != portrait:
            lost.unlink()
        else:
            lost.write_bytes(bytes(lost.stat().st_size))  # as a power cut leaves a file
    someone(there.families["keeper"].graph, SITI)["occupation"] = "Nurse"
    await there.rounds(3)
    status = await folder.status()
    assert (status.through, status.trouble, status.problem) == (True, "", FILES_BACK)
    assert portrait.read_bytes() == photo
    assert someone(theirs.graph, SITI)["occupation"] == "Nurse"


async def test_a_photo_waiting_for_the_keeper_is_sealed_again_if_its_copy_is_lost(
    tmp_path: Path, stops: Stops
) -> None:
    """A relative gave a photo, which waits for the keeper: its sealed copy is on that computer
    alone. Lost there, to a cleaner say, it was never made again, as its name was remembered;
    and nothing new arrived there any more: "Photos and stories are still arriving"."""
    there = await everyone(tmp_path, stops)
    folder, theirs = there.on["relative"], there.families["relative"]
    before = set((folder.local / "files").glob("*.bin"))
    portrait = theirs.data_dir / "people" / SITI / "photos" / "portrait.jpg"
    portrait.parent.mkdir(parents=True)
    portrait.write_bytes(b"a photo of Siti, by a relative")
    await folder.sync()
    (own,) = set((folder.local / "files").glob("*.bin")) - before
    own.unlink()
    someone(there.families["keeper"].graph, SITI)["occupation"] = "Nurse"
    await there.rounds(3)
    status = await folder.status()
    assert (status.through, status.trouble, status.problem) == (True, "", "")
    assert someone(theirs.graph, SITI)["occupation"] == "Nurse"
    assert portrait.read_bytes() == b"a photo of Siti, by a relative"


@pytest.mark.parametrize("who", ["relative", "laptop"])
async def test_a_computer_that_takes_the_family_passes_on_no_damaged_copy(
    tmp_path: Path, stops: Stops, who: str
) -> None:
    """A photo's sealed copy, damaged on the computer the family was handed to: it went to the
    new family folder as it was, and no computer that hadn't the photo had the family again."""
    there = await everyone(tmp_path, stops)
    folder = there.on[who]
    await there.on["keeper"].offer(OfferFamily(device=device_of(folder), after="contributor"))
    await folder.sync()
    copies = [*(folder.local / "files").glob("*.bin"), *(folder.local / "record").glob("*.chg")]
    whole = {copy.name: copy.read_bytes() for copy in copies}
    for copy in copies:
        copy.write_bytes(bytes(copy.stat().st_size))
    await folder.accept()
    await there.rounds()
    kept = {copy.name: copy.read_bytes() for copy in folder.local.rglob("*") if copy.is_file()}
    assert {name: kept[name] for name in whole} == whole
    await there.holds(who, {"keeper", "relative", "cousin", "laptop"} - {who})


async def test_something_deleted_in_a_relatives_own_folder_isnt_the_family_folder_gone(
    tmp_path: Path, stops: Stops
) -> None:
    """A relative tidied their Drive, and deleted what was in the folder AncesTree made there
    for what they send. Nothing they changed went out any more, and they were told that their
    keeper no longer shared the family folder with them, and to leave it."""
    there = await everyone(tmp_path, stops)
    relative, theirs = there.on["relative"], there.families["relative"].graph
    someone(theirs, SITI)["nickname"] = "Siti"
    await there.rounds()
    [inbox] = [
        item.id
        for item in there.cloud.items.values()
        if (item.name, item.owner) == ("inbox", RELATIVE)
    ]
    there.cloud.as_account(RELATIVE).delete(inbox)
    someone(theirs, SITI)["nickname"] = "Cik Siti"
    await relative.sync()
    assert (await relative.status()).problem == ""
    await there.rounds()
    [waiting] = (await there.on["keeper"].status()).changes
    assert (waiting.device, waiting.proposal) == (device_of(relative), 2)
    await there.holds("keeper", {"relative", "cousin", "laptop"})


async def test_a_file_gone_from_drive_isnt_the_family_folder_gone(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drive says "not found" of one file, deleted since it was listed: the keeper was told the
    whole family folder was lost, and asked to rebuild it."""
    there = await everyone(tmp_path, stops)
    keeper = there.on["keeper"]
    assert keeper.mirror is not None
    real = keeper.mirror.push

    def gone() -> int:
        raise DriveError(404, "File not found: id0123.")

    monkeypatch.setattr(keeper.mirror, "push", gone)
    await keeper.sync()
    status = await keeper.status()
    assert (status.lost, status.trouble, status.through) == (False, "problem", False)
    monkeypatch.setattr(keeper.mirror, "push", real)
    await keeper.sync()
    assert (await keeper.status()).problem == ""


async def test_the_family_handed_over_isnt_said_to_be_offered_still(
    tmp_path: Path, stops: Stops
) -> None:
    """The round that hears the family was taken makes this computer a relative's; and it went
    on saying "Offered to them: nothing is kept here until they answer" for another minute,
    beside "You handed the family over"."""
    there = await everyone(tmp_path, stops)
    keeper, relative = there.on["keeper"], there.on["relative"]
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    await relative.accept()
    keeper.nudged.clear()
    await keeper.sync()
    status = await keeper.status()
    assert (status.setup, status.problem) == ("member", "")
    assert status.handed is not None
    assert keeper.nudged.is_set()  # its first round as a relative's comes at once


async def test_what_the_old_computer_published_too_late_is_said_until_its_seen(
    tmp_path: Path, stops: Stops
) -> None:
    """The old computer published something just as the keeper came back on a new one, which had
    gone on by the time it was found: left out, and the keeper told to look at it there. The next
    round, within the minute, took those words away, and nobody would have known."""
    there = await everyone(tmp_path, stops)
    before = set(there.cloud.items)
    for occupation in ("Tailor", "Retired tailor"):
        someone(there.families["keeper"].graph, HASSAN)["occupation"] = occupation
        await there.on["keeper"].sync()
    late = {id: there.cloud.items.pop(id) for id in set(there.cloud.items) - before}
    del there.on["keeper"]
    new = await brought_back(there)
    someone(there.families["new keeper"].graph, SITI)["occupation"] = "Nurse"
    await new.sync()
    there.cloud.items |= late  # not listed until now
    for _ in range(3):
        await new.sync()
        status = await new.status()
        assert (status.replaced, status.through, status.problem) == (False, True, LATE)
    there.start("new keeper")
    await there.holds("new keeper", {"relative", "cousin", "laptop"})


async def test_an_offer_turned_down_is_said_until_its_seen(tmp_path: Path, stops: Stops) -> None:
    """The keeper was told so for one round: a minute later the offer had gone without a word.
    And it can offer the family to someone else at once, which "isn't in step" had stopped."""
    there = await everyone(tmp_path, stops)
    keeper, relative = there.on["keeper"], there.on["relative"]
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    await relative.decline()
    for _ in range(3):
        await keeper.sync()
        said = (await keeper.status()).problem
        assert said == "relative's computer turned down the family: you keep it, as before."
    await keeper.offer(OfferFamily(device=device_of(there.on["cousin"])))
    await keeper.withdraw()
    assert (await keeper.status()).problem == ""


async def test_nothing_changes_here_while_a_new_part_waits_to_be_put_in_place(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The family was taken, and another program has one of the old keeper's files open: until
    it's let go, that computer passed for one with no family folder, and what was changed there
    was lost as the family arrived from its new keeper."""
    there = await everyone(tmp_path, stops)
    keeper, relative = there.on["keeper"], there.on["relative"]
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    await relative.accept()
    used, real = keeper.local, shutil.rmtree

    def in_use(path: Any, *given: Any, **more: Any) -> None:
        if Path(path) == used:
            raise PermissionError(13, "The process cannot access the file", str(used))
        real(path, *given, **more)

    monkeypatch.setattr(shutil, "rmtree", in_use)
    await keeper.sync()
    assert (keeper.broken, keeper.editing, keeper.proposing) == (UNFINISHED, False, False)
    keeper = there.start("keeper")
    assert (keeper.broken, keeper.editing) == (UNFINISHED, False)
    monkeypatch.setattr(shutil, "rmtree", real)
    await there.rounds()
    assert keeper.proposing
    await there.holds("relative", {"keeper", "cousin", "laptop"})


async def test_nothing_changes_here_while_its_setup_is_in_use(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another program has setup.json open as AncesTree starts, a backup program say: until it's
    let go, a relative's computer passed for one with no family folder, where everything may be
    changed: a viewer's changes would have given way to the keeper's family unsaid."""
    there = await everyone(tmp_path, stops)
    assert not there.on["relative"].editing

    def in_use(path: Path) -> str:
        if path.name == "setup.json":
            raise PermissionError(13, "The process cannot access the file", str(path))
        return read_when_free(path)

    monkeypatch.setattr("ancestree.services.familyfolder.read_when_free", in_use)
    relative = there.start("relative")
    assert (relative.setup, relative.broken, relative.editing) == (None, IN_USE, False)
    monkeypatch.setattr("ancestree.services.familyfolder.read_when_free", read_when_free)
    await relative.sync()
    assert (relative.broken, relative.editing, relative.proposing) == ("", False, True)


async def test_a_computer_signed_out_doesnt_say_its_in_step(tmp_path: Path, stops: Stops) -> None:
    """Signed out of Google in Settings, it kept nothing in step any more; the icon by the clock
    went on saying "in step at" the last time, for as long as AncesTree ran."""
    there = await everyone(tmp_path, stops)
    relative, told = there.on["relative"], list[tuple[bool, bool]]()
    relative._on_round = lambda folder: told.append((folder.went_through, folder.drive is None))
    await relative.sync()
    await relative.sign_out()
    await relative.sync()
    assert told == [(True, False), (False, True), (False, True)]
    status = await relative.status()
    assert (status.through, status.problem != "") == (False, True)


async def test_nothing_is_said_of_a_family_folder_once_its_left(
    tmp_path: Path, stops: Stops
) -> None:
    """The laptop helped the keeper, and had photos put back. Out of the family folder, it went
    on saying so, though it takes part in none, until AncesTree started again; and joining once
    more, it showed whom it could let in, though it was waiting to be let in itself."""
    there = await everyone(tmp_path, stops, helper=True)
    keeper, laptop = there.on["keeper"], there.on["laptop"]
    portrait = laptop.ctx.data_dir / "people" / HASSAN / "photos" / "portrait.jpg"
    portrait.write_bytes(bytes(portrait.stat().st_size))  # as a power cut leaves a file
    await laptop.sync()
    assert (await laptop.status()).problem == FILES_BACK
    await laptop.leave()
    status = await laptop.status()
    assert (status.setup, status.problem, status.through) == (None, "", False)
    await laptop.take_invitation(keeper.invitation().text())
    there.sign_in("laptop")
    await laptop.join(JoinFamily(computer="Pak Hassan's laptop"))
    status = await laptop.status()
    assert (status.role, status.helping) == ("waiting", None)


@pytest.mark.parametrize("joins", ["after a change", "before one"])
async def test_someone_invited_before_the_family_folder_moved_asks_at_the_new_one(
    tmp_path: Path, stops: Stops, joins: str
) -> None:
    """The keeper moved the family folder to another Google account, and the old one is still in
    the first, for them to delete. Someone invited before found that one first, and asked to join
    there: they waited, and the keeper saw nobody asking."""
    there = await everyone(tmp_path, stops)
    keeper = there.on["keeper"]
    await keeper.invite(Invite(email=AUNT))
    await keeper.move_account()
    there.accounts["keeper"] = "new-keeper@example.com"
    there.sign_in("keeper")
    keeper = there.start("keeper")  # the sign-in it moved from is forgotten: nothing is binned
    assert keeper.setup is not None
    old = there.cloud.items[keeper.setup.folder]
    old.shared["new-keeper@example.com"] = "reader"  # so it can see who was invited
    await keeper.rebuild()
    assert (await keeper.status()).old_folder_left
    aunt = await there.add("aunt", AUNT)
    for step in ("change", "join") if joins == "after a change" else ("join", "change"):
        if step == "change":
            someone(there.families["keeper"].graph, HASSAN)["occupation"] = "Tailor"
            await keeper.sync()
        else:
            await aunt.take_invitation(keeper.invitation().text())
            there.sign_in("aunt")
            await aunt.join(JoinFamily(computer="Mak Su's laptop"))
    if joins == "before one":  # the two were alike then: it looks again as it starts
        aunt = there.start("aunt")
        await aunt.sync()
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await aunt.sync()
    assert (await aunt.status()).problem == ""
    assert someone(there.families["aunt"].graph, HASSAN)["occupation"] == "Tailor"


async def test_a_relatives_folder_with_the_familys_id_isnt_joined_for_its_longer_record(
    tmp_path: Path, stops: Stops
) -> None:
    """Every relative knows the family's id, and can share a folder of their own that has it, with
    a record as long as they like. Weighed by that, theirs was the one a newcomer joined."""
    there = await everyone(tmp_path, stops)
    keeper = there.on["keeper"]
    await keeper.invite(Invite(email=AUNT))
    assert keeper.setup is not None
    family = there.cloud.items[keeper.setup.folder]
    assert isinstance(keeper.computer, Keeper)
    id_ = keeper.computer.family
    theirs, _ = Keeper.start(tmp_path / "made", tmp_path / "made-data", "Hassan", id_)
    drive = there.cloud.as_account(RELATIVE)
    made = drive.create_folder(family.name, None)
    drive.upload("family.json", made.id, (theirs.folder / "family.json").read_bytes())
    longer = seal(Kind.RECORD, "record/99", b"{}", theirs.sign, None)
    drive.upload("00000099-abcdef01.chg", drive.create_folder("record", made.id).id, longer)
    drive.share(made.id, AUNT, "reader")

    aunt = await there.add("aunt", AUNT)
    await aunt.take_invitation(keeper.invitation().text())
    there.sign_in("aunt")
    await aunt.join(JoinFamily(computer="Mak Su's laptop"))

    assert aunt.setup is not None
    assert aunt.setup.folder == family.id


@pytest.mark.parametrize("again", [False, True])
async def test_a_computer_made_a_viewer_takes_the_keepers_family_however_long_it_takes(
    tmp_path: Path, stops: Stops, again: bool
) -> None:
    """What it changed as a contributor was backed up, and was to give way to the keeper's
    family. The round that did so couldn't finish, for a full disk, say; the next had forgotten,
    and that computer kept what it had changed for good, though nobody else has it."""
    there = await everyone(tmp_path, stops)
    relative, theirs = there.on["relative"], there.families["relative"]
    relative.ctx.backups.mkdir(parents=True, exist_ok=True)
    someone(theirs.graph, SITI)["nickname"] = "Siti"
    await there.on["keeper"].change_role(ChangeRole(device=device_of(relative), role="viewer"))

    async def full(*_: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    restore, relative._restore = relative._restore, full
    await relative.sync()
    status = await relative.status()
    assert (status.role, status.through) == ("viewer", False)
    if again:
        relative = there.start("relative")
    else:
        relative._restore = restore
    await relative.sync()
    assert "nickname" not in someone(theirs.graph, SITI)
    status = await relative.status()
    assert status.problem == GAVE_WAY
    assert status.role_changed is not None
    assert status.role_changed.backup
    made = len(theirs.restores)
    await relative.sync()
    assert len(theirs.restores) == made  # once


async def test_offered_to_someone_else_before_hearing_the_first_took_it(
    tmp_path: Path, stops: Stops
) -> None:
    """The relative took the family, and their computer went off before it could say so; the
    keeper, hearing nothing, withdrew the offer and made it to the cousin. The old keeper's
    computer came back under the identity it had offered the cousin, which nobody had let in: it
    waited to be let in for ever, and the new keeper saw nobody asking."""
    there = await everyone(tmp_path, stops)
    keeper, relative = there.on["keeper"], there.on["relative"]
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()

    async def off() -> None:
        relative.problem = "No internet"

    one_round, relative._in_step = relative._in_step, off  # type: ignore[method-assign]
    await relative.accept()
    relative._in_step = one_round  # type: ignore[method-assign]
    await keeper.withdraw()
    await keeper.offer(OfferFamily(device=device_of(there.on["cousin"])))
    await there.look("relative")
    await there.rounds(3)
    status = await keeper.status()
    assert (status.setup, status.role, status.problem) == ("member", "trusted", "")
    await there.holds("relative", {"keeper", "cousin", "laptop"})


async def test_a_folder_that_cant_be_shared_isnt_made_again_every_minute(
    tmp_path: Path, stops: Stops
) -> None:
    """A relative's own folder is made again when it's gone, and shared with the keeper. While
    Drive wouldn't share it, each round made one more: an empty folder a minute in their Drive."""
    there = await everyone(tmp_path, stops)
    relative = there.on["relative"]
    assert relative.setup is not None
    there.cloud.as_account(RELATIVE).delete(relative.setup.own_folder)
    there.cloud.failing.add("share")
    for _ in range(5):
        await relative.sync()
    theirs = [item for item in there.cloud.items.values() if item.owner == RELATIVE]
    assert theirs == []
    there.cloud.failing.clear()
    await there.rounds()
    await there.holds("keeper", {"relative", "cousin", "laptop"})


async def test_what_went_with_someone_taken_out_is_said_though_the_round_stopped(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keeper took out someone the relative had changed. Their computer took the family in,
    and the round stopped just after, a file of its own being in use. The next found nothing of
    theirs any more, and nothing to say: what they had changed went without a word."""
    there = await everyone(tmp_path, stops)
    keeper, relative = there.on["keeper"], there.on["relative"]
    await there.rounds()
    someone(there.families["relative"].graph, SITI)["nickname"] = "Siti"
    family = there.families["keeper"].graph
    family["people"] = [person for person in family["people"] if person["id"] != SITI]
    await keeper.sync()

    def in_use(*_: Any) -> None:
        raise PermissionError(13, "The process cannot access the file")

    monkeypatch.setattr(relative, "_sent_on", in_use)
    await relative.sync()
    assert not (await relative.status()).through
    monkeypatch.undo()
    await relative.sync()
    status = await relative.status()
    assert status.through
    assert "Your keeper has taken out Siti binti Hassan" in status.problem


async def test_what_a_new_viewer_writes_while_the_family_is_on_its_way_is_kept(
    tmp_path: Path, stops: Stops
) -> None:
    """What it had changed was backed up as it was made a viewer, but the keeper's family couldn't
    come in yet. Words written until it did, as a viewer may, went as it came, and were in no
    backup."""
    there = await everyone(tmp_path, stops)
    relative, theirs = there.on["relative"], there.families["relative"]
    relative.ctx.backups.mkdir(parents=True, exist_ok=True)
    story, kept = (
        there.families[who].data_dir / "people" / HASSAN / "biography.md"
        for who in ("relative", "keeper")
    )
    kept.write_text("His story.\n", encoding="utf-8")
    await there.rounds()
    someone(theirs.graph, SITI)["nickname"] = "Siti"
    await there.on["keeper"].change_role(ChangeRole(device=device_of(relative), role="viewer"))

    async def full(*_: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    restore, relative._restore = relative._restore, full
    await relative.sync()
    assert relative.sending  # its words, from here on
    said = "\n## What people say\n\n> I remember him.\n\n\u2014 Ali <!-- said 0000000a -->\n"
    story.write_text("His story.\n" + said, encoding="utf-8")
    relative._restore = restore
    await relative.sync()
    assert story.read_text(encoding="utf-8") == "His story.\n"
    assert theirs.restores[-1]["backup_first"]  # just before the family took their place
    assert (await relative.status()).problem == GAVE_WAY


async def test_what_a_mac_leaves_in_a_folder_looked_into_never_travels(
    tmp_path: Path, stops: Stops
) -> None:
    """The guide says where AncesTree keeps the family, and the Mac's Finder leaves a file in each
    folder it's shown. With one in `people`, no round went through on that Mac any more; and with
    one in someone's own folder, the keeper was sent a change with nothing in it to review."""
    there = await everyone(tmp_path, stops)
    relative = there.on["relative"]
    for whose in ("keeper", "relative"):
        people = there.families[whose].data_dir / "people"
        for shown in (people, people / HASSAN):
            (shown / ".DS_Store").write_bytes(b"\0\0\0\1Bud1, " + whose.encode())
    (there.families["cousin"].data_dir / "people" / "desktop.ini").write_bytes(b"[.ShellClassInfo]")
    await there.rounds()
    for folder in there.on.values():
        assert (await folder.status()).problem == ""
    assert (await there.on["keeper"].status()).changes == []
    assert relative.computer is not None
    assert not [key for key in relative.computer.state["people"] if "DS_Store" in key]
    await there.holds("keeper", {"relative", "cousin", "laptop"})


async def test_a_macs_file_an_earlier_version_sent_everyone_is_taken_out(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A keeper on a Mac sent it with the family until now: it stops nobody's computer, and goes
    from the family folder without a word."""
    there = await everyone(tmp_path, stops)
    keeper = there.on["keeper"]
    people = there.families["keeper"].data_dir / "people"
    for folder in (people, people / HASSAN):
        (folder / ".DS_Store").write_bytes(b"\0\0\0\1Bud1")
    with monkeypatch.context() as earlier:
        earlier.setattr(entries, "_someones", lambda key: key.startswith("file/people/"))
        earlier.setattr(familyfolder, "lost_files", lambda *_: [])
        await keeper.sync()
        assert isinstance(keeper.computer, Keeper)
        assert "file/people/.DS_Store" in keeper.computer.state["people"]
    await there.rounds()
    for whose, computer in there.on.items():
        assert (await computer.status()).problem == "", whose
        assert computer.computer is not None
        assert not [key for key in computer.computer.state["people"] if "DS_Store" in key], whose
    assert (await keeper.status()).changes == []
    await there.holds("keeper", {"relative", "cousin", "laptop"})


@pytest.mark.parametrize("whose", ["keeper", "relative"])
async def test_a_file_put_beside_everyones_folders_stops_no_round(
    tmp_path: Path, stops: Stops, whose: str
) -> None:
    """A note put by hand in `people` itself, in nobody's folder: no round went through again on
    any computer that had it; and once it had come from the keeper, everyone else's sent word of a
    change with nothing in it."""
    there = await everyone(tmp_path, stops)
    (there.families[whose].data_dir / "people" / "notes.txt").write_text("Ask Mak Long.")
    await there.rounds()
    for folder in there.on.values():
        assert (await folder.status()).problem == ""
    assert (await there.on["keeper"].status()).changes == []
    assert (there.families[whose].data_dir / "people" / "notes.txt").exists()
    await there.holds("keeper", {"relative", "cousin", "laptop"})


@pytest.mark.parametrize("whose", ["keeper", "relative"])
async def test_a_macs_paper_whose_name_windows_cant_have_stops_nobody(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch, whose: str
) -> None:
    """ "Birth: Hassan.pdf", put on a Mac in his folder: no computer took the family in from that
    keeper any more, and a relative's own took in nothing more itself. It has the name a backup
    gives it. "#" is the ":" here, which a file can't be tried with on Windows."""
    monkeypatch.setattr(restore, "_SAFE_PART", re.compile(r"^[^#/]+$"))
    monkeypatch.setattr(backup, "_NOT_IN_NAMES", re.compile("#"))
    there = await everyone(tmp_path, stops)
    his = {who: family.data_dir / "people" / HASSAN for who, family in there.families.items()}
    his[whose].mkdir(parents=True, exist_ok=True)
    (his[whose] / "Birth# Hassan.pdf").write_bytes(b"a made-up paper")
    await there.rounds()
    await there.holds("keeper", {"relative", "cousin", "laptop"})
    if whose == "keeper":
        for who in ("relative", "cousin", "laptop"):
            assert (his[who] / "Birth_ Hassan.pdf").read_bytes() == b"a made-up paper", who
