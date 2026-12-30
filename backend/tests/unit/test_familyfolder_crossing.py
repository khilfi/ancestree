"""Two of the family's big moments crossing: an offer of the family still waiting as the keeper
comes back with the recovery code; the family handed over, and moved or handed on, before the
old keeper's computer has heard; and the keeper's own second computer, allowed to invite
and let in for it, through each of them. Whatever the order, there's one keeper, and no
computer is left waiting on another that isn't coming. Names are the fictional family's."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from ancestree.domain.familyfolder import (
    Admit,
    Helper,
    Invite,
    JoinFamily,
    OfferFamily,
    OneComputer,
    Recover,
)
from ancestree.familyfolder.computers import Keeper
from ancestree.services.context import RuleError
from ancestree.services.familyfolder import REPLACED, FamilyFolder
from tests.unit.test_familyfolder_service import KEEPER, OUR_PROJECT, RELATIVE, device_of
from tests.unit.test_familyfolder_stopped import EndedError, Everyone, Stops, stops

__all__ = ["stops"]  # the fixture

pytestmark = pytest.mark.anyio

AUNT = "aunt@example.com"


async def everyone(tmp_path: Path, stops: Stops, *, helper: bool = False) -> Everyone:
    """The keeper's computer, two relatives', and the keeper's laptop: a `helper`, or not."""
    there = Everyone(tmp_path / "base", stops)
    await there.joined()
    if helper:
        laptop = there.on["laptop"]
        await there.on["keeper"].allow_helper(Helper(device=device_of(laptop), allowed=True))
        await there.rounds()
        assert (await laptop.status()).helping is not None
    return there


async def handed(there: Everyone, whose: str, to: str) -> FamilyFolder:
    """The family offered to another computer, and taken there; the one that offered it hears
    of it at its next round."""
    await there.on[whose].offer(OfferFamily(device=device_of(there.on[to]), after="contributor"))
    await there.on[to].sync()
    await there.on[to].accept()
    await there.look(to)
    if there.accounts[whose] == there.accounts[to]:  # the code stays the one its owner has
        there.shown[to] = there.shown[whose]
    return there.on[to]


async def brought_back(
    there: Everyone, meanwhile: Callable[[], Awaitable[object]] | None = None
) -> FamilyFolder:
    """The keeper on a new computer, with the recovery code; and what happens elsewhere
    `meanwhile`, as the family arrives there."""
    new = await there.add("new keeper", KEEPER)
    await new.use_project(OUR_PROJECT)
    there.sign_in("new keeper")
    there.shown["new keeper"] = there.shown["keeper"]
    real = new._take_in

    async def arriving(**given: Any) -> bool:
        if meanwhile is not None:
            await meanwhile()
        return await real(**given)

    new._take_in = arriving  # type: ignore[method-assign]
    await new.recover(Recover(code=there.shown["keeper"]))
    new._take_in = real  # type: ignore[method-assign]
    return new


def opened_again(there: Everyone, *whose: str) -> None:
    """The app started again: it looks whether the family went on in another folder."""
    for who in whose:
        there.start(who)


# --- An offer still waiting as the keeper comes back ---------------------------------------------


async def test_an_offer_waiting_as_the_keeper_comes_back_cant_be_taken(
    tmp_path: Path, stops: Stops
) -> None:
    """The keeper offered the family to a relative, and its computer was lost before they
    answered. Brought back with the recovery code, it keeps the family; the offer, which the new
    computer never made, could still be taken: the family had two keepers, each with its own."""
    there = await everyone(tmp_path, stops)
    relative = there.on["relative"]
    await there.on["keeper"].offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    assert (await relative.status()).offer_here is not None
    del there.on["keeper"]
    refused: list[str] = []

    async def accepted() -> None:
        with pytest.raises(RuleError) as gone:
            await relative.accept()
        refused.append(gone.value.code)

    await brought_back(there, meanwhile=accepted)
    await accepted()
    assert refused == ["no_offer", "no_offer"]
    await there.rounds()
    assert (await relative.status()).offer_here is None
    await there.holds("new keeper", {"relative", "cousin", "laptop"})


async def test_the_old_computer_with_an_offer_waiting_hears_it_was_replaced(
    tmp_path: Path, stops: Stops
) -> None:
    """The same, and the old computer comes on again after all: it waited for ever for the
    relative's to finish taking the family, which it never began."""
    there = await everyone(tmp_path, stops)
    old = there.on["keeper"]
    await old.offer(OfferFamily(device=device_of(there.on["relative"])))
    del there.on["keeper"]
    await brought_back(there)
    await there.rounds()
    await old.sync()
    status = await old.status()
    assert (status.replaced, status.problem, status.may_leave) == (True, REPLACED, True)
    assert status.offer_made is None
    await there.holds("new keeper", {"relative", "cousin", "laptop"})


async def test_a_replaced_computer_never_says_its_in_step(tmp_path: Path, stops: Stops) -> None:
    """Each round there only hears that another computer keeps the family. The icon by the clock
    said "in step at" that very minute, and so did the indicator's window and the families list,
    of a family that no longer reached it."""
    there = await everyone(tmp_path, stops)
    old = there.on["keeper"]
    before = (await old.status()).last_sync
    del there.on["keeper"]
    await brought_back(there)
    for _ in range(2):
        await old.sync()
        status = await old.status()
        assert (status.replaced, status.problem) == (True, REPLACED)
        assert (status.through, status.last_sync) == (False, before)
        assert old.setup is not None
        assert before is not None
        assert old.setup.in_step == before.isoformat(timespec="seconds")


async def test_the_keeper_comes_back_to_the_folder_everyone_reads(
    tmp_path: Path, stops: Stops
) -> None:
    """The keeper's computer was lost while it moved the family folder: two in its Drive went as
    far, the new one shared with nobody yet. Either could be taken, by its id alone; and in the
    new one, the keeper heard everyone, and nobody heard the keeper."""
    there = await everyone(tmp_path, stops)
    keeper = there.on["keeper"]
    assert keeper.setup is not None
    before = keeper.setup.folder
    there.cloud.failing = {"share"}
    with pytest.raises(RuleError):
        await keeper.rebuild()
    there.cloud.failing = set()
    del there.on["keeper"]
    new = await brought_back(there)
    assert new.setup is not None
    assert new.setup.folder == before
    await there.rounds()
    named = {item.parent for item in there.cloud.items.values() if item.name == "family.json"}
    [unfinished] = named - {before}
    there.cloud.as_account(KEEPER).delete(str(unfinished))  # it stays till the next move
    await there.holds("new keeper", {"relative", "cousin", "laptop"})


# --- The family handed over, and gone on, before the old keeper's computer has heard -------------


async def test_the_family_handed_on_before_the_old_keeper_has_heard(
    tmp_path: Path, stops: Stops
) -> None:
    """Offered in the evening and taken the next day, with the old keeper's computer off; and
    handed on to someone else before it's on again. The folder the first one's word names is
    gone: the old keeper's computer looked for no other, and waited for ever."""
    there = await everyone(tmp_path, stops)
    old = there.on["keeper"]
    await handed(there, "keeper", "relative")
    del there.on["keeper"]
    opened_again(there, "cousin", "laptop")
    await there.rounds()
    await handed(there, "relative", "cousin")
    await there.rounds()
    there.on["keeper"] = old
    await there.rounds()
    status = await old.status()
    assert (status.setup, status.problem) == ("member", "")
    await there.holds("cousin", {"keeper", "relative", "laptop"})


async def test_a_relative_who_deleted_its_own_folder_follows_the_family_all_the_same(
    tmp_path: Path, stops: Stops
) -> None:
    """A relative tidied their Drive, and deleted the folder AncesTree made there; then the
    family was handed over, to another folder. Its computer was to share the deleted one with the
    new keeper first, which Drive refused, every minute from then on."""
    there = await everyone(tmp_path, stops)
    relative = there.on["relative"]
    assert relative.setup is not None
    there.cloud.as_account(RELATIVE).delete(relative.setup.own_folder)
    await handed(there, "keeper", "cousin")
    await there.rounds()
    status = await relative.status()
    assert (status.through, status.problem) == (True, "")
    await there.holds("cousin", {"keeper", "relative", "laptop"})


async def test_the_new_keepers_place_as_a_relative_stays_off_the_list(
    tmp_path: Path, stops: Stops
) -> None:
    """The keeper's laptop took the family over, and was lost in its turn. Brought back with the
    recovery code, the family had the laptop's place from before on its list again, as if it
    were still a relative's computer: it was let have every new key, and its word was heeded."""
    there = await everyone(tmp_path, stops)
    before = device_of(there.on["laptop"])
    await handed(there, "keeper", "laptop")
    await there.rounds()
    del there.on["laptop"]
    new = await brought_back(there)
    assert isinstance(new.computer, Keeper)
    listed = {each.device: each.role for each in (await new.status()).members}
    assert (listed[before], new.computer.known[before].role) == ("removed", "removed")
    await there.holds("new keeper", {"keeper", "relative", "cousin"})


async def test_the_old_keeper_hears_the_new_ones_own_word_and_no_older_one(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The word of a handover from before, in the new keeper's copy of the folder: it was sent
    in place of its own, whichever came first by name. The old keeper's computer never heard,
    and there were two keepers for good, the one keeping nothing."""
    there = await everyone(tmp_path, stops)
    real = Keeper.write_took

    def after_an_older(self: Keeper, device: str, offer: str, folder: str) -> None:
        real(self, "0" * 16, "an offer of last year's", "")
        real(self, device, offer, folder)

    monkeypatch.setattr(Keeper, "write_took", after_an_older)
    await handed(there, "keeper", "relative")
    await there.rounds()
    assert (await there.on["keeper"].status()).setup == "member"
    await there.holds("relative", {"keeper", "cousin", "laptop"})


async def test_the_family_folder_moved_before_the_old_keeper_has_heard(
    tmp_path: Path, stops: Stops
) -> None:
    """Handed to the keeper's own laptop, which then made the family folder again: the old
    keeper's computer said it was replaced, and had to leave, though it had chosen to stay."""
    there = await everyone(tmp_path, stops)
    old = there.on["keeper"]
    laptop = await handed(there, "keeper", "laptop")
    del there.on["keeper"]
    await there.rounds()
    await laptop.rebuild()
    await there.rounds()
    there.on["keeper"] = old
    await there.rounds()
    status = await old.status()
    assert (status.setup, status.replaced, status.problem) == ("member", False, "")
    assert status.handed is not None
    assert status.handed.to == "laptop's computer"
    await there.holds("laptop", {"keeper", "relative", "cousin"})


async def test_the_old_keepers_computer_removed_before_it_has_heard(
    tmp_path: Path, stops: Stops
) -> None:
    """The new keeper removes the old one's computers before they've come on again: the new
    family folder can't be reached from there. It said the family was still offered, and its
    owner withdrew the offer: two keepers. It hears another computer keeps the family instead,
    keeps its keys, and may leave."""
    there = await everyone(tmp_path, stops)
    old = there.on["keeper"]
    new = await handed(there, "keeper", "relative")
    del there.on["keeper"], there.on["laptop"]
    opened_again(there, "cousin")
    await there.rounds()
    for member in (await new.status()).members:
        if member.email == KEEPER and member.role != "removed":
            await new.remove(OneComputer(device=member.device))
    await there.rounds()
    for _ in range(2):
        await old.sync()
    status = await old.status()
    assert (status.replaced, status.problem, status.may_leave) == (True, REPLACED, True)
    with pytest.raises(RuleError) as refused:
        await old.withdraw()
    assert refused.value.code == "replaced"
    assert old.setup is not None
    there.cloud.as_account(KEEPER).delete(old.setup.folder)  # still in its Drive: not given up
    await there.holds("relative", {"cousin"})


# --- The keeper's own second computer, allowed to invite and let in ------------------------------


@pytest.mark.parametrize("to", ["relative", "tablet"])
async def test_a_helping_computer_hears_it_helps_no_more_once_the_family_is_handed_over(
    tmp_path: Path, stops: Stops, to: str
) -> None:
    """The new keeper allowed no one yet: the laptop went on showing whom it could invite and
    let in, for the keeper before, whose computer it said wasn't running; and whoever it let in
    waited for ever."""
    there = await everyone(tmp_path, stops, helper=True)
    laptop = there.on["laptop"]
    if to == "tablet":
        await another_of_the_keepers_own(there)
    await handed(there, "keeper", to)
    await there.rounds()
    assert (await laptop.status()).helping is None
    with pytest.raises(RuleError) as refused:
        await laptop.invite(Invite(email=AUNT))
    assert refused.value.code == "not_the_keeper"
    await there.holds(to, {"keeper", "relative", "cousin", "laptop"} - {to})


async def another_of_the_keepers_own(there: Everyone) -> None:
    """A tablet on the keeper's own Google account, let in."""
    keeper, tablet = there.on["keeper"], await there.add("tablet", KEEPER)
    await tablet.take_invitation(keeper.invitation().text())
    there.sign_in("tablet")
    await tablet.join(JoinFamily(computer="Pak Hassan's tablet"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await there.rounds()


async def test_a_helping_computer_helps_with_nothing_while_the_family_is_offered(
    tmp_path: Path, stops: Stops
) -> None:
    """While its offer stands, the keeper's computer keeps nothing, and invites no one: whom the
    laptop invited then was left behind, the new keeper's folder not shared with them. Withdrawn,
    the laptop helps as before."""
    there = await everyone(tmp_path, stops, helper=True)
    keeper, laptop = there.on["keeper"], there.on["laptop"]
    await keeper.offer(OfferFamily(device=device_of(there.on["relative"])))
    await there.rounds()
    assert (await laptop.status()).helping is None
    with pytest.raises(RuleError) as refused:
        await laptop.invite(Invite(email=AUNT))
    assert refused.value.code == "not_the_keeper"
    await keeper.withdraw()
    await there.rounds()
    helping = (await laptop.status()).helping
    assert helping is not None
    assert helping.running
    await laptop.invite(Invite(email=AUNT))
    await there.rounds()
    assert [helped.done for helped in (await keeper.status()).helped] == [True]
    await there.holds("keeper", {"relative", "cousin", "laptop"})


async def test_whom_the_old_computer_let_in_as_the_keeper_came_back_is_heard(
    tmp_path: Path, stops: Stops, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keeper brought back on a new computer just as the old one, still running, lets a
    tablet in and gives a relative another role. Both came in with the rest; but the new
    computer had read who's in the family before: it never heard the tablet, and gave the next
    family key under a number the relative had, who was left behind."""
    there = await everyone(tmp_path, stops)
    old = there.on["keeper"]
    tablet = await there.add("tablet", RELATIVE)
    await tablet.take_invitation(old.invitation().text())
    there.sign_in("tablet")
    await tablet.join(JoinFamily(computer="Mak Long's tablet"))
    await old.sync()
    [asking] = (await old.status()).asking
    new = await there.add("new keeper", KEEPER)
    await new.use_project(OUR_PROJECT)
    there.sign_in("new keeper")
    there.shown["new keeper"] = there.shown["keeper"]
    assert old.mirror is not None
    assert isinstance(old.computer, Keeper)
    push, loop, asked = old.mirror.push, asyncio.get_running_loop(), False
    old.computer.change_role(device_of(there.on["relative"]), "trusted")

    def meanwhile() -> Any:
        nonlocal asked
        if not asked:
            asked = True
            recovered = new.recover(Recover(code=there.shown["keeper"]))
            asyncio.run_coroutine_threadsafe(recovered, loop).result()
        return push()

    monkeypatch.setattr(old.mirror, "push", meanwhile)
    await old.admit(Admit(device=asking.device, role="contributor"))
    await there.rounds()
    assert (await old.status()).replaced
    del there.on["keeper"]
    await there.holds("new keeper", {"relative", "cousin", "laptop", "tablet"})
    await new.remove(OneComputer(device=device_of(there.on["cousin"])))
    await there.rounds()
    relative = await there.on["relative"].status()
    assert (relative.role, relative.problem) == ("trusted", "")


async def test_a_handover_never_finished_isnt_followed_once_the_folder_moves(
    tmp_path: Path, stops: Stops
) -> None:
    """The app ended on the relative's computer just before it had taken the family; the keeper
    withdrew the offer, and made the family folder again. With the old folder gone, the
    relative's computer followed its own half-made one, a step further on, and so did everyone
    after it: nothing of the family reached them, for a day or until the app started again."""
    there = await everyone(tmp_path, stops)
    keeper, relative = there.on["keeper"], there.on["relative"]
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    write = relative._write_text

    def ended(path: Path, text: str) -> None:
        if path == relative.next / "setup.json":
            raise EndedError
        write(path, text)

    relative._write_text = ended  # type: ignore[method-assign]
    with pytest.raises(EndedError):
        await relative.accept()
    await keeper.withdraw()
    await keeper.rebuild()
    there.start("relative")
    await there.rounds()
    await there.holds("keeper", {"relative", "cousin", "laptop"})


async def test_the_old_keepers_computer_says_no_more_of_an_offer_once_its_taken(
    tmp_path: Path, stops: Stops
) -> None:
    """A relative's computer from that round, it still said the family was offered, and that
    nothing was kept there until they answered."""
    there = await everyone(tmp_path, stops)
    old = there.on["keeper"]
    await old.offer(OfferFamily(device=device_of(there.on["relative"])))
    await old.sync()
    assert "Offered to" in (await old.status()).problem
    await there.on["relative"].sync()
    await there.on["relative"].accept()
    await old.sync()
    status = await old.status()
    assert (status.setup, status.problem) == ("member", "")


async def test_a_new_folder_slow_to_reach_the_old_keeper_is_followed_when_it_does(
    tmp_path: Path, stops: Stops
) -> None:
    """The new keeper's word is here before Drive shares its folder with this account: this
    computer keeps the family no more, and goes on as a relative's as soon as it can."""
    there = await everyone(tmp_path, stops)
    old = there.on["keeper"]
    new = await handed(there, "keeper", "relative")
    assert new.setup is not None
    root = there.cloud.items[new.setup.folder]
    role = root.shared.pop(KEEPER)
    await old.sync()
    assert (await old.status()).replaced
    root.shared[KEEPER] = role
    await old.sync()
    status = await old.status()
    assert (status.setup, status.replaced, status.problem) == ("member", False, "")
    await there.rounds()
    await there.holds("relative", {"keeper", "cousin", "laptop"})
