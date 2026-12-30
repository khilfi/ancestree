"""The family folder in the app: the keeper's computer and a relative's, kept in step
through a stand-in for Google Drive. The database stands aside: each computer's family is a
made-up graph, and what a restore would put in its place is kept to look at. Names are the
fictional family's."""

from __future__ import annotations

import asyncio
import copy
import itertools
import json
import logging
import os
import re
import shutil
import sys
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zipfile import ZipFile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ancestree.domain.familyfolder import (
    Admit,
    ChangeRole,
    FamilyFolderStatus,
    Helper,
    Invite,
    JoinFamily,
    OfferFamily,
    OneComputer,
    Recover,
    ReviewChanges,
    StartFamily,
    TurnDown,
)
from ancestree.domain.graph import MeSettings, TreeSettings
from ancestree.domain.kinship import KinshipSettings
from ancestree.domain.map import MapPins, Pin
from ancestree.exchange.restore import RESTORING, ChangedMeanwhileError
from ancestree.familyfolder import google
from ancestree.familyfolder.computers import SMALL, Computer, Keeper, Member
from ancestree.familyfolder.drive import DriveError
from ancestree.familyfolder.entries import build_archive
from ancestree.familyfolder.google import CERTIFICATE, Client, SignedOutError, Tokens
from ancestree.familyfolder.invitations import Invitation
from ancestree.familyfolder.mirror import Mirror
from ancestree.familyfolder.models import FamilyFile, Instruction, JoinRequest, TookOver
from ancestree.familyfolder.protect import read_secret
from ancestree.familyfolder.seals import Kind, seal, seal_for
from ancestree.services import familyfolder as familyfolder_service
from ancestree.services.context import Context, NotFoundError, RuleError, folder_lock
from ancestree.services.familyfolder import (
    FOLDER_NAME,
    FOREIGN,
    LEFT_BEHIND,
    LOST,
    LOST_RELATIVE,
    NEEDED,
    NOT_THIS_PROJECTS,
    OWN_FOLDER,
    REPLACED,
    UNREADABLE,
    FamilyFolder,
    Setup,
    keep_in_step,
)
from ancestree.storage import files
from ancestree.storage.settings import (
    read_kinship_settings,
    read_me,
    read_pins,
    read_tree_settings,
    write_kinship_settings,
    write_me,
    write_pins,
    write_tree_settings,
)
from tests.fake_drive import UNCHECKED, Cloud

pytestmark = pytest.mark.anyio

KEEPER = "keeper@example.com"
RELATIVE = "relative@example.com"
HASSAN = "00000000-0000-4000-8000-000000000001"
SITI = "00000000-0000-4000-8000-000000000002"
ALI = "00000000-0000-4000-8000-000000000003"


def made_up_graph() -> dict[str, Any]:
    return {
        "schema_version": 9,
        "people": [
            {"id": HASSAN, "full_name": "Hassan bin Ismail", "gender": "male"},
            {"id": SITI, "full_name": "Siti binti Hassan", "gender": "female"},
        ],
        "links": [
            {
                "type": "PARENT_OF",
                "source": HASSAN,
                "target": SITI,
                "properties": {"id": "00000000-0000-4000-8000-0000000000a1", "kind": "biological"},
            }
        ],
        "relationship_kinds": [{"key": "biological", "label": "Biological", "sort_order": 0}],
    }


class Family:
    """One computer's family, as its database would hold it, and every restore made of it."""

    def __init__(self, data_dir: Path, graph: dict[str, Any] | None = None) -> None:
        self.data_dir = data_dir
        self.graph = graph or {
            "schema_version": 9,
            "people": [],
            "links": [],
            "relationship_kinds": [],
        }
        self.restores: list[dict[str, Any]] = []

    async def export(self) -> dict[str, Any]:
        return copy.deepcopy(self.graph)

    async def restore(
        self,
        archive: Path,
        backup_first: bool,
        still: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        """As a restore would: the archive's graph and its people's, settings' and Trash's
        files; nothing, if what's here has changed since the archive was made from it."""
        if still is not None and not await still():
            raise ChangedMeanwhileError("Something here changed meanwhile")
        with ZipFile(archive) as opened:
            graph = json.loads(opened.read("graph.json"))
            files = {
                name: opened.read(name)
                for name in opened.namelist()
                if name.startswith(("people/", "settings/", "trash/"))
            }
        for name, data in files.items():
            target = self.data_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        self.graph = graph
        self.restores.append({"graph": graph, "files": files, "backup_first": backup_first})


def family_of(folder: FamilyFolder) -> str:
    """The family's id, as its family folder's family.json has it."""
    assert folder.computer is not None
    return folder.computer.family


def folder_name(folder: FamilyFolder) -> str:
    """The family folder's name in Drive, since 0.4.0: with its family's id."""
    return f"{FOLDER_NAME} ({family_of(folder)})"


def family_folders(cloud: Cloud) -> list[str]:
    return [item.name for item in cloud.items.values() if item.name.startswith(f"{FOLDER_NAME} (")]


def computer(tmp_path: Path, cloud: Cloud, email: str, family: Family) -> FamilyFolder:
    ctx = Context(None, "neo4j", family.data_dir)  # type: ignore[arg-type]
    folder = FamilyFolder(
        ctx,
        client=Client("made-up-client", "made-up-secret"),
        drive=lambda session: cloud.as_account(session.email),
        graph=family.export,
        restore=family.restore,
    )
    folder._signed_in(Client("made-up-client", "made-up-secret"), Tokens("r", email))
    return folder


@pytest.fixture
def cloud() -> Cloud:
    return Cloud()


async def two_computers(
    tmp_path: Path, cloud: Cloud
) -> tuple[FamilyFolder, Family, FamilyFolder, Family, str]:
    ours = Family(tmp_path / "keeper-data", made_up_graph())
    keeper = computer(tmp_path, cloud, KEEPER, ours)
    await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
    await keeper.invite(Invite(email=RELATIVE))
    theirs = Family(tmp_path / "relative-data")
    relative = computer(tmp_path, cloud, RELATIVE, theirs)
    [shared] = await relative.shared()
    await relative.join(JoinFamily(folder=shared.id, computer="Mak Long's laptop"))
    return keeper, ours, relative, theirs, shared.id


async def test_a_relative_joins_with_the_code_and_receives_the_family(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, theirs, folder = await two_computers(tmp_path, cloud)
    assert cloud.path(folder) == folder_name(keeper)
    assert cloud.items[folder].owner == KEEPER

    waiting = await relative.status()
    assert waiting.setup == "member"
    assert waiting.role == "waiting"
    assert waiting.code is not None
    assert re.fullmatch(r"[A-Z2-7]{4}-[A-Z2-7]{4}", waiting.code)
    await relative.sync()
    assert theirs.restores == []  # nothing until the keeper lets it in

    await keeper.sync()
    [asking] = (await keeper.status()).asking
    assert (asking.name, asking.email, asking.code) == ("Mak Long's laptop", RELATIVE, waiting.code)
    await keeper.admit(Admit(device=asking.device, role="viewer"))

    await relative.sync()
    now = await relative.status()
    assert (now.role, now.family, now.problem) == ("viewer", "Keluarga Contoh", "")
    assert [restore["graph"] for restore in theirs.restores] == [ours.graph]
    assert theirs.restores[0]["backup_first"] is True  # what was here first: kept
    names = {member.name: (member.role, member.email) for member in now.members}
    assert names == {
        "Pak Hassan's PC": ("keeper", KEEPER),
        "Mak Long's laptop": ("viewer", RELATIVE),
    }
    assert not relative.editing
    assert keeper.editing


async def test_each_computer_writes_only_in_its_own_folder(tmp_path: Path, cloud: Cloud) -> None:
    """The family folder holds the keeper's files alone, so the keeper's app can share it, and
    stop sharing it, within the permission D41 chose: Drive refuses while it holds another
    account's file."""
    keeper, _, relative, _, folder = await two_computers(tmp_path, cloud)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    in_the_family_folder = [item for item in cloud.items.values() if cloud.inside(item, folder)]
    assert {item.owner for item in in_the_family_folder} == {KEEPER}
    assert relative.setup is not None
    own = cloud.items[relative.setup.own_folder]
    family = family_of(keeper)
    named = f"{OWN_FOLDER} ({family}, {asking.device})"
    assert (own.name, own.owner, own.parent) == (named, RELATIVE, None)
    assert own.shared == {KEEPER: "reader"}
    assert cloud.items[folder].shared == {RELATIVE: "reader"}
    written = [cloud.path(item.id) for item in cloud.items.values() if cloud.inside(item, own.id)]
    assert f"{own.name}/join/{asking.device}.req" in written

    await keeper.invite(Invite(email="cousin@example.com"))  # another relative, after the first
    assert set(cloud.items[folder].shared) == {RELATIVE, "cousin@example.com"}


async def test_a_folder_from_an_account_not_invited_is_left_alone(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, _, _, _ = await two_computers(tmp_path, cloud)
    stranger = cloud.as_account("stranger@example.com")
    lookalike = stranger.create_folder(f"{OWN_FOLDER} (0123456789abcdef)", None)
    join = stranger.create_folder("join", lookalike.id)
    stranger.upload("0123456789abcdef.req", join.id, b"let me in")
    stranger.share(lookalike.id, KEEPER)
    await keeper.sync()
    assert [ask.email for ask in (await keeper.status()).asking] == [RELATIVE]
    assert not (keeper.local / "join" / "0123456789abcdef.req").exists()


async def test_what_the_keeper_changes_reaches_the_relative(tmp_path: Path, cloud: Cloud) -> None:
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    ours.graph["people"][1]["full_name"] = "Siti Aminah binti Hassan"
    ours.graph["people"].append({"id": "00000000-0000-4000-8000-000000000003", "full_name": "Ali"})
    photo = ours.data_dir / "people" / HASSAN / "photos" / "portrait.jpg"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"\xff\xd8 a made-up photo")
    story = ours.data_dir / "people" / HASSAN / "biography.md"
    story.write_text("# Hassan\n\nA made-up story.\n", encoding="utf-8")
    await keeper.sync()
    await relative.sync()

    latest = theirs.restores[-1]
    assert latest["backup_first"] is False  # after the first: the keeper's can always return
    assert latest["graph"] == ours.graph
    assert latest["files"][f"people/{HASSAN}/photos/portrait.jpg"] == b"\xff\xd8 a made-up photo"
    assert latest["files"][f"people/{HASSAN}/biography.md"].startswith(b"# Hassan")

    await keeper.sync()
    await relative.sync()
    assert len(theirs.restores) == 2  # nothing changed since: nothing restored again


async def test_nothing_goes_out_while_a_backup_is_being_restored(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The folders change places before the tree does. A round just then sent every relative one
    family's tree with another's photos and stories; the last before AncesTree closed, for as
    long as it stayed closed."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    story = ours.data_dir / "people" / HASSAN / "biography.md"
    story.parent.mkdir(parents=True)
    story.write_text("# Hassan\n\nA made-up story.\n", encoding="utf-8")
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()
    arrived = len(theirs.restores)

    marker = ours.data_dir / RESTORING
    marker.write_text("{}", encoding="utf-8")
    aside = story.rename(ours.data_dir / "aside.md")
    await keeper.sync()
    await relative.sync()
    assert len(theirs.restores) == arrived
    assert (await keeper.status()).problem.startswith("A backup is being restored")

    aside.rename(story)
    marker.unlink()
    await keeper.sync()
    assert (await keeper.status()).problem == ""
    await relative.sync()
    assert len(theirs.restores) == arrived


async def test_nothing_goes_out_if_a_restore_begins_as_the_family_is_read(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The tree was read before it, and the stories after: one family's, and another's."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    story = ours.data_dir / "people" / HASSAN / "biography.md"
    story.parent.mkdir(parents=True)
    story.write_text("# Hassan\n\nA made-up story.\n", encoding="utf-8")
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()
    arrived = len(theirs.restores)
    read = keeper._graph

    async def begins() -> dict[str, Any]:
        graph = await read()
        (ours.data_dir / RESTORING).write_text("{}", encoding="utf-8")
        story.write_text("# Someone else\n\nOf another family.\n", encoding="utf-8")
        return graph

    monkeypatch.setattr(keeper, "_graph", begins)
    await keeper.sync()
    await relative.sync()
    assert (await keeper.status()).problem.startswith("A backup is being restored")
    assert len(theirs.restores) == arrived


async def test_a_relatives_folder_gone_since_drive_last_looked_is_passed_over(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, _, _ = await two_computers(tmp_path, cloud)
    await keeper.sync()
    assert keeper.mirror is not None
    assert relative.setup is not None
    listed = keeper.mirror.drive.shared_folders(OWN_FOLDER)  # as Drive's search saw it
    cloud.as_account(RELATIVE).delete(relative.setup.own_folder)
    keeper.mirror.drive.shared_folders = lambda name="": listed  # type: ignore[method-assign]
    await keeper.sync()
    assert (await keeper.status()).problem == ""


async def test_an_earlier_version_put_back_opens_this_computers_part(
    tmp_path: Path, cloud: Cloud
) -> None:
    """0.9.3 takes no name in setup.json that it doesn't know: put back after an update, it said
    the keys were another Windows user's, and to leave the family folder."""
    keeper, _, relative, _, _ = await two_computers(tmp_path, cloud)
    await keeper.sync()
    since = {"withdrawn"}  # names added since 0.9.3
    for folder in (keeper, relative):
        kept = json.loads((folder.dir / "setup.json").read_text(encoding="utf-8"))
        assert not since & kept.keys()
        assert {"role", "folder", "family", "computer", "account"} <= kept.keys()
        folder._load()
        assert not folder.broken


def test_setup_json_holds_only_what_holds_something() -> None:
    """Wherever it's written, a handover's too; and all else is empty at first, so it's whole."""
    setup = Setup("member", "folder", "family", "Laptop", "")
    assert json.loads(setup.kept()).keys() == set(NEEDED)
    assert Setup(**json.loads(setup.kept())) == setup
    setup.moved_from = "before"
    assert Setup(**json.loads(setup.kept())) == setup


@pytest.mark.parametrize("started_again", [True, False])
@pytest.mark.parametrize("held", [b"", bytes(40), b'{"places": {"pi', b"[]"])
async def test_damaged_settings_never_take_the_titles_and_places_from_everyone(
    tmp_path: Path, cloud: Cloud, held: bytes, started_again: bool
) -> None:
    """A file damaged by a power cut was read as one with nothing in it: the family's titles and
    the places put on the map by hand went out as taken away, from every computer."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    pins = MapPins(pins=[Pin(country="Malaysia", town="Kuala A", lat=3.1, lon=101.6)])
    write_pins(ours.data_dir, pins)
    write_kinship_settings(ours.data_dir, KinshipSettings(titles=["long", "ngah", "andak"]))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await keeper.sync()
    await relative.sync()
    assert read_pins(theirs.data_dir) == pins

    for folder, family in ((keeper, ours), (relative, theirs)):
        settings = family.data_dir / "settings" / "app.json"
        settings.write_bytes(held)
        if started_again:
            folder._load()
            write_me(family.data_dir, MeSettings(person=UUID(SITI)))  # saved before any round
        await folder.sync()
        assert (settings.parent / "app.damaged.json").read_bytes() == held
    for _ in range(2):
        await keeper.sync()
        await relative.sync()
    assert (await keeper.status()).changes == []
    for family in (ours, theirs):
        assert read_pins(family.data_dir) == pins
        assert read_kinship_settings(family.data_dir).titles == ["long", "ngah", "andak"]
        if started_again:
            assert read_me(family.data_dir).person == UUID(SITI)


async def test_settings_a_restore_is_moving_are_left_to_it(tmp_path: Path, cloud: Cloud) -> None:
    """The app ended with a restore under way: at the next start it's settled first. The settings
    it has moved aside aren't gone, and none are made in their place."""
    keeper, ours, _, _, _ = await two_computers(tmp_path, cloud)
    write_kinship_settings(ours.data_dir, KinshipSettings(titles=["long", "ngah", "andak"]))
    await keeper.sync()
    settings, marker = ours.data_dir / "settings" / "app.json", ours.data_dir / RESTORING
    aside = settings.rename(ours.data_dir / "app.aside.json")
    marker.write_text("{}", encoding="utf-8")
    keeper._load()
    await keeper.sync()
    assert not settings.exists()

    marker.unlink()  # settled, by leaving them gone
    keeper._load()
    assert read_kinship_settings(ours.data_dir).titles == ["long", "ngah", "andak"]
    assert aside.exists()


def with_photos(family: Family) -> None:
    """Everyone with a photo and a story, as AncesTree keeps them."""
    for person in family.graph["people"]:
        person |= {"has_photo": True, "photo_version": 1}
        for name, held in {
            "profile/original.jpg": "\xff\xd8 the photo of ",
            "profile/display.webp": "as it's shown: ",
            "profile/crop.json": "the square of ",
            "biography.md": "![At home](media/2026-09-27-4f3a9c.webp)\n\n# The life of ",
            "media/2026-09-27-4f3a9c.webp": "the picture in the story of ",
            "person.json": "who this is: ",
        }.items():
            path = family.data_dir / "people" / person["id"] / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(held + person["full_name"], encoding="latin-1")


def files_of(family: Family) -> dict[str, bytes]:
    folder = family.data_dir / "people"
    files = (path for path in folder.rglob("*") if path.is_file())
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in files}


@pytest.mark.parametrize("whose", ["keeper", "contributor"])
@pytest.mark.parametrize(
    "lost",
    [
        "everyone's",
        "someone's",
        "photo",
        "shown",
        "photo of nothing",
        "photo zeroed",
        "zeroed",
        "picture",
    ],
)
async def test_photos_and_stories_a_computer_lost_come_back_and_go_from_nobody(
    tmp_path: Path, cloud: Cloud, lost: str, whose: str
) -> None:
    """A people folder moved or cleaned up, a photo taken by a virus scanner, a story left as
    zeroes by a power cut: each went out as if someone had taken it out, of everyone's."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()
    whole = files_of(ours)
    assert files_of(theirs) == whole
    arrived = len(theirs.restores)

    people = (ours if whose == "keeper" else theirs).data_dir / "people"
    hassan = people / HASSAN
    if lost == "everyone's":
        shutil.rmtree(people)
        people.mkdir()  # as each start makes it
    elif lost == "someone's":
        shutil.rmtree(hassan)
    elif lost == "photo":
        (hassan / "profile" / "original.jpg").unlink()
    elif lost == "shown":
        (hassan / "profile" / "display.webp").unlink()
    elif lost == "photo of nothing":
        (hassan / "profile" / "original.jpg").write_bytes(b"")
    elif lost == "picture":
        (hassan / "media" / "2026-09-27-4f3a9c.webp").unlink()
    else:
        damaged = hassan / ("profile/original.jpg" if lost == "photo zeroed" else "biography.md")
        damaged.write_bytes(bytes(damaged.stat().st_size))
    for _ in range(2):
        await keeper.sync()
        await relative.sync()
        await keeper.sync()
    assert files_of(ours) == whole
    assert files_of(theirs) == whole
    assert (await keeper.status()).changes == []
    assert len(theirs.restores) == arrived


async def test_a_photo_that_cant_be_put_back_never_keeps_the_family_from_arriving(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Gone from a relative's computer, its copy too, and then taken off by the keeper."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()
    shown = f"file/people/{HASSAN}/profile/display.webp"
    assert isinstance(relative.computer, Member)
    blob, fetch = relative.computer.state["people"][shown]["blob"], relative._fetch
    monkeypatch.setattr(relative, "_fetch", lambda name: None if name == blob else fetch(name))
    (theirs.data_dir / "people" / HASSAN / "profile" / "display.webp").unlink()
    await relative.sync()
    status = await relative.status()
    assert status.trouble == "files"
    assert "backup" not in status.problem  # restoring one is the keeper's alone

    files.remove_photo(ours.data_dir, HASSAN)
    ours.graph["people"][0] |= {"has_photo": False, "photo_version": 2}
    ours.graph["people"][1]["nickname"] = "Mak Long"
    await keeper.sync()
    await relative.sync()
    status = await relative.status()
    assert (status.trouble, status.problem) == ("", "")
    assert theirs.graph["people"][1]["nickname"] == "Mak Long"


@pytest.mark.parametrize("whose", ["keeper", "contributor"])
async def test_a_story_lost_with_its_folder_comes_back_though_someone_was_changed_since(
    tmp_path: Path, cloud: Cloud, whose: str
) -> None:
    """Changed before the next round, with no internet say, their person.json made the folder
    again: with the story alone missing from it, it seemed deleted on purpose."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    lost = ours if whose == "keeper" else theirs
    hassan = lost.data_dir / "people" / HASSAN
    story = (hassan / "biography.md").read_bytes()
    shutil.rmtree(hassan)
    hassan.mkdir()
    (hassan / "person.json").write_text("who this is now", encoding="utf-8")
    lost.graph["people"][0]["nickname"] = "Tok Hassan"
    for _ in range(2):
        await relative.sync()
        await keeper.sync()
    for family in (ours, theirs):
        assert (family.data_dir / "people" / HASSAN / "biography.md").read_bytes() == story
    assert (hassan / "person.json").read_text(encoding="utf-8") == "who this is now"
    waiting = (await keeper.status()).changes
    assert [changes.changed for changes in waiting] == ([] if whose == "keeper" else [1])


@pytest.mark.parametrize("anew", [False, True])
async def test_what_a_relative_lost_comes_back_as_it_was_sent_not_as_the_keeper_has_it(
    tmp_path: Path, cloud: Cloud, anew: bool
) -> None:
    """A story and a photo waiting for the keeper, which can be for weeks: with the folder gone,
    the keeper's came back in their place, and what was waiting was taken back unasked."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    hassan = theirs.data_dir / "people" / HASSAN
    (hassan / "biography.md").write_text("Told better by a relative.\n", encoding="utf-8")
    (hassan / "profile" / "original.jpg").write_bytes(b"\xff\xd8 a better photo")
    (hassan / "profile" / "display.webp").write_bytes(b"as that's shown")
    theirs.graph["people"][0]["photo_version"] = 2
    await relative.sync()
    await keeper.sync()
    waiting = (await keeper.status()).changes
    assert [changes.proposal for changes in waiting] == [1]
    if anew:  # something came from the keeper since
        ours.graph["people"][1]["nickname"] = "Mak Long"
        await keeper.sync()
        await relative.sync()
    here = files_of(theirs)

    shutil.rmtree(hassan)
    await relative.sync()
    assert files_of(theirs) == here
    assert (await relative.status()).pending == 1
    await keeper.sync()
    assert [changes.proposal for changes in (await keeper.status()).changes] == [1]


async def test_photos_and_stories_taken_out_on_purpose_still_go(
    tmp_path: Path, cloud: Cloud
) -> None:
    """A photo taken off, as AncesTree does; a story deleted, here or in Obsidian; someone
    moved to the Trash with their folder: none is taken for something lost."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    ours.graph["people"].append({"id": ALI, "full_name": "Ali bin Hassan"})
    alis = ours.data_dir / "people" / ALI / "biography.md"
    alis.parent.mkdir(parents=True)
    alis.write_text("# The life of Ali", encoding="utf-8")
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    people = ours.data_dir / "people"
    files.remove_photo(ours.data_dir, HASSAN)
    ours.graph["people"][0] |= {"has_photo": False, "photo_version": 2}
    (people / SITI / "biography.md").unlink()
    (people / SITI / "media" / "2026-09-27-4f3a9c.webp").unlink()  # shown in no story now
    alis.unlink()  # all his folder held: it's still there, empty
    await keeper.sync()
    await relative.sync()
    came = set(theirs.restores[-1]["files"])
    assert not any(name.startswith(f"people/{ALI}/") for name in came)
    assert f"people/{SITI}/biography.md" not in came
    assert f"people/{SITI}/profile/original.jpg" in came
    assert f"people/{SITI}/media/2026-09-27-4f3a9c.webp" not in came
    assert f"people/{HASSAN}/profile/display.webp" not in came
    assert not (people / HASSAN / "profile" / "display.webp").exists()

    entry = files.move_to_trash(ours.data_dir, SITI, {"person": {"id": SITI}})
    ours.graph["people"].pop(1)
    ours.graph["links"].clear()
    files.end_move(ours.data_dir, entry)
    await keeper.sync()
    await relative.sync()
    assert not any(SITI in name for name in theirs.restores[-1]["files"])
    assert not (people / SITI).exists()


async def test_the_place_of_a_photo_being_taken_off_isnt_filled_again(
    tmp_path: Path, cloud: Cloud
) -> None:
    """A round between the photo leaving its folder and the tree saying so waits for both."""
    keeper, ours, _, _, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    await keeper.sync()
    shown = ours.data_dir / "people" / HASSAN / "profile" / "display.webp"
    async with folder_lock(HASSAN):
        files.remove_photo(ours.data_dir, HASSAN)
        round_now = asyncio.create_task(keeper.sync())
        await asyncio.sleep(1)
        assert not round_now.done()
        ours.graph["people"][0] |= {"has_photo": False, "photo_version": 2}
    await round_now
    assert not shown.exists()
    assert isinstance(keeper.computer, Keeper)
    assert f"file/people/{HASSAN}/profile/display.webp" not in keeper.computer.state["people"]


@pytest.mark.parametrize("whose", ["keeper", "contributor"])
@pytest.mark.parametrize("typed", [False, True])
async def test_a_database_lost_and_made_anew_never_takes_the_family_from_everyone(
    tmp_path: Path, cloud: Cloud, whose: str, typed: bool
) -> None:
    """The database's folder moved or deleted: Neo4j makes a new one, with nobody in it, and
    everyone went out as taken out, of every computer. `typed`: someone began again meanwhile."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()
    theirs.graph["people"][1]["nickname"] = "Mak Long"  # sent, and waiting for the keeper
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    family, whole = copy.deepcopy(ours.graph), files_of(ours)

    lost = ours if whose == "keeper" else theirs
    lost.graph = {**made_up_graph(), "people": [], "links": []}
    if typed:
        lost.graph["people"] = [{"id": ALI, "full_name": "Ali, begun again"}]
    trashed = lost.data_dir / "trash" / "kept.txt"
    trashed.parent.mkdir(exist_ok=True)
    trashed.write_text("the Trash stays", encoding="utf-8")
    again = started(cloud, lost, KEEPER if whose == "keeper" else RELATIVE)

    async def made() -> datetime:
        return datetime.now(UTC) + timedelta(
            seconds=1
        )  # as AncesTree started, after its last round

    again._made = made
    if whose == "keeper":
        keeper = again
    else:
        relative = again
    for _ in range(2):
        await again.sync()
        await keeper.sync()
        await relative.sync()
    assert ours.graph == family
    assert files_of(ours) == whole
    assert [person["id"] for person in theirs.graph["people"]] == [HASSAN, SITI]
    assert theirs.graph["people"][1]["nickname"] == "Mak Long"
    assert (await keeper.status()).changes == [waiting]
    assert "was brought back from the family folder" in (await again.status()).problem
    assert trashed.name in {Path(name).name for name in lost.restores[-1]["files"]}
    assert len(list((lost.data_dir / "exports").glob("ancestree-backup-*.zip"))) == 1


@pytest.mark.parametrize("told_first", [True, False])
async def test_what_the_keeper_changed_too_is_still_said_once_a_database_was_lost(
    tmp_path: Path, cloud: Cloud, told_first: bool
) -> None:
    """What a relative's computer had sent goes back on top of the family as it's brought back;
    but no longer said to be what the keeper had changed too, what a trusted one sent next took
    the place of the keeper's own, unasked."""
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()  # sent, and waiting
    someone(ours.graph, HASSAN)["nickname"] = "Pak San"
    await keeper.sync()
    if told_first:
        await relative.sync()
        assert relative._clashes() == {f"{HASSAN}:nickname"}
    theirs.graph = {**made_up_graph(), "people": [], "links": []}
    again = started(cloud, theirs, RELATIVE)

    async def made() -> datetime:
        return datetime.now(UTC) + timedelta(seconds=1)

    again._made = made
    await again.sync()
    assert someone(theirs.graph, HASSAN)["nickname"] == "Pak Hassan"
    assert again._clashes() == {f"{HASSAN}:nickname"}


async def test_what_was_sent_about_someone_taken_out_since_is_said_after_a_lost_database_too(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud)
    someone(theirs.graph, SITI)["nickname"] = "Mak Long"
    await relative.sync()  # sent, and waiting
    ours.graph["people"].pop(1)
    ours.graph["links"].clear()
    await keeper.sync()
    theirs.graph = {**made_up_graph(), "people": [], "links": []}
    again = started(cloud, theirs, RELATIVE)

    async def made() -> datetime:
        return datetime.now(UTC) + timedelta(seconds=1)

    again._made = made
    await again.sync()
    assert [person["id"] for person in theirs.graph["people"]] == [HASSAN]
    assert "Your keeper has taken out Siti binti Hassan" in (await again.status()).problem


async def test_a_database_lost_takes_no_one_out_though_something_goes_out_before_the_first_round(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Someone let into the family, or a role changed, as AncesTree has just opened."""
    _, ours, _, _, _ = await admitted(tmp_path, cloud)
    ours.graph = {**made_up_graph(), "people": [], "links": []}
    again = started(cloud, ours, KEEPER)

    async def made() -> datetime:
        return datetime.now(UTC) + timedelta(seconds=1)

    again._made = made
    with pytest.raises(RuleError) as waits:
        await again._publish()
    assert waits.value.code == "recovering"
    assert isinstance(again.computer, Keeper)
    assert f"person/{SITI}" in again.computer.state["people"]


async def test_a_relative_whose_database_was_lost_takes_over_the_whole_family(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The family accepted as AncesTree opened, before its first round: with nobody in the new
    database, and nobody missed, the new keeper's computer took everyone out for everyone."""
    keeper, ours, relative, theirs, device = await admitted(tmp_path, cloud)
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device, after="contributor"))
    await relative.sync()
    theirs.graph = {**made_up_graph(), "people": [], "links": []}
    again = started(cloud, theirs, RELATIVE)

    async def made() -> datetime:
        return datetime.now(UTC) + timedelta(seconds=1)

    again._made = made
    await again.accept()
    assert again.editing
    assert theirs.graph == ours.graph
    assert isinstance(again.computer, Keeper)
    assert f"person/{SITI}" in again.computer.state["people"]


async def test_a_database_the_family_was_in_all_along_is_never_taken_for_a_new_one(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Everyone taken out on purpose, one after another, is taken out for everyone."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    async def made() -> datetime:
        return datetime(2026, 1, 1, tzinfo=UTC)

    again = started(cloud, ours, KEEPER)
    again._made = made
    ours.graph["people"].clear()
    ours.graph["links"].clear()
    await again.sync()
    await relative.sync()
    assert theirs.graph["people"] == []


async def test_a_backup_restored_into_a_new_database_is_the_family_the_keeper_chose(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keeper needn't wait for the family to come back, if a copy of a file isn't there."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    chosen = copy.deepcopy(ours.graph)
    chosen["people"][0]["nickname"] = "as the backup has it"
    ours.graph = {**made_up_graph(), "people": [], "links": []}
    again = started(cloud, ours, KEEPER)
    new: datetime | None = datetime.now(UTC) + timedelta(seconds=1)

    async def made() -> datetime | None:
        return new  # none once a backup is restored into it

    again._made = made
    fetch = again._fetch
    monkeypatch.setattr(again, "_fetch", lambda _: None)
    await again.sync()
    status = await again.status()
    assert (status.coming_back, status.problem) == (True, familyfolder_service.ARRIVING)
    assert ours.graph["people"] == []
    await relative.sync()
    assert len(theirs.graph["people"]) == 2  # nothing went out meanwhile

    ours.graph, new = chosen, None
    monkeypatch.setattr(again, "_fetch", fetch)
    await again.sync()
    await relative.sync()
    assert ours.graph["people"][0]["nickname"] == "as the backup has it"
    assert theirs.graph["people"][0]["nickname"] == "as the backup has it"


async def test_a_relatives_old_backup_in_a_new_database_takes_no_one_out(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the keeper chooses the family. A relative who restores an old backup while the
    family is still coming back gets the family: whoever that backup hasn't isn't sent to the
    keeper as taken out."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    theirs.graph = {**made_up_graph(), "people": [], "links": []}
    again = started(cloud, theirs, RELATIVE)
    new: datetime | None = datetime.now(UTC) + timedelta(seconds=1)

    async def made() -> datetime | None:
        return new  # none once a backup is restored into it

    again._made = made
    fetch = again._fetch
    monkeypatch.setattr(again, "_fetch", lambda _: None)
    await again.sync()
    assert ((await again.status()).problem, theirs.graph["people"]) == (
        familyfolder_service.ARRIVING,
        [],
    )

    theirs.graph, new = made_up_graph(), None
    theirs.graph["people"].pop()  # before Siti was added
    theirs.graph["links"].clear()
    monkeypatch.setattr(again, "_fetch", fetch)
    for _ in range(2):
        await again.sync()
        await keeper.sync()
    assert (await keeper.status()).changes == []
    assert theirs.graph["people"] == ours.graph["people"]
    assert [person["id"] for person in ours.graph["people"]] == [HASSAN, SITI]
    assert theirs.restores[-1]["backup_first"]  # what was here meanwhile is kept


async def test_a_computer_new_to_the_family_is_never_taken_for_one_that_lost_it(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Back as the keeper with the recovery code, on a computer whose database is new too."""
    ours = Family(tmp_path / "keeper-data", made_up_graph())
    keeper = computer(tmp_path, cloud, KEEPER, ours)
    code = await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
    new_one = Family(tmp_path / "new-computer")
    again = computer(tmp_path, cloud, KEEPER, new_one)
    started_at = datetime.now(UTC)

    async def made() -> datetime:
        return started_at

    again._made = made
    await again.recover(Recover(code=code))
    new_one.graph["people"].pop(1)
    new_one.graph["links"].clear()
    await again.sync()
    assert (await again.status()).problem == ""
    assert len(new_one.restores) == 1
    assert isinstance(again.computer, Keeper)
    assert f"person/{SITI}" not in again.computer.state["people"]  # taken out there on purpose


async def test_a_clock_put_right_never_makes_the_family_seem_lost(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Made while the computer's clock was years ahead: the family's in it all the same."""
    keeper, ours, _, _, _ = await two_computers(tmp_path, cloud)
    await keeper.sync()

    async def made() -> datetime:
        return datetime.now(UTC) + timedelta(days=1000)

    again = started(cloud, ours, KEEPER)
    again._made = made
    ours.graph["people"][0]["nickname"] = "Tok Hassan"  # changed since, and not sent yet
    await again.sync()
    assert ours.restores == []
    assert (await again.status()).problem == ""
    assert isinstance(again.computer, Keeper)
    assert again.computer.state["people"][f"person/{HASSAN}"]["nickname"] == "Tok Hassan"


async def test_photos_that_cant_be_put_back_are_said_and_kept_for_everyone_else(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Never "in step" while some are missing here, and never for good: a backup restored, the
    folder put back, or the photo taken off ends it, and the rest goes out meanwhile."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    with_photos(ours)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()
    whole = files_of(ours)
    hassan = ours.data_dir / "people" / HASSAN
    hassan.rename(tmp_path / "moved")
    fetch = keeper._fetch
    monkeypatch.setattr(keeper, "_fetch", lambda _: None)
    ours.graph["people"][1]["nickname"] = "Mak Long"
    await keeper.sync()
    await relative.sync()
    status = await keeper.status()
    assert (status.trouble, status.through) == ("files", True)
    assert status.problem == familyfolder_service.FILES_MISSING_KEEPER
    assert files_of(theirs) == whole
    assert theirs.graph["people"][1]["nickname"] == "Mak Long"

    (tmp_path / "moved").rename(hassan)
    await keeper.sync()
    status = await keeper.status()
    assert (status.trouble, status.problem) == ("", "")

    shutil.rmtree(hassan)
    monkeypatch.setattr(keeper, "_fetch", fetch)
    await keeper.sync()
    status = await keeper.status()
    assert (status.trouble, status.problem) == ("", familyfolder_service.FILES_BACK)
    assert keeper.problem == ""  # news alone, never in the way of handing the family over
    assert files_of(ours) == whole


@pytest.mark.parametrize("started_again", [True, False])
async def test_settings_gone_never_take_the_titles_and_places_from_everyone(
    tmp_path: Path, cloud: Cloud, started_again: bool
) -> None:
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    pins = MapPins(pins=[Pin(country="Malaysia", town="Kuala A", lat=3.1, lon=101.6)])
    write_pins(ours.data_dir, pins)
    write_kinship_settings(ours.data_dir, KinshipSettings(titles=["long", "ngah", "andak"]))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    for folder, family in ((keeper, ours), (relative, theirs)):
        shutil.rmtree(family.data_dir / "settings")
        if started_again:
            folder._load()
            write_me(family.data_dir, MeSettings(person=UUID(SITI)))  # saved before any round
        await folder.sync()
    await keeper.sync()
    await relative.sync()
    for family in (ours, theirs):
        assert read_pins(family.data_dir) == pins
        assert read_kinship_settings(family.data_dir).titles == ["long", "ngah", "andak"]

    write_pins(ours.data_dir, MapPins())  # taken off on purpose, they go
    await keeper.sync()
    await relative.sync()
    assert read_pins(theirs.data_dir) == MapPins()


@pytest.mark.parametrize("damaged", [b"", b"{", bytes(80), None])
async def test_a_setting_saved_over_lost_ones_never_takes_the_titles_and_places_from_everyone(
    tmp_path: Path, cloud: Cloud, damaged: bytes | None
) -> None:
    """Lost while AncesTree runs, and another setting saved before the next round: the file made
    for it, whole again, had no titles or places in it. Nor is a page that reads them meanwhile
    given the usual ones, to save with the language."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    pins = MapPins(pins=[Pin(country="Malaysia", town="Kuala A", lat=3.1, lon=101.6)])
    write_pins(ours.data_dir, pins)
    write_kinship_settings(ours.data_dir, KinshipSettings(titles=["long", "ngah", "andak"]))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    def lose(family: Family) -> None:
        app = family.data_dir / "settings" / "app.json"
        if damaged is None:
            app.unlink()
        else:
            app.write_bytes(damaged)

    for folder, family in ((keeper, ours), (relative, theirs)):
        lose(family)
        write_me(family.data_dir, MeSettings(person=UUID(SITI)))
        await folder.sync()
        lose(family)
        shown = read_kinship_settings(family.data_dir)
        write_kinship_settings(family.data_dir, shown.model_copy(update={"language": "ms"}))
        await folder.sync()
    await keeper.sync()
    await relative.sync()
    assert (await keeper.status()).changes == []
    for family in (ours, theirs):
        assert read_pins(family.data_dir) == pins
        assert read_kinship_settings(family.data_dir).titles == ["long", "ngah", "andak"]
        assert read_kinship_settings(family.data_dir).language == "ms"


async def test_a_removed_relative_loses_the_folder(tmp_path: Path, cloud: Cloud) -> None:
    keeper, ours, relative, theirs, folder = await two_computers(tmp_path, cloud)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="viewer"))
    await relative.sync()

    await keeper.remove(OneComputer(device=asking.device))
    assert RELATIVE not in cloud.items[folder].shared
    ours.graph["people"][0]["full_name"] = "Haji Hassan bin Ismail"
    await keeper.sync()
    await relative.sync()
    assert len(theirs.restores) == 1
    assert "isn't shared with this Google account" in (await relative.status()).problem
    removed = {member.name: member.role for member in (await keeper.status()).members}
    assert removed["Mak Long's laptop"] == "removed"


async def removed(tmp_path: Path, cloud: Cloud) -> tuple[FamilyFolder, str]:
    """The keeper's computer, having removed the relative's while Drive refused to unshare."""
    keeper, _, relative, _, folder = await two_computers(tmp_path, cloud)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="viewer"))
    await relative.sync()
    cloud.failing = {"unshare"}
    await keeper.remove(OneComputer(device=asking.device))  # done here, whatever Drive says
    return keeper, folder


async def test_a_removal_drive_refuses_is_finished_by_the_next_round(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, folder = await removed(tmp_path, cloud)
    status = await keeper.status()
    assert {member.name: member.role for member in status.members}["Mak Long's laptop"] == (
        "removed"
    )
    assert "Google Drive said no (500)" in status.problem
    assert RELATIVE in cloud.items[folder].shared

    await keeper.sync()  # Drive still refuses: still waiting
    assert RELATIVE in cloud.items[folder].shared
    cloud.failing = set()
    await keeper.sync()
    assert RELATIVE not in cloud.items[folder].shared
    assert (await keeper.status()).problem == ""
    again = computer(tmp_path, cloud, KEEPER, Family(tmp_path / "keeper-data"))
    assert again.setup is not None
    assert again.setup.unshare == []


async def test_an_account_asked_back_before_drive_unshared_it_stays_shared(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, folder = await removed(tmp_path, cloud)
    cloud.failing = set()
    await keeper.invite(Invite(email=RELATIVE.upper()))
    await keeper.sync()
    assert RELATIVE in cloud.items[folder].shared


async def test_the_recovery_code_is_shown_though_drive_fails_just_then(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper = computer(tmp_path, cloud, KEEPER, Family(tmp_path / "keeper-data", made_up_graph()))
    cloud.failing = {"upload"}
    code = await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
    status = await keeper.status()
    assert status.recovery_code == code  # there's no other copy of it
    assert "Google Drive said no (500)" in status.problem
    cloud.failing = set()
    await keeper.sync()
    assert any(item.name == "family.json" for item in cloud.items.values())
    assert (await keeper.status()).problem == ""


async def test_a_computer_turned_away_is_no_longer_asking(tmp_path: Path, cloud: Cloud) -> None:
    keeper, _, _, theirs, _ = await two_computers(tmp_path, cloud)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.refuse(OneComputer(device=asking.device))
    assert (await keeper.status()).asking == []
    with pytest.raises(NotFoundError):  # turned away: it asks again as a new computer, if need be
        await keeper.admit(Admit(device=asking.device, role="viewer"))
    with pytest.raises(RuleError):
        await keeper.start(StartFamily(family="Another", computer="PC"))  # one family here
    assert theirs.restores == []


async def test_the_keeper_puts_back_what_was_changed_in_drive(tmp_path: Path, cloud: Cloud) -> None:
    keeper, _, relative, theirs, _ = await two_computers(tmp_path, cloud)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="viewer"))
    record = next(item for item in cloud.items.values() if cloud.path(item.id).endswith(".chg"))
    original = record.data
    cloud.as_account(RELATIVE).tamper(record.id, b"not the keeper's")
    await keeper.sync()
    assert record.data == original
    await relative.sync()
    assert len(theirs.restores) == 1
    assert (await relative.status()).problem == ""


async def test_offline_and_signed_out_are_said_plainly(tmp_path: Path, cloud: Cloud) -> None:
    keeper, _, _, _, _ = await two_computers(tmp_path, cloud)
    cloud.offline = True
    await keeper.sync()
    assert "No internet" in (await keeper.status()).problem
    cloud.offline = False
    await keeper.sync()
    assert (await keeper.status()).problem == ""

    def ended(*_: object) -> list[Any]:
        raise SignedOutError("ended")

    assert keeper.mirror is not None
    keeper.mirror.drive.children = ended  # type: ignore[method-assign, assignment]
    await keeper.sync()
    status = await keeper.status()
    assert "sign in again" in status.problem
    assert status.email is None
    assert status.setup == "keeper"  # the family folder stays; only the sign-in went


async def test_what_is_kept_here_survives_a_restart(tmp_path: Path, cloud: Cloud) -> None:
    keeper, ours, _, _, _ = await two_computers(tmp_path, cloud)
    code = keeper.recovery_code
    assert code is not None
    again = computer(tmp_path, cloud, KEEPER, ours)
    status = await again.status()
    assert (status.setup, status.role, status.family) == ("keeper", "keeper", "Keluarga Contoh")
    assert status.recovery_code == code  # until the keeper says it's kept: no other copy
    kept = (ours.data_dir / "familyfolder" / "recovery-code.bin").read_bytes()
    assert code.encode() not in kept or sys.platform != "win32"  # locked, as the keys are
    again.recovery_seen()
    assert (await computer(tmp_path, cloud, KEEPER, ours).status()).recovery_code is None
    assert not (ours.data_dir / "familyfolder" / "recovery-code.bin").exists()
    keys = (ours.data_dir / "familyfolder" / "computer" / "computer.bin").read_bytes()
    if sys.platform == "win32":  # locked by Windows: nothing in it can be read
        assert keys.startswith(b"AncesTree protected 1")
        assert b"Hassan" not in keys
        assert b"Keluarga" not in keys
    else:  # a file only this user may read
        assert keys.startswith(b"AncesTree plain 1")


async def test_nothing_in_drive_names_the_family(tmp_path: Path, cloud: Cloud) -> None:
    keeper, ours, relative, _, _ = await two_computers(tmp_path, cloud)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="viewer"))
    await relative.sync()
    in_drive = b"".join(item.name.encode() + item.data for item in cloud.items.values())
    names = [b"Keluarga Contoh", b"Hassan", b"Siti", b"Pak Hassan", b"Mak Long"]
    assert [name for name in names if name in in_drive] == []
    local = ours.data_dir / "familyfolder" / "folder"
    in_the_copy = b"".join(path.read_bytes() for path in local.rglob("*") if path.is_file())
    assert [name for name in names if name in in_the_copy] == []


def test_a_sign_in_starts_at_googles_page_with_the_chosen_permission() -> None:
    from ancestree.familyfolder.google import SCOPES, SignIn

    sign_in = SignIn(Client("made-up-client", "made-up-secret"), hint="someone@example.com")
    try:
        assert sign_in.url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
        for scope in SCOPES:
            assert scope.replace(":", "%3A").replace("/", "%2F") in sign_in.url
        assert "code_challenge_method=S256" in sign_in.url
        assert "access_type=offline" in sign_in.url
        assert "login_hint=someone%40example.com" in sign_in.url
        assert sign_in.redirect.startswith("http://127.0.0.1:")
    finally:
        sign_in.close()


async def test_the_keeper_comes_back_on_a_new_computer_with_the_recovery_code(
    tmp_path: Path, cloud: Cloud
) -> None:
    ours = Family(tmp_path / "keeper-data", made_up_graph())
    keeper = computer(tmp_path, cloud, KEEPER, ours)
    code = await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))

    new_one = Family(tmp_path / "new-computer")
    again = computer(tmp_path, cloud, KEEPER, new_one)
    with pytest.raises(RuleError) as wrong:
        await again.recover(Recover(code="AAAA BBBB CCCC DDDD EEEE FFFF GG"))
    assert wrong.value.code == "not_recovered"
    assert (await again.status()).setup is None

    await again.recover(Recover(code=code.lower()))  # typed as it comes: case doesn't matter
    status = await again.status()
    assert (status.setup, status.role, status.family) == ("keeper", "keeper", "Keluarga Contoh")
    [restore] = new_one.restores
    assert restore["graph"] == ours.graph
    assert restore["backup_first"] is True  # the keeper's own computer: backed up first


# --- Changes sent back --------------------------------------------------------------------


def someone(graph: dict[str, Any], pid: str) -> dict[str, Any]:
    found: dict[str, Any] = next(p for p in graph["people"] if p["id"] == pid)
    return found


async def admitted(
    tmp_path: Path, cloud: Cloud, role: str = "contributor"
) -> tuple[FamilyFolder, Family, FamilyFolder, Family, str]:
    """The keeper's computer and a relative's, let in with `role`, the family received."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role=role))  # type: ignore[arg-type]
    await relative.sync()
    return keeper, ours, relative, theirs, asking.device


async def test_a_relatives_change_is_sent_and_waits_for_the_keeper(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs, device = await admitted(tmp_path, cloud)
    assert len(theirs.restores) == 1
    assert (await relative.status()).pending == 0
    assert relative.proposing
    assert not relative.editing

    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"  # changed on their computer
    await relative.sync()
    status = await relative.status()
    assert status.pending == 1
    assert status.sent_at is not None
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    assert (waiting.device, waiting.name, waiting.email, waiting.role, waiting.proposal) == (
        device,
        "Mak Long's laptop",
        RELATIVE,
        "contributor",
        1,
    )
    await relative.sync()  # nothing new since: nothing sent again
    await keeper.sync()
    assert [changes.proposal for changes in (await keeper.status()).changes] == [1]


async def test_the_keepers_next_family_comes_in_beneath_a_relatives_change(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    someone(ours.graph, SITI)["full_name"] = "Siti Aminah binti Hassan"  # the keeper's
    someone(ours.graph, HASSAN)["birth_year"] = 1950  # theirs too, of the same person
    await keeper.sync()
    await relative.sync()
    latest = theirs.restores[-1]["graph"]
    assert someone(latest, SITI)["full_name"] == "Siti Aminah binti Hassan"
    assert someone(latest, HASSAN)["nickname"] == "Pak Hassan"
    assert someone(latest, HASSAN)["birth_year"] == 1950
    assert (await relative.status()).pending == 1


async def test_the_keepers_next_story_comes_in_beneath_words_waiting_for_them(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The story stayed as it was on that computer until they were answered; and with more
    words written, the one before went back to the keeper as a change to theirs."""
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud)
    story, told = (each.data_dir / "people" / HASSAN / "biography.md" for each in (ours, theirs))
    story.parent.mkdir(parents=True, exist_ok=True)
    story.write_text("The story, first.\n", encoding="utf-8")
    await keeper.sync()
    await relative.sync()
    said = "\n## What people say\n\n> I remember him.\n\n— Ali <!-- said 0000000a -->\n"
    told.write_text(told.read_text(encoding="utf-8") + said, encoding="utf-8")
    await relative.sync()  # sent, and waiting

    story.write_text("Told better by the keeper.\n", encoding="utf-8")
    await keeper.sync()
    await relative.sync()

    now = told.read_text(encoding="utf-8")
    assert now.startswith("Told better by the keeper.")
    assert "I remember him." in now
    assert relative._clashes() == set()
    assert (await relative.status()).pending == 1


async def test_a_relatives_change_that_wont_read_comes_in_as_the_keepers_and_is_said(
    tmp_path: Path, cloud: Cloud
) -> None:
    """A date this computer left broken, as before 0.8.7 (#3): checked as it's taken in,
    the keeper's person comes in instead, and the family folder says so."""
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN).update(birth_year=1950, birth_month=2, birth_day=31)
    someone(ours.graph, SITI)["occupation"] = "Teacher"  # the keeper's, so the family moves on
    await keeper.sync()
    await relative.sync()

    latest = theirs.restores[-1]["graph"]
    assert "birth_day" not in someone(latest, HASSAN)
    assert someone(latest, SITI)["occupation"] == "Teacher"
    status = await relative.status()
    assert "What this computer changed about Hassan bin Ismail can't be read" in status.problem
    assert "February 1950 has no day 31" in status.problem
    assert status.through


async def test_once_answered_what_was_sent_goes_and_what_came_after_stays(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs, device = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()  # sent: its first proposal
    someone(theirs.graph, SITI)["occupation"] = "Teacher"  # changed after
    await keeper.sync()
    # The keeper's review needs the database: here, its computer answers as the review would.
    assert isinstance(keeper.computer, Keeper)
    keeper.computer.answer(device, 1, ["Hassan bin Ismail: Nickname"], "Not that one, please")
    await keeper.sync()
    await relative.sync()

    status = await relative.status()
    assert [(a.left_out, a.note) for a in status.answers] == [
        (["Hassan bin Ismail: Nickname"], "Not that one, please")
    ]
    latest = theirs.restores[-1]["graph"]
    assert "nickname" not in someone(latest, HASSAN)
    assert someone(latest, SITI)["occupation"] == "Teacher"
    relative.answers_seen()
    assert (await relative.status()).answers == []
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    assert waiting.proposal == 2  # what came after, sent once the first was answered


async def test_changes_sent_before_hearing_back_wait_for_fresher_ones(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs, device = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()  # proposal 1
    await keeper.sync()
    assert isinstance(keeper.computer, Keeper)
    keeper.computer.answer(device, 1, ["Hassan bin Ismail: Nickname"], "")
    someone(theirs.graph, SITI)["occupation"] = "Teacher"
    assert isinstance(relative.computer, Member)
    relative.computer.receive = lambda: 0  # type: ignore[method-assign]  # the answer's on its way
    await relative.sync()  # proposal 2, made before it heard back
    await keeper.sync()
    assert (await keeper.status()).changes == []  # it stands for 1, already answered
    del relative.computer.receive
    await relative.sync()  # it hears back, and sends what's still new: proposal 3
    await keeper.sync()
    assert [changes.proposal for changes in (await keeper.status()).changes] == [3]


async def test_a_change_put_back_here_is_withdrawn(tmp_path: Path, cloud: Cloud) -> None:
    keeper, _, relative, theirs, _ = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    del someone(theirs.graph, HASSAN)["nickname"]
    await relative.sync()  # sent again, changing nothing
    assert (await relative.status()).pending == 0
    await keeper.sync()
    assert (await keeper.status()).changes == []  # answered by itself
    await relative.sync()
    assert (await relative.status()).answers == []


async def test_a_viewer_sends_nothing_but_its_words_nor_does_moving_people_on_the_tree(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs, _ = await admitted(tmp_path, cloud, role="viewer")
    assert not relative.proposing
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    await keeper.sync()
    assert (await keeper.status()).changes == []

    keeper2, _, relative2, theirs2, _ = await admitted(tmp_path / "again", Cloud())
    someone(theirs2.graph, HASSAN).update(layout_x=120.0, layout_y=40.0)
    await relative2.sync()
    assert (await relative2.status()).pending == 0
    await keeper2.sync()
    assert (await keeper2.status()).changes == []


# --- Put right in 0.3.1 -------------------------------------------------------------------------


def records_in(cloud: Cloud) -> int:
    """The change sets in the family's record, as Drive holds them."""
    return sum(1 for item in cloud.items.values() if item.name.endswith(".chg"))


async def test_the_keeper_back_on_a_new_computer_takes_over_and_the_old_one_stops(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, _, _, folder = await two_computers(tmp_path, cloud)
    code = keeper.recovery_code
    assert code is not None
    await keeper.sync()  # the relative's request to join is gathered here

    new_one = Family(tmp_path / "new-computer")
    again = computer(tmp_path, cloud, KEEPER, new_one)
    await again.recover(Recover(code=code))
    await again.sync()
    in_the_family_folder = [item for item in cloud.items.values() if cloud.inside(item, folder)]
    paths = [cloud.path(item.id) for item in in_the_family_folder]
    assert not [path for path in paths if "/join/" in path or "/inbox/" in path]  # relatives'
    assert {item.owner for item in in_the_family_folder} == {KEEPER}
    assert [ask.name for ask in (await again.status()).asking] == ["Mak Long's laptop"]

    published = records_in(cloud)
    someone(ours.graph, HASSAN)["full_name"] = "Haji Hassan bin Ismail"  # on the old computer
    await keeper.sync()
    status = await keeper.status()
    assert (status.replaced, status.may_leave, status.problem) == (True, True, REPLACED)
    assert (status.asking, status.changes) == ([], [])
    assert records_in(cloud) == published  # nothing more from the old computer: no split
    with pytest.raises(RuleError) as stopped:
        await keeper.invite(Invite(email="cousin@example.com"))
    assert stopped.value.code == "replaced"
    assert (await again.status()).problem == ""  # the new keeper carries on

    await keeper.leave()  # set aside; to keep the family there again, recover there
    assert (await keeper.status()).setup is None


@pytest.mark.parametrize("missing", [False, True])
async def test_a_computer_the_record_no_longer_follows_reads_it_again_or_says_so(
    tmp_path: Path, cloud: Cloud, missing: bool
) -> None:
    """The family folder in Drive put back to an older state, by whoever holds the account, and
    the keeper then back on a new computer: a relative that had something newer never received
    another change, and said it was in step. It reads the record again; and says so while a
    change set on the way to it is missing."""
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud)
    code = await keeper.new_recovery_code()
    older = {item.id: replace(item, shared=dict(item.shared)) for item in cloud.items.values()}
    someone(ours.graph, SITI)["nickname"] = "Yang"
    await keeper.sync()
    await relative.sync()
    assert someone(theirs.graph, SITI)["nickname"] == "Yang"

    cloud.items = older
    family = Family(tmp_path / "new-data")
    new = computer(tmp_path, cloud, KEEPER, family)
    await new.recover(Recover(code=code))
    await new.sync()
    word = max(item.name for item in cloud.items.values() if item.name.endswith(".chg"))
    for nickname in ("Uda", "Alang"):
        someone(family.graph, SITI)["nickname"] = nickname
        await new.sync()
        for item in list(cloud.items.values()):  # nor any later snapshot to start from
            if missing and (item.name == word or item.name.endswith(".snap")):
                del cloud.items[item.id]
        await relative.sync()
    if missing:
        assert someone(theirs.graph, SITI)["nickname"] == "Yang"  # none of it can come in here
        status = await relative.status()
        assert status.problem == LEFT_BEHIND
        assert status.trouble == "behind"  # never "In step", with a tick
    else:
        assert someone(theirs.graph, SITI)["nickname"] == "Alang"
        assert (await relative.status()).problem == ""


async def test_a_keeper_back_before_every_photo_has_come_publishes_nothing_yet(
    tmp_path: Path, cloud: Cloud
) -> None:
    ours = Family(tmp_path / "keeper-data", made_up_graph())
    photo = ours.data_dir / "people" / HASSAN / "profile" / "original.jpg"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"\xff\xd8 a made-up photo")
    keeper = computer(tmp_path, cloud, KEEPER, ours)
    code = await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
    blob = next(item for item in cloud.items.values() if "/files/" in cloud.path(item.id))
    hidden = cloud.items.pop(blob.id)  # not listed yet, as Drive sometimes is for a while
    published = records_in(cloud)

    new_one = Family(tmp_path / "new-computer")  # nobody here yet
    again = computer(tmp_path, cloud, KEEPER, new_one)
    await again.recover(Recover(code=code))
    assert new_one.restores == []
    status = await again.status()
    assert "still arriving" in status.problem
    assert status.coming_back  # said as such, not as being in step
    assert records_in(cloud) == published + 1  # only the word that it keeps the family now
    await again.sync()
    assert records_in(cloud) == published + 1  # never everyone taken out, for want of a photo

    cloud.items[hidden.id] = hidden
    await again.sync()
    [restore] = new_one.restores
    assert restore["graph"] == ours.graph
    assert restore["files"][f"people/{HASSAN}/profile/original.jpg"] == b"\xff\xd8 a made-up photo"
    assert restore["backup_first"] is True
    await again.sync()
    assert records_in(cloud) == published + 1  # the family as it was: nothing to publish
    assert (await again.status()).problem == ""


async def test_a_new_recovery_code_and_the_old_one_opens_nothing(
    tmp_path: Path, cloud: Cloud
) -> None:
    ours = Family(tmp_path / "keeper-data", made_up_graph())
    keeper = computer(tmp_path, cloud, KEEPER, ours)
    old = await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
    keeper.recovery_seen()
    new = await keeper.new_recovery_code()
    assert new != old
    assert (await keeper.status()).recovery_code == new
    assert (await computer(tmp_path, cloud, KEEPER, ours).status()).recovery_code == new  # kept
    recovery = sorted(
        cloud.path(item.id) for item in cloud.items.values() if "/recovery/" in cloud.path(item.id)
    )
    assert recovery == [f"{folder_name(keeper)}/recovery/000002.bin"]
    assert [item.name for item in cloud.binned.values()] == ["000001.bin"]  # in the bin, a while
    assert not (keeper.local / "recovery" / "000001.bin").exists()
    await keeper.sync()  # not put back by repair
    assert [item.name for item in cloud.items.values() if item.name == "000001.bin"] == []

    with pytest.raises(RuleError) as wrong:
        await computer(tmp_path, cloud, KEEPER, Family(tmp_path / "old-code")).recover(
            Recover(code=old)
        )
    assert wrong.value.code == "not_recovered"
    again = computer(tmp_path, cloud, KEEPER, Family(tmp_path / "new-code"))
    await again.recover(Recover(code=new))
    assert (await again.status()).setup == "keeper"


async def test_changes_that_cant_be_read_can_still_be_turned_down(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, _, device = await admitted(tmp_path, cloud)
    assert isinstance(relative.computer, Member)
    assert relative.setup is not None
    relative.computer.send(
        [], family="bm90IGEgZmFtaWx5", answered=0, base=relative.setup.restored_seq, changed=1
    )  # "not a family": damaged on its way
    await relative.sync()  # sends it up
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    with pytest.raises(RuleError) as unreadable:
        await keeper.review(device, waiting.proposal, ReviewChanges())
    assert unreadable.value.code == "unreadable_changes"
    assert "Take none of it" in unreadable.value.message

    await keeper.turn_down(device, TurnDown(proposal=waiting.proposal, note="Again, please"))
    assert (await keeper.status()).changes == []
    await relative.sync()
    [answer] = (await relative.status()).answers
    assert (answer.left_out, answer.note) == ([UNREADABLE], "Again, please")


async def test_changes_that_cant_be_read_say_so_without_pythons_words(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The review's #16: Python's own words reached the message.
    keeper, _, relative, _, device = await admitted(tmp_path, cloud)
    assert isinstance(relative.computer, Member)
    assert relative.setup is not None
    relative.computer.send(
        [], family="bm90IGEgZmFtaWx5", answered=0, base=relative.setup.restored_seq, changed=1
    )
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes

    def raw(packed: str) -> object:
        raise ValueError("Invalid isoformat string: 'kelmarin'")

    monkeypatch.setattr(familyfolder_service, "unpack", raw)
    with pytest.raises(RuleError) as unreadable:
        await keeper.review(device, waiting.proposal, ReviewChanges())
    assert "isoformat" not in unreadable.value.message
    assert "(something unexpected went wrong)" in unreadable.value.message


async def test_drive_trouble_comes_back_as_a_sentence(tmp_path: Path, cloud: Cloud) -> None:
    keeper = computer(tmp_path, cloud, KEEPER, Family(tmp_path / "keeper-data", made_up_graph()))
    cloud.failing = {"create_folder"}
    with pytest.raises(RuleError) as failed:
        await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
    assert failed.value.code == "drive_said_no"
    assert (await keeper.status()).setup is None
    cloud.failing, cloud.offline = set(), True
    with pytest.raises(RuleError) as offline:
        await keeper.shared()
    assert offline.value.code == "offline"
    with pytest.raises(RuleError) as offline:
        await keeper.recover(Recover(code="AAAA BBBB CCCC DDDD EEEE FFFF GG"))
    assert offline.value.code == "offline"
    cloud.offline = False
    await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))

    def ended(*_: object) -> None:
        raise SignedOutError("ended")

    assert keeper.drive is not None
    keeper.drive.share = ended  # type: ignore[method-assign, assignment]
    with pytest.raises(RuleError) as signed_out:
        await keeper.invite(Invite(email=RELATIVE))
    assert signed_out.value.code == "signed_out"
    status = await keeper.status()
    assert (status.email, status.setup) == (None, "keeper")  # signed out; the folder stays


async def test_a_second_family_folder_in_one_google_account_is_asked_about_first(
    tmp_path: Path, cloud: Cloud
) -> None:
    """It may be this family's, to keep again with the recovery code (0.3.1); or another
    family's, beside it (0.4.0)."""
    keeper = computer(tmp_path, cloud, KEEPER, Family(tmp_path / "keeper-data", made_up_graph()))
    await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
    another = computer(tmp_path, cloud, KEEPER, Family(tmp_path / "another-family"))
    with pytest.raises(RuleError) as refused:
        await another.start(StartFamily(family="Keluarga Contoh", computer="Laptop"))
    assert (refused.value.code, refused.value.details) == ("family_folder_exists", {"count": 1})
    assert family_folders(cloud) == [folder_name(keeper)]

    await another.start(StartFamily(family="Keluarga Lain", computer="Laptop", another=True))
    assert sorted(family_folders(cloud)) == sorted([folder_name(keeper), folder_name(another)])
    assert family_of(keeper) != family_of(another)


async def test_one_relatives_folder_drive_wont_give_holds_up_no_one(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud, role="viewer")
    real = keeper._relatives_mirror

    def refusing(drive: Any, folder: str, device: str, here: Path | None = None) -> Mirror:
        mirror = real(drive, folder, device, here)

        def pull(doubted: object = ()) -> int:
            raise DriveError(403, "The user does not have sufficient permissions for this file.")

        mirror.pull = pull  # type: ignore[method-assign]
        return mirror

    keeper._relatives_mirror = refusing  # type: ignore[method-assign]
    someone(ours.graph, SITI)["full_name"] = "Siti Aminah binti Hassan"
    await keeper.sync()
    problem = (await keeper.status()).problem
    assert "Mak Long's laptop" in problem
    assert "(403)" in problem
    await relative.sync()  # the family still reached everyone
    assert someone(theirs.restores[-1]["graph"], SITI)["full_name"] == "Siti Aminah binti Hassan"


async def test_one_relatives_folder_full_of_folders_holds_up_no_one(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A relative can put anything in their own folder in Drive: thousands of folders there kept
    every round at them, one question to Google each, and nobody else heard from the keeper."""
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud, role="viewer")
    drive = cloud.as_account(RELATIVE)
    assert relative.setup is not None
    for n in range(2_000):
        drive.create_folder(f"f{n}", relative.setup.own_folder)
    seconds = itertools.count()  # one for each question
    monkeypatch.setattr("ancestree.familyfolder.mirror.time.monotonic", lambda: next(seconds))
    monkeypatch.setattr("ancestree.services.familyfolder.monotonic", lambda: next(seconds))
    cloud.calls = 0
    someone(ours.graph, SITI)["full_name"] = "Siti Aminah binti Hassan"
    await keeper.sync()
    assert cloud.calls < 300
    problem = (await keeper.status()).problem
    assert "Mak Long's laptop" in problem
    assert "too much in their folder" in problem
    await relative.sync()  # the family still reached everyone
    assert someone(theirs.restores[-1]["graph"], SITI)["full_name"] == "Siti Aminah binti Hassan"


async def test_a_relatives_own_trash_stays_when_the_family_arrives(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    tomb = theirs.data_dir / "trash" / "2026-10-03T10-00-00_someone" / "tombstone.json"
    tomb.parent.mkdir(parents=True)
    tomb.write_text('{"format": 1}', encoding="utf-8")
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()
    in_trash = "trash/2026-10-03T10-00-00_someone/tombstone.json"
    assert in_trash not in theirs.restores[0]["files"]  # the first time: its own family, backed up

    someone(ours.graph, SITI)["full_name"] = "Siti Aminah binti Hassan"
    await keeper.sync()
    await relative.sync()
    assert theirs.restores[-1]["files"][in_trash] == b'{"format": 1}'  # after: its own Trash


async def test_a_viewers_own_arrangement_stays_when_the_family_arrives(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud, role="viewer")
    someone(theirs.graph, HASSAN).update(layout_x=120.0, layout_y=40.0)  # dragged on their tree
    someone(ours.graph, SITI).update(
        full_name="Siti Aminah binti Hassan", layout_x=-50.0, layout_y=10.0
    )  # the keeper's
    await keeper.sync()
    await relative.sync()
    latest = theirs.restores[-1]["graph"]
    hassan, siti = someone(latest, HASSAN), someone(latest, SITI)
    assert (hassan["layout_x"], hassan["layout_y"]) == (120.0, 40.0)
    assert siti["layout_x"] == -50.0  # moved by the keeper, not here
    assert siti["full_name"] == "Siti Aminah binti Hassan"


async def test_a_relative_leaves_keeping_the_family_and_the_keeper_stays(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs, device = await admitted(tmp_path, cloud)
    assert not (await keeper.status()).may_leave
    with pytest.raises(RuleError) as stays:
        await keeper.leave()
    assert stays.value.code == "keeper_stays"

    assert (await relative.status()).may_leave
    await relative.leave()
    status = await relative.status()
    assert (status.setup, status.email, status.may_leave) == (None, None, False)
    assert relative.editing  # its family is its own again
    assert not (theirs.data_dir / "familyfolder").exists()
    assert len(list(theirs.data_dir.glob("familyfolder-left-*"))) == 1  # set aside, never deleted
    assert len(theirs.restores) == 1  # the family here stays as it was

    relative._signed_in(Client("made-up-client", "made-up-secret"), Tokens("r", RELATIVE))
    [shared] = await relative.shared()
    await relative.join(JoinFamily(folder=shared.id, computer="Mak Long's laptop"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    assert asking.device != device  # asking afresh, as a new computer


async def test_leaving_the_family_forgets_the_sign_in_to_google(
    tmp_path: Path, cloud: Cloud
) -> None:
    """What's set aside is for the family's sake; a sign-in that reads the whole Google Drive,
    kept where the app neither shows it nor can sign it out, is for no one's."""
    _, _, relative, theirs, _ = await admitted(tmp_path, cloud)
    Tokens("refresh", RELATIVE).save(relative.dir / "google.bin")

    await relative.leave()

    [aside] = theirs.data_dir.glob("familyfolder-left-*")
    assert (aside / "computer").is_dir()  # its keys, set aside with the rest
    assert list(theirs.data_dir.rglob("google.bin")) == []


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps an open file where it is")
async def test_how_a_family_stands_is_kept_though_a_program_looks_at_it(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A virus scanner opens each file as it's made, for a moment, and Windows then won't rename
    it: a round failed for it, or leaving signed out and stayed in the family."""
    _, _, relative, _theirs, _ = await admitted(tmp_path, cloud)
    looked: set[str] = set()
    for name in ("rename", "replace"):
        go = getattr(Path, name)

        def looking(self: Path, target: Path, go: Any = go) -> Path:
            if self.name not in looked:
                looked.add(self.name)
                raise PermissionError(13, "The process cannot access the file")
            gone: Path = go(self, target)
            return gone

        monkeypatch.setattr(Path, name, looking)
    monkeypatch.setattr(files, "_WAITS", (0.0,))

    assert relative.setup is not None
    relative.setup.computer = "Mak Long's new laptop"
    relative._save_setup()
    assert "new laptop" in (relative.dir / "setup.json").read_text(encoding="utf-8")
    await relative.leave()
    assert not relative.dir.exists()
    assert {"setup.json.part", "familyfolder"} <= looked


async def test_a_part_kept_elsewhere_never_stops_the_app(tmp_path: Path, cloud: Cloud) -> None:
    _, _, _, theirs, _ = await admitted(tmp_path, cloud)
    kept = theirs.data_dir / "familyfolder"
    (kept / "computer" / "computer.bin").write_bytes(b"AncesTree protected 1\nanother computer's")
    (kept / "google.bin").write_bytes(b"not a secret AncesTree kept")
    again = FamilyFolder(
        Context(None, "neo4j", theirs.data_dir),  # type: ignore[arg-type]
        client=Client("made-up-client", "made-up-secret"),
        drive=lambda session: cloud.as_account(session.email),
        graph=theirs.export,
        restore=theirs.restore,
    )
    status = await again.status()
    assert (status.broken, status.may_leave, status.email) == (True, True, None)
    assert "can't be opened here" in status.problem
    await again.sync()  # nothing to do, and nothing fails
    assert not again.editing  # a relative's family still isn't changed here

    await again.leave()
    status = await again.status()
    assert (status.setup, status.broken, status.problem) == (None, False, "")
    assert again.editing


def started(cloud: Cloud, family: Family, email: str) -> FamilyFolder:
    """AncesTree opened again on a computer, its sign-in to Google as it was."""
    folder = computer(family.data_dir, cloud, email, family)
    folder._make_mirror()
    return folder


@pytest.mark.parametrize("held", ["setup.json", "computer.bin", "received.json", "mirror.json"])
async def test_a_part_in_use_as_the_app_starts_is_opened_once_its_free(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch, held: str
) -> None:
    """An antivirus with one of its files open as AncesTree started was said to be keys that
    can't be opened here, and to leave the family folder."""
    _, _, _, theirs, _ = await admitted(tmp_path, cloud)
    read = Path.read_bytes

    def busy(self: Path) -> bytes:
        if self.name == held:
            raise PermissionError(13, "The process cannot access the file")
        return read(self)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "read_bytes", busy)
        patched.setattr(Path, "read_text", lambda self, **_: busy(self).decode())
        patched.setattr(files, "_WAITS", ())
        again = started(cloud, theirs, RELATIVE)
        await again.sync()
        status = await again.status()
        if held in ("setup.json", "computer.bin"):
            assert "Another program" in status.problem
            assert not status.may_leave
            with pytest.raises(RuleError) as refused:
                await again.leave()
            assert refused.value.code == "in_use"
    await again.sync()
    status = await again.status()
    assert (status.broken, status.problem, status.role) == (False, "", "contributor")


async def test_what_a_later_version_keeps_of_its_part_is_left_aside(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, *_ = await admitted(tmp_path, cloud)
    path = keeper.dir / "setup.json"
    path.write_text(json.dumps({**json.loads(path.read_bytes()), "colour": "teal"}), "utf-8")
    status = await started(cloud, ours, KEEPER).status()
    assert (status.broken, status.setup) == (False, "keeper")


async def test_keys_whose_setup_is_gone_are_never_started_over(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The keeper's computer without its setup.json seemed to take part in no family folder:
    starting one deleted its keys, which are nowhere else."""
    keeper, ours, *_ = await admitted(tmp_path, cloud)
    (keeper.dir / "setup.json").unlink()
    again = started(cloud, ours, KEEPER)
    status = await again.status()
    assert (status.broken, status.may_leave) == (True, True)
    with pytest.raises(RuleError):
        await again.start(StartFamily(family="Keluarga Contoh", computer="PC", another=True))
    assert (keeper.data / "computer.bin").is_file()
    await again.leave()  # set aside, never deleted
    assert len(list(ours.data_dir.glob("familyfolder-left-*/computer/computer.bin"))) == 1


@pytest.mark.parametrize("what", [b"", bytes(400), b'{"format": 1', b"[1]"])
async def test_a_damaged_note_of_the_family_received_loses_no_change(
    tmp_path: Path, cloud: Cloud, what: bytes
) -> None:
    """What a relative changed is told by comparing with the family as it last arrived. That
    file damaged, nothing they changed was sent any more, and nothing said so; and the
    keeper's next family took its place."""
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    (relative.dir / "received.json").write_bytes(what)
    again = started(cloud, theirs, RELATIVE)
    someone(ours.graph, SITI)["occupation"] = "Guru"  # the keeper's, come meanwhile
    await keeper.sync()
    await again.sync()
    assert someone(theirs.graph, SITI)["occupation"] == "Guru"
    assert someone(theirs.graph, HASSAN)["nickname"] == "Pak Hassan"
    assert (await again.status()).pending == 1
    await keeper.sync()
    assert [changes.changed for changes in (await keeper.status()).changes] == [1]


async def test_changes_that_cant_be_told_apart_are_backed_up_and_said(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Damaged only once a newer family is on its way: the backup made first holds them."""
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    someone(ours.graph, SITI)["occupation"] = "Guru"
    await keeper.sync()
    (relative.dir / "received.json").write_bytes(b"")
    await relative.sync()
    assert someone(theirs.graph, SITI)["occupation"] == "Guru"
    assert theirs.restores[-1]["backup_first"]
    assert "it's in the backup made just before" in (await relative.status()).problem


async def test_a_file_from_drive_damaged_here_comes_again(tmp_path: Path, cloud: Cloud) -> None:
    """What a relative sent, damaged or gone on the keeper's disk, never came for review."""
    keeper, ours, relative, theirs, _ = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    await keeper.sync()
    [sent] = keeper.local.glob("inbox/*/*.prop")
    for damage in (sent.unlink, lambda: sent.write_bytes(bytes(sent.stat().st_size))):
        damage()
        again = started(cloud, ours, KEEPER)
        await again.sync()  # doesn't check out: asked for again
        await again.sync()
        status = await again.status()
        assert [changes.changed for changes in status.changes] == [1]


@pytest.mark.parametrize("name", ["clashes.json", "named.json", "mirror.json"])
@pytest.mark.parametrize("what", [b"5", b"[7]", b'{"a": 7, "files": {"b": 7}, "folders": 7}'])
async def test_a_file_out_of_shape_never_stops_the_family_keeping_in_step(
    tmp_path: Path, cloud: Cloud, name: str, what: bytes
) -> None:
    _, _, relative, theirs, _ = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    (relative.dir / name).write_bytes(what)
    again = started(cloud, theirs, RELATIVE)
    await again.sync()
    status = await again.status()
    assert (status.problem, status.pending) == ("", 1)


# --- Each family's own Google project, and invitations (0.4.0) ---------------------------------


def client_file(client_id: str, project: str = "keluarga-contoh") -> str:
    """A client's file, as Google's console gives it for one of the Desktop app type."""
    return json.dumps(
        {
            "installed": {
                "client_id": client_id,
                "project_id": project,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_secret": "made-up-secret",
                "redirect_uris": ["http://localhost"],
            }
        }
    )


OUR_PROJECT = client_file("123456789012-ourclient.apps.googleusercontent.com")
SAME_PROJECT = client_file("123456789012-newclient.apps.googleusercontent.com")
OTHER_PROJECT = client_file("987654321098-theirclient.apps.googleusercontent.com", "keluarga-lain")


@pytest.fixture(autouse=True)
def no_client_named(monkeypatch: pytest.MonkeyPatch) -> None:
    """A client named while developing would stand in for every family's own."""
    monkeypatch.delenv("ANCESTREE_GOOGLE_CLIENT", raising=False)


def fresh(cloud: Cloud, family: Family) -> FamilyFolder:
    """A family on a new install, or the same one after a restart: what it kept, and no more."""
    return FamilyFolder(
        Context(None, "neo4j", family.data_dir),  # type: ignore[arg-type]
        drive=lambda session: cloud.as_account(session.email),
        graph=family.export,
        restore=family.restore,
    )


def signed_in(folder: FamilyFolder, email: str) -> None:
    """As a sign-in through the family's own project would leave it."""
    assert folder.client is not None
    folder._signed_in(folder.client, Tokens("r", email))
    folder._make_mirror()


async def keeper_with_project(
    tmp_path: Path, cloud: Cloud, name: str = "our-keeper", email: str = KEEPER
) -> tuple[FamilyFolder, Family]:
    """A keeper who gave the family its own Google project, signed in and started it."""
    ours = Family(tmp_path / name, made_up_graph())
    keeper = fresh(cloud, ours)
    await keeper.use_project(OUR_PROJECT)
    signed_in(keeper, email)
    await keeper.start(StartFamily(family="Keluarga Contoh", computer="Pak Hassan's PC"))
    keeper.recovery_seen()
    return keeper, ours


async def test_a_family_signs_in_through_its_own_google_project(
    tmp_path: Path, cloud: Cloud
) -> None:
    ours = Family(tmp_path / "keeper-data", made_up_graph())
    keeper = fresh(cloud, ours)
    status = await keeper.status()
    assert (status.available, status.project) == (False, "")  # no release carries a client
    with pytest.raises(RuleError) as none:
        await keeper.sign_in()
    assert none.value.code == "no_google_client"

    await keeper.use_project(OUR_PROJECT)
    status = await keeper.status()
    assert (status.available, status.project, status.project_invited) == (
        True,
        "keluarga-contoh",
        False,
    )
    again = fresh(cloud, ours)  # kept with the family: there after a restart
    assert again.client == keeper.client


class Answered:
    """A sign-in Google has answered, as `SignIn` is once the browser comes back to it."""

    def __init__(self, client: Client, email: str) -> None:
        self.client, self.email = client, email
        self.answer, self.expired = "a code", False

    def finish(self) -> Tokens:
        return Tokens(f"refresh of {self.email}", self.email)

    def close(self) -> None:
        pass


async def test_a_sign_in_is_forgotten_here_and_never_given_back_to_google(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Google takes a sign-in given back as the end of every sign-in of that account through the
    family's project: the keeper's own laptop, with the same account, would be signed out too.
    So whether it's turned away, can't be looked up, is signed out, or was made with a client
    left behind, a sign-in is forgotten on this computer alone, and Google is told nothing
    (0.6.0; until then, each was given back)."""
    asked: list[str] = []

    def post(url: str, form: dict[str, str]) -> dict[str, Any]:
        asked.append(url)
        return {}

    monkeypatch.setattr(google, "_post", post)
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    assert keeper.client is not None
    kept = keeper.dir / "google.bin"

    # Another account, as a browser holding two will offer: refused, and nothing kept.
    keeper.signing_in = Answered(keeper.client, RELATIVE)  # type: ignore[assignment]
    status = await keeper.status()
    assert status.problem.startswith(f"That was {RELATIVE}. This computer's family folder")
    assert not kept.exists()

    # One Drive can't look up just then.
    cloud.failing.add("account")
    keeper.signing_in = Answered(keeper.client, KEEPER)  # type: ignore[assignment]
    assert (await keeper.status()).problem == "Google Drive said no (500): Internal Error"
    assert not kept.exists()
    cloud.failing.clear()

    keeper.signing_in = Answered(keeper.client, KEEPER)  # type: ignore[assignment]
    status = await keeper.status()
    assert (status.email, status.problem) == (KEEPER, "")
    assert kept.exists()

    await keeper.sign_out()
    assert (await keeper.status()).email is None
    assert not kept.exists()

    keeper.signing_in = Answered(keeper.client, KEEPER)  # type: ignore[assignment]
    assert (await keeper.status()).email == KEEPER
    await keeper.use_project(SAME_PROJECT)  # a new client: the old one's sign-in forgotten
    assert (await keeper.status()).email is None
    assert not kept.exists()

    assert asked == []  # Google was told nothing, at any step


async def test_a_file_that_isnt_a_desktop_apps_client_is_refused(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper = fresh(cloud, Family(tmp_path / "keeper-data"))
    web = json.dumps({"web": {"client_id": "1-a.apps.googleusercontent.com", "client_secret": "s"}})
    no_secret = client_file("123456789012-x.apps.googleusercontent.com").replace(
        "made-up-secret", " "
    )
    for text, says in (
        (web, "web application"),
        ("{ not the file", "can't be read"),
        (json.dumps({"installed": {"client_id": "nope", "client_secret": "s"}}), "no Desktop app"),
        (no_secret, "no secret"),
    ):
        with pytest.raises(RuleError) as refused:
            await keeper.use_project(text)
        assert refused.value.code == "not_a_client_file"
        assert says in refused.value.message
    assert keeper.client is None


def test_the_client_file_saved_again_is_the_one_the_keeper_gave() -> None:
    """Save it again…, before AncesTree is removed: the file in Google's own form, under
    its own name, that AncesTree takes again on the computer the keeper comes back on."""
    given = client_file("123456789012-newclient.apps.googleusercontent.com")
    client = Client.from_file(given)
    again = client.as_file()
    assert json.loads(again) == {
        "installed": {
            **json.loads(given)["installed"],
            "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
        }
    }
    assert Client.from_file(again.decode()) == client
    assert client.file_name == (
        "client_secret_123456789012-newclient.apps.googleusercontent.com.json"
    )
    unnamed = Client("123456789012-x.apps.googleusercontent.com", "made-up-secret")
    assert "project_id" not in json.loads(unnamed.as_file())["installed"]


async def test_once_started_only_its_projects_clients_keep_the_family_folder(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    with pytest.raises(RuleError) as other:
        await keeper.use_project(OTHER_PROJECT)
    assert other.value.code == "other_project"
    assert "keluarga-contoh" in other.value.message

    await keeper.use_project(SAME_PROJECT)  # a new client, in the same project
    status = await keeper.status()
    assert (status.setup, status.project) == ("keeper", "keluarga-contoh")
    assert status.email is None  # a sign-in belongs to the client it was made with
    signed_in(keeper, KEEPER)
    await keeper.sync()
    assert (await keeper.status()).problem == ""


async def test_a_relative_joins_with_the_invitation(tmp_path: Path, cloud: Cloud) -> None:
    keeper, ours = await keeper_with_project(tmp_path, cloud)
    await keeper.invite(Invite(email=RELATIVE))
    invitation = keeper.invitation()
    assert invitation.client.project == "keluarga-contoh"
    assert "Keluarga" not in invitation.text()  # nothing of the family's own

    theirs = Family(tmp_path / "relative-data")
    relative = fresh(cloud, theirs)
    text = invitation.text()
    # As a message app may break it across lines, with words around it.
    await relative.take_invitation(f"Join us in AncesTree! Paste this:\n{text[:40]}\n{text[40:]}")
    status = await relative.status()
    assert (status.invited, status.project, status.project_invited) == (
        True,
        "keluarga-contoh",
        True,
    )
    assert fresh(cloud, theirs).invited == family_of(keeper)  # kept across a restart
    signed_in(relative, RELATIVE)
    await relative.join(JoinFamily(computer="Mak Long's laptop"))
    status = await relative.status()
    assert (status.setup, status.role, status.invited) == ("member", "waiting", False)

    await keeper.sync()
    [asking] = (await keeper.status()).asking
    assert (asking.name, asking.email) == ("Mak Long's laptop", RELATIVE)
    await keeper.admit(Admit(device=asking.device, role="viewer"))
    await relative.sync()
    assert [restore["graph"] for restore in theirs.restores] == [ours.graph]


async def test_an_invitation_says_so_until_the_folder_is_shared(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    relative = fresh(cloud, Family(tmp_path / "relative-data"))
    await relative.take_invitation(keeper.invitation().text())
    signed_in(relative, RELATIVE)
    with pytest.raises(RuleError) as not_yet:
        await relative.join(JoinFamily(computer="Mak Long's laptop"))
    assert not_yet.value.code == "not_shared_yet"
    assert RELATIVE in not_yet.value.message
    assert (await relative.status()).invited  # still waiting to ask

    await keeper.invite(Invite(email=RELATIVE))
    await relative.join(JoinFamily(computer="Mak Long's laptop"))
    assert (await relative.status()).role == "waiting"


async def test_what_isnt_an_invitation_is_said_plainly(tmp_path: Path, cloud: Cloud) -> None:
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    relative = fresh(cloud, Family(tmp_path / "relative-data"))
    whole = keeper.invitation().text()
    for pasted, says in (
        ("Hello!", "isn't an AncesTree invitation"),
        (whole[:30] + whole[36:], "isn't whole"),  # a piece lost on the way
    ):
        with pytest.raises(RuleError) as refused:
            await relative.take_invitation(pasted)
        assert refused.value.code == "not_an_invitation"
        assert says in refused.value.message
    assert relative.client is None


async def test_invitations_are_for_relatives_and_for_one_family(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    others, _ = await keeper_with_project(tmp_path, cloud, "another-family", "other@example.com")
    with pytest.raises(RuleError) as own:
        await keeper.take_invitation(others.invitation().text())
    assert own.value.code == "keepers_own"

    await keeper.invite(Invite(email=RELATIVE))
    relative = fresh(cloud, Family(tmp_path / "relative-data"))
    await relative.take_invitation(keeper.invitation().text())
    signed_in(relative, RELATIVE)
    await relative.join(JoinFamily(computer="Mak Long's laptop"))
    with pytest.raises(RuleError) as another:
        await relative.take_invitation(others.invitation().text())
    assert another.value.code == "another_family"

    with pytest.raises(RuleError) as theirs:
        await relative.use_project(OTHER_PROJECT)
    assert theirs.value.code == "project_from_the_keeper"
    # A newer invitation to the same family brings its new project: sign in again.
    newer = Client.from_file(SAME_PROJECT)
    await relative.take_invitation(Invitation(newer, family_of(keeper)).text())
    assert relative.client is not None
    assert relative.client.client_id == newer.client_id
    assert (await relative.status()).email is None


async def test_a_relative_cant_start_a_family_folder_through_the_keepers_project(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    relative = fresh(cloud, Family(tmp_path / "relative-data", made_up_graph()))
    await relative.take_invitation(keeper.invitation().text())
    signed_in(relative, RELATIVE)
    with pytest.raises(RuleError) as refused:
        await relative.start(StartFamily(family="Keluarga Kami", computer="Laptop"))
    assert refused.value.code == "project_from_an_invitation"

    await relative.use_project(OTHER_PROJECT)  # their own family's project instead
    signed_in(relative, RELATIVE)
    await relative.start(StartFamily(family="Keluarga Kami", computer="Laptop"))
    status = await relative.status()
    assert (status.setup, status.project, status.invited) == ("keeper", "keluarga-lain", False)


async def test_a_computer_of_the_keepers_own_joins_with_the_keepers_account(
    tmp_path: Path, cloud: Cloud
) -> None:
    """No second Google account for the keeper's own laptop or Mac: it joins with the keeper's,
    and keeps its own folder in the keeper's Drive."""
    keeper, ours = await keeper_with_project(tmp_path, cloud)
    assert keeper.setup is not None
    await keeper.invite(Invite(email=KEEPER.upper()))  # the keeper's own: nothing to share
    assert cloud.items[keeper.setup.folder].shared == {}

    mac = Family(tmp_path / "keepers-mac")
    second = fresh(cloud, mac)
    await second.take_invitation(keeper.invitation().text())
    signed_in(second, KEEPER)
    await second.join(JoinFamily(computer="Pak Hassan's Mac"))
    assert second.setup is not None
    own = cloud.items[second.setup.own_folder]
    assert (own.owner, own.shared) == (KEEPER, {})

    await keeper.sync()
    [asking] = (await keeper.status()).asking
    assert (asking.name, asking.email) == ("Pak Hassan's Mac", KEEPER)
    await keeper.admit(Admit(device=asking.device, role="trusted"))
    await second.sync()
    assert [restore["graph"] for restore in mac.restores] == [ours.graph]
    in_the_family_folder = [
        cloud.path(item.id)
        for item in cloud.items.values()
        if cloud.inside(item, keeper.setup.folder)
    ]
    assert not [path for path in in_the_family_folder if "/join/" in path or "/inbox/" in path]

    await keeper.remove(OneComputer(device=asking.device))
    assert keeper.setup.unshare == []  # the keeper's own account is never unshared from


async def test_two_families_with_one_keeper_never_mix_their_computers(
    tmp_path: Path, cloud: Cloud
) -> None:
    """A keeper of two families, both in one Google account, and a relative in both: each
    family's keeper sees that family's computer alone."""
    fathers, _ = await keeper_with_project(tmp_path, cloud, "fathers-side")
    mothers = fresh(cloud, Family(tmp_path / "mothers-side", made_up_graph()))
    await mothers.use_project(OUR_PROJECT)
    signed_in(mothers, KEEPER)
    await mothers.start(
        StartFamily(family="Keluarga Ibu", computer="Pak Hassan's PC", another=True)
    )
    devices: dict[str, str] = {}
    for keeper, name in ((fathers, "For the father's side"), (mothers, "For the mother's side")):
        await keeper.invite(Invite(email=RELATIVE))
        relative = fresh(cloud, Family(tmp_path / name))
        await relative.take_invitation(keeper.invitation().text())
        signed_in(relative, RELATIVE)
        await relative.join(JoinFamily(computer=name))
        assert relative.computer is not None
        devices[family_of(keeper)] = relative.computer.device
    for keeper in (fathers, mothers):
        await keeper.sync()
        asking = [ask.device for ask in (await keeper.status()).asking]
        assert asking == [devices[family_of(keeper)]]
        others = [device for family, device in devices.items() if family != family_of(keeper)]
        assert not [
            device for device in others if (keeper.local / "join" / f"{device}.req").exists()
        ]


async def test_the_recovery_code_finds_its_family_among_several(
    tmp_path: Path, cloud: Cloud
) -> None:
    await keeper_with_project(tmp_path, cloud, "fathers-side")
    mothers = fresh(cloud, Family(tmp_path / "mothers-side", made_up_graph()))
    await mothers.use_project(OUR_PROJECT)
    signed_in(mothers, KEEPER)
    code = await mothers.start(
        StartFamily(family="Keluarga Ibu", computer="Pak Hassan's PC", another=True)
    )
    assert mothers.setup is not None

    again = computer(tmp_path, cloud, KEEPER, Family(tmp_path / "new-computer"))
    with pytest.raises(RuleError) as wrong:
        await again.recover(Recover(code="AAAA BBBB CCCC DDDD EEEE FFFF GG"))
    assert wrong.value.code == "not_recovered"
    await again.recover(Recover(code=code))
    assert again.setup is not None
    assert again.setup.folder == mothers.setup.folder
    assert (await again.status()).family == "Keluarga Ibu"


async def test_leaving_keeps_the_keepers_own_project_and_not_a_relatives(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours = await keeper_with_project(tmp_path, cloud)
    await keeper.invite(Invite(email=RELATIVE))
    theirs = Family(tmp_path / "relative-data")
    relative = fresh(cloud, theirs)
    await relative.take_invitation(keeper.invitation().text())
    signed_in(relative, RELATIVE)
    await relative.join(JoinFamily(computer="Mak Long's laptop"))
    await relative.leave()
    assert relative.client is None
    assert fresh(cloud, theirs).client is None  # the keeper's project went with the rest

    kept = ours.data_dir / "familyfolder" / "computer" / "computer.bin"
    kept.write_bytes(b"AncesTree protected 1\nanother computer's")  # its part can't be opened
    broken = fresh(cloud, ours)
    assert (await broken.status()).broken
    await broken.leave()
    assert (await fresh(cloud, ours).status()).project == "keluarga-contoh"  # the keeper's own


async def test_a_folder_named_before_0_4_0_is_read_for_a_computer_already_known(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, _, device = await admitted(tmp_path, cloud, role="viewer")
    assert relative.setup is not None
    own = cloud.items[relative.setup.own_folder]
    own.name = f"{OWN_FOLDER} ({device})"  # as computers named it before 0.4.0
    request = keeper.local / "join" / f"{device}.req"
    request.unlink()
    for state in (keeper.dir / "relatives").glob(f"{device}-*.json"):
        state.unlink()
    await keeper.sync()
    assert request.is_file()  # read again: this family knows the computer

    stranger = "0123456789abcdef"  # an old name, from an account invited, but a computer unknown
    relatives_drive = cloud.as_account(RELATIVE)
    lookalike = relatives_drive.create_folder(f"{OWN_FOLDER} ({stranger})", None)
    join = relatives_drive.create_folder("join", lookalike.id)
    relatives_drive.upload(f"{stranger}.req", join.id, b"let me in")
    relatives_drive.share(lookalike.id, KEEPER)
    await keeper.sync()
    assert not (keeper.local / "join" / f"{stranger}.req").exists()


# --- The family folder rebuilt, and relatives following it (0.4.0) -----------------------------


async def joined_by_invitation(
    tmp_path: Path, cloud: Cloud, role: str = "contributor"
) -> tuple[FamilyFolder, Family, FamilyFolder, Family]:
    """A keeper with the family's own project, and a relative let in with the invitation."""
    keeper, ours = await keeper_with_project(tmp_path, cloud)
    await keeper.invite(Invite(email=RELATIVE))
    theirs = Family(tmp_path / "relative-data")
    relative = fresh(cloud, theirs)
    await relative.take_invitation(keeper.invitation().text())
    signed_in(relative, RELATIVE)
    await relative.join(JoinFamily(computer="Mak Long's laptop"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role=role))  # type: ignore[arg-type]
    await relative.sync()
    return keeper, ours, relative, theirs


async def test_a_relative_carries_the_family_on_once_its_keeper_is_gone(
    tmp_path: Path, cloud: Cloud
) -> None:
    """With neither the recovery code nor the keeper's Google account, as the guide says: a
    relative leaves with the whole family, starts a folder of their own, and the others leave
    the old one and join that. The keeper's computer never runs again."""
    keeper, ours, relative, theirs = await joined_by_invitation(tmp_path, cloud)
    cousin = "cousin@example.com"
    await keeper.invite(Invite(email=cousin))
    cousins = Family(tmp_path / "cousin-data")
    other = fresh(cloud, cousins)
    await other.take_invitation(keeper.invitation().text())
    signed_in(other, cousin)
    await other.join(JoinFamily(computer="Cousin's PC"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="viewer"))
    await other.sync()
    kept = copy.deepcopy(ours.graph)

    await relative.sync()  # with nobody keeping the family, all still seems well
    assert (await relative.status()).trouble == ""
    await relative.leave()
    assert theirs.graph["people"] == kept["people"]
    await relative.use_project(OTHER_PROJECT)
    signed_in(relative, RELATIVE)
    assert await relative.start(StartFamily(family="Keluarga Contoh", computer="Mak Long's laptop"))
    await relative.invite(Invite(email=cousin))
    invitation = relative.invitation().text()

    with pytest.raises(RuleError) as in_the_old:
        await other.take_invitation(invitation)
    assert in_the_old.value.code == "another_family"
    await other.leave()
    await other.take_invitation(invitation, confirm=True)
    signed_in(other, cousin)
    await other.join(JoinFamily(computer="Cousin's PC"))
    await relative.sync()
    [asking] = (await relative.status()).asking
    await relative.admit(Admit(device=asking.device, role="viewer"))
    await other.sync()
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"  # changed by the new keeper
    await relative.sync()
    await other.sync()
    assert someone(cousins.graph, HASSAN)["nickname"] == "Pak Hassan"
    assert {p["id"] for p in cousins.graph["people"]} == {p["id"] for p in kept["people"]}


async def test_a_family_folder_lost_from_drive_is_rebuilt_and_relatives_follow(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, theirs = await joined_by_invitation(tmp_path, cloud)
    assert keeper.setup is not None
    assert relative.setup is not None
    lost = keeper.setup.folder
    cloud.as_account(KEEPER).delete(lost)  # gone for good: past the bin's 30 days, say
    await keeper.sync()
    status = await keeper.status()
    assert (status.lost, status.problem) == (True, LOST)
    await relative.sync()
    assert (await relative.status()).problem == LOST_RELATIVE  # nothing to follow yet

    await keeper.rebuild()
    rebuilt = keeper.setup.folder
    assert rebuilt != lost
    assert cloud.path(rebuilt) == folder_name(keeper)
    assert cloud.items[rebuilt].shared == {RELATIVE: "reader"}  # shared again
    assert (await keeper.status()).lost is False
    record = [
        item
        for item in cloud.items.values()
        if cloud.inside(item, rebuilt) and "/record/" in cloud.path(item.id)
    ]
    assert record  # the record as it was, every change set

    await relative.sync()
    assert relative.setup.folder == rebuilt  # followed, by itself
    assert (await relative.status()).problem == ""
    someone(ours.graph, HASSAN)["nickname"] = "Tok Hassan"  # the keeper changes on
    await keeper.sync()
    await relative.sync()
    assert someone(theirs.restores[-1]["graph"], HASSAN)["nickname"] == "Tok Hassan"

    someone(theirs.graph, SITI)["nickname"] = "Mak Siti"  # and the relative's reach the keeper
    await relative.sync()
    await keeper.sync()
    assert [changes.name for changes in (await keeper.status()).changes] == ["Mak Long's laptop"]


async def test_a_folder_that_only_looks_like_the_familys_isnt_followed(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    assert keeper.setup is not None
    assert relative.setup is not None
    family_json = next(
        item for item in cloud.items.values() if cloud.path(item.id).endswith("/family.json")
    )
    stranger = cloud.as_account("stranger@example.com")
    fake = stranger.create_folder(folder_name(keeper), None)
    found = json.loads(family_json.data)
    found["keeper_sign"] = "00" * 32  # another keeper's key
    stranger.upload("family.json", fake.id, json.dumps(found).encode())
    stranger.share(fake.id, RELATIVE)
    cloud.as_account(KEEPER).delete(keeper.setup.folder)
    lost = relative.setup.folder
    await relative.sync()
    assert relative.setup.folder == lost  # not followed: not signed by the family's keeper
    assert (await relative.status()).problem == LOST_RELATIVE


async def test_the_family_folder_moves_to_another_google_account(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs = await joined_by_invitation(tmp_path, cloud)
    code = await keeper.new_recovery_code()
    assert keeper.setup is not None
    assert relative.setup is not None
    old = keeper.setup.folder
    url = await keeper.move_account()
    assert url.startswith("https://accounts.google.com/")
    assert keeper.signing_in is not None
    keeper.signing_in.close()
    keeper.signing_in = None
    assert (await keeper.status()).moving
    signed_in(keeper, "new.keeper@example.com")  # as Google's page would leave it
    await keeper.rebuild()
    moved = keeper.setup.folder
    assert cloud.items[moved].owner == "new.keeper@example.com"
    assert old in cloud.binned  # binned by the account that had it: relatives find it gone
    assert keeper.setup.account == "new.keeper@example.com"
    assert (await keeper.status()).old_folder_left is False

    await relative.sync()
    assert relative.setup.folder == moved
    own = cloud.items[relative.setup.own_folder]
    assert "new.keeper@example.com" in own.shared  # its changes reach the new account
    someone(theirs.graph, SITI)["nickname"] = "Mak Siti"
    await relative.sync()
    await keeper.sync()
    assert [changes.name for changes in (await keeper.status()).changes] == ["Mak Long's laptop"]

    # The recovery code stays the same, as the keeper's told: only the sheet's account is old.
    new_one = Family(tmp_path / "new-computer")
    again = computer(tmp_path, cloud, "new.keeper@example.com", new_one)
    await again.recover(Recover(code=code))
    assert (await again.status()).setup == "keeper"


async def test_the_family_folder_moves_to_another_google_project(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs = await joined_by_invitation(tmp_path, cloud)
    assert keeper.setup is not None
    assert relative.setup is not None
    old_own = relative.setup.own_folder
    await keeper.use_project(OTHER_PROJECT, moving=True)
    assert (await keeper.status()).project == "keluarga-lain"
    signed_in(keeper, KEEPER)
    await keeper.rebuild()
    assert keeper.setup.folder in cloud.items
    await relative.sync()  # followed, still through the old project, while its client lasts
    assert relative.setup.folder == keeper.setup.folder

    with pytest.raises(RuleError) as asked:  # the new project, shown first (0.4.2)
        await relative.take_invitation(keeper.invitation().text())
    assert asked.value.code == "project_change"
    await relative.take_invitation(keeper.invitation().text(), confirm=True)
    assert relative.client is not None
    assert relative.client.project == "keluarga-lain"
    signed_in(relative, RELATIVE)
    await relative.sync()
    new_own = relative.setup.own_folder
    assert new_own not in ("", old_own)  # the new project's client writes in a new own folder
    assert cloud.items[new_own].shared == {KEEPER: "reader"}
    someone(theirs.graph, SITI)["nickname"] = "Mak Siti"
    await relative.sync()
    await keeper.sync()
    assert [changes.name for changes in (await keeper.status()).changes] == ["Mak Long's laptop"]


async def test_a_relative_moves_to_another_project_only_on_its_keepers_signed_word(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Anyone could make an invitation naming the family. Only one its keeper signed can send
    its computers to sign in through another Google project, and only once they've seen which
    (0.4.2): before, a forged one sent a relative to sign in elsewhere, granting that project
    sight of their Drive."""
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    before = relative.client
    assert before is not None
    others = Client.from_file(OTHER_PROJECT)
    for forged in (
        Invitation(others, family_of(keeper)),  # signed by no one
        Invitation(others, family_of(keeper)).signed(Ed25519PrivateKey.generate()),  # by another
    ):
        with pytest.raises(RuleError) as refused:
            await relative.take_invitation(forged.text(), confirm=True)
        assert refused.value.code == "unsigned_invitation"
        assert relative.client == before
        assert (await relative.status()).email == RELATIVE  # still signed in, as it was

    await keeper.use_project(OTHER_PROJECT, moving=True)
    signed = keeper.invitation().text()
    with pytest.raises(RuleError) as asked:
        await relative.take_invitation(signed)
    assert (asked.value.code, asked.value.details) == (
        "project_change",
        {"project": "keluarga-lain"},
    )
    assert relative.client == before  # nothing changed until it's confirmed
    await relative.take_invitation(signed, confirm=True)
    assert relative.client is not None
    assert relative.client.project == "keluarga-lain"


async def test_a_project_without_its_id_is_shown_by_its_number(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Settings asks "Move to the Google project …?": a client's file without the project's id
    gives its number, never "project project …"."""
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    assert isinstance(keeper.computer, Keeper)
    others = Client.from_file(OTHER_PROJECT)
    unnamed = Client(others.client_id, others.client_secret, "", invited=True)
    signed = Invitation(unnamed, family_of(keeper)).signed(keeper.computer.sign)
    with pytest.raises(RuleError) as asked:
        await relative.take_invitation(signed.text())
    assert asked.value.details == {"project": "987654321098"}
    assert "the Google project 987654321098." in asked.value.message


async def test_an_old_folder_left_in_drive_is_said_until_its_deleted(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, _, _ = await joined_by_invitation(tmp_path, cloud)
    assert keeper.setup is not None
    old = keeper.setup.folder
    real = keeper._make_drive

    def drives(session: Any) -> Any:
        drive = real(session)
        trash = drive.trash

        def refused(file_id: str) -> None:  # the old client gone, and it isn't the new one's
            if file_id == old:
                raise DriveError(
                    403, "The user does not have sufficient permissions for this file."
                )
            trash(file_id)

        drive.trash = refused  # type: ignore[method-assign]
        return drive

    keeper._make_drive = drives
    await keeper.use_project(OTHER_PROJECT, moving=True)
    signed_in(keeper, KEEPER)
    await keeper.rebuild()
    status = await keeper.status()
    assert status.old_folder_left
    assert "old folder is still in Google Drive" in status.problem
    keeper.old_folder_deleted()
    await keeper.sync()
    status = await keeper.status()
    assert (status.old_folder_left, status.problem) == (False, "")


# --- Keeping in step, shown (0.4.0) ---------------------------------------------------------


async def test_when_the_family_was_last_in_step_is_kept_across_a_restart(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, _, theirs = await joined_by_invitation(tmp_path, cloud)
    status = await keeper.status()
    assert status.through
    assert status.trouble == ""
    assert status.last_sync is not None
    assert status.published is not None  # the keeper's change sets went out

    again = fresh(cloud, ours)  # the app started again: no round yet
    assert (await again.status()).last_sync == status.last_sync.replace(microsecond=0)
    assert (await fresh(cloud, theirs).status()).last_sync is not None


async def test_each_round_is_told_and_says_what_stood_in_its_way(
    tmp_path: Path, cloud: Cloud
) -> None:
    heard: list[tuple[bool, str]] = []
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    keeper._on_round = lambda folder: heard.append((folder.went_through, folder.trouble))
    await keeper.sync()
    cloud.offline = True
    await keeper.sync()
    cloud.offline = False
    keeper._on_round = lambda _: (_ for _ in ()).throw(RuntimeError("a listener's own fault"))
    await keeper.sync()  # a listener's failure never stops a round
    assert heard == [(True, ""), (False, "offline")]
    assert (await keeper.status()).through


async def test_a_certificate_that_cant_be_checked_is_said_as_itself_and_logged(
    tmp_path: Path, cloud: Cloud, caplog: pytest.LogCaptureFixture
) -> None:
    """A Mac whose engine couldn't check Google's certificate said "No internet" for two weeks,
    while its browser reached Google, and wrote nothing of why (0.8.6, D89). It says what it
    is; and engine.log says what stood in the way, with urllib's own words, once, and when it
    has gone."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    await keeper.sync()
    caplog.set_level(logging.WARNING, logger="uvicorn.error")
    cloud.unchecked = True
    await keeper.sync()
    await keeper.sync()  # the same again: nothing more in the log
    status = await keeper.status()
    assert (status.trouble, status.problem, status.through) == ("certificate", CERTIFICATE, False)
    assert "internet" not in status.problem
    [said] = [record.getMessage() for record in caplog.records]
    assert said == (
        f"The family folder can't keep in step: {CERTIFICATE} "
        f"(URLError: <urlopen error {UNCHECKED}>)"
    )
    with pytest.raises(RuleError) as plainly:  # asked for, not in a round: said the same
        await keeper.invite(Invite(email=RELATIVE))
    assert (plainly.value.code, plainly.value.message) == ("certificate", CERTIFICATE)

    caplog.clear()
    cloud.unchecked = False
    await keeper.sync()
    status = await keeper.status()
    assert (status.trouble, status.problem, status.through) == ("", "", True)
    assert [record.getMessage() for record in caplog.records] == [
        "The family folder keeps in step again"
    ]


async def test_a_change_here_brings_a_round_soon_and_sync_now_at_once(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours = await keeper_with_project(tmp_path, cloud)
    rounds: list[float] = []
    real = keeper._round

    async def counted() -> None:
        rounds.append(asyncio.get_running_loop().time())
        await real()

    keeper._round = counted  # type: ignore[method-assign]
    keeping = asyncio.create_task(keep_in_step(keeper, every=3600, soon=0.05))
    try:
        for _ in range(200):  # the first, a few seconds after the start
            if rounds:
                break
            await asyncio.sleep(0.1)
        someone(ours.graph, HASSAN)["nickname"] = "Tok Hassan"
        keeper.nudge()  # as the app does after a change
        for _ in range(100):
            if len(rounds) >= 2:
                break
            await asyncio.sleep(0.05)
        assert len(rounds) == 2  # soon, not within the hour

        await asyncio.to_thread(keeper.sync_soon)  # Sync now, from the icon by the clock
        for _ in range(100):
            if len(rounds) >= 3:
                break
            await asyncio.sleep(0.05)
        assert len(rounds) == 3
    finally:
        keeping.cancel()


async def test_a_last_round_before_closing_sends_what_could_go(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs = await joined_by_invitation(tmp_path, cloud)
    someone(theirs.graph, SITI)["nickname"] = "Mak Siti"
    await relative.last_round()
    await keeper.sync()
    assert [changes.name for changes in (await keeper.status()).changes] == ["Mak Long's laptop"]
    alone = fresh(cloud, Family(tmp_path / "no-family-folder"))
    await alone.last_round()  # no family folder: nothing to do, quickly


async def test_a_family_folder_made_through_another_project_is_offered_a_rebuild(
    tmp_path: Path, cloud: Cloud
) -> None:
    """A keeper on 0.3.x, through the client AncesTree carried, giving the family its own project:
    the new project can read the folder, not change it, as Drive says (0.4.0)."""
    keeper, ours, relative, _ = await joined_by_invitation(tmp_path, cloud)
    assert keeper.setup is not None
    assert relative.setup is not None
    old = keeper.setup.folder

    def not_this_projects(*_: object) -> None:
        raise DriveError(
            403,
            "The user has not granted the app 1234 write access to the file.",
            NOT_THIS_PROJECTS,
        )

    keeper.mirror.drive.replace = not_this_projects  # type: ignore[union-attr, method-assign]
    keeper.mirror.drive.upload = not_this_projects  # type: ignore[union-attr, method-assign]
    someone(ours.graph, HASSAN)["nickname"] = "Tok Hassan"
    await keeper.sync()
    status = await keeper.status()
    assert (status.lost, status.trouble, status.problem) == (True, "foreign", FOREIGN)

    signed_in(keeper, KEEPER)  # a drive of the family's own project
    await keeper.rebuild()
    assert keeper.setup.folder != old
    assert (await keeper.status()).trouble == ""
    await relative.sync()
    assert relative.setup.folder == keeper.setup.folder  # followed


# --- Changing a role --------------------------------------------------------------------


def roles_in(status: FamilyFolderStatus) -> dict[str, str]:
    return {member.device: member.role for member in status.members}


async def test_every_change_of_role_acts_within_a_round_and_every_list_shows_it(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, _, device = await admitted(tmp_path, cloud)
    # Between Trusted, Contributor and Viewer, each way.
    for role in ("trusted", "viewer", "contributor", "viewer", "trusted", "contributor"):
        await keeper.change_role(ChangeRole(device=device, role=role))
        assert roles_in(await keeper.status())[device] == role
        await relative.sync()
        status = await relative.status()
        assert (status.role, roles_in(status)[device]) == (role, role)
        assert relative.proposing == (role != "viewer")
        assert status.role_changed is not None
        assert (status.role_changed.role, status.role_changed.backup) == (role, "")
    relative.role_seen()
    assert (await relative.status()).role_changed is None


async def test_a_role_change_waits_until_that_computers_changes_are_reviewed(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs, device = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    assert waiting.changed == 1

    with pytest.raises(RuleError) as held:
        await keeper.change_role(ChangeRole(device=device, role="trusted"))
    assert (held.value.code, held.value.message, held.value.details) == (
        "changes_waiting",
        "Review its 1 change first.",
        {"count": 1},
    )
    assert roles_in(await keeper.status())[device] == "contributor"  # nothing changed

    assert isinstance(keeper.computer, Keeper)  # answered, as Take none answers (no database here)
    keeper.computer.answer(device, waiting.proposal, [], "")
    await keeper.sync()
    await keeper.change_role(ChangeRole(device=device, role="trusted"))
    assert roles_in(await keeper.status())[device] == "trusted"


async def test_only_a_computer_let_in_has_its_role_changed_and_only_by_the_keeper(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, _, device = await admitted(tmp_path, cloud)
    assert keeper.computer is not None
    for nobody in (keeper.computer.device, "0123456789abcdef"):  # its own; one not known
        with pytest.raises(NotFoundError):
            await keeper.change_role(ChangeRole(device=nobody, role="viewer"))
    with pytest.raises(RuleError) as refused:
        await relative.change_role(ChangeRole(device=device, role="trusted"))
    assert refused.value.code == "not_the_keeper"
    await keeper.remove(OneComputer(device=device))
    with pytest.raises(NotFoundError):
        await keeper.change_role(ChangeRole(device=device, role="contributor"))


async def test_a_new_viewer_keeps_what_it_hadnt_sent_in_a_backup(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, theirs, device = await admitted(tmp_path, cloud)
    await keeper.change_role(ChangeRole(device=device, role="viewer"))
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"  # changed here, not sent yet

    await relative.sync()

    status = await relative.status()
    assert status.role == "viewer"
    assert status.role_changed is not None
    assert status.role_changed.backup.startswith("ancestree-backup-")
    with ZipFile(theirs.data_dir / "exports" / status.role_changed.backup) as backup:
        kept = json.loads(backup.read("graph.json"))
    assert someone(kept, HASSAN)["nickname"] == "Pak Hassan"
    # The keeper's family, here at once: what it hadn't sent never reaches the keeper.
    assert "nickname" not in someone(theirs.graph, HASSAN)
    assert theirs.graph["people"] == ours.graph["people"]
    await keeper.sync()
    assert (await keeper.status()).changes == []


async def test_what_a_viewer_to_be_sent_is_still_the_keepers_to_look_at(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, theirs, device = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()  # sent before the keeper's round had seen it
    await keeper.change_role(ChangeRole(device=device, role="viewer"))
    [waiting] = (await keeper.status()).changes
    assert (waiting.device, waiting.role) == (device, "viewer")  # not dropped unseen
    assert not waiting.words_only  # all of it, as it was made by a contributor
    # Gone up with that round: from now, what it sends was made knowing (0.8.0).
    assert isinstance(keeper.computer, Keeper)
    assert keeper.computer.going_up == set()
    assert keeper.computer.before == {device: {waiting.proposal}}


async def test_what_a_viewer_to_be_sent_comes_back_to_it_once_the_keeper_takes_it(
    tmp_path: Path, cloud: Cloud
) -> None:
    """It gave way there as the role came, which then seemed to be undone since it was sent: the
    viewer's computer went without it for good, with "in step" said."""
    keeper, ours, relative, theirs, device = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    await keeper.change_role(ChangeRole(device=device, role="viewer"))
    [waiting] = (await keeper.status()).changes
    for _ in range(2):  # and it waits for the keeper still, not withdrawn with what was given up
        await relative.sync()
        await keeper.sync()
    assert "nickname" not in someone(theirs.graph, HASSAN)
    assert [changes.proposal for changes in (await keeper.status()).changes] == [waiting.proposal]

    someone(ours.graph, HASSAN)["nickname"] = "Pak Hassan"  # brought in
    assert isinstance(keeper.computer, Keeper)
    keeper.computer.answer(device, waiting.proposal, [])
    for _ in range(2):
        await keeper.sync()
        await relative.sync()
    assert theirs.graph["people"] == ours.graph["people"]


# --- Handing over the keeper ------------------------------------------------------------

COUSIN = "cousin@example.com"


async def a_third_relative(
    tmp_path: Path, cloud: Cloud, keeper: FamilyFolder, role: str = "viewer"
) -> tuple[FamilyFolder, Family]:
    """Another relative's computer, let in with the invitation: one that only follows."""
    await keeper.invite(Invite(email=COUSIN))
    family = Family(tmp_path / "cousin-data")
    cousin = fresh(cloud, family)
    await cousin.take_invitation(keeper.invitation().text())
    signed_in(cousin, COUSIN)
    await cousin.join(JoinFamily(computer="Pak Ngah's PC"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role=role))  # type: ignore[arg-type]
    await cousin.sync()
    return cousin, family


def device_of(folder: FamilyFolder) -> str:
    assert folder.computer is not None
    return folder.computer.device


def opens(cloud: Cloud, folder: str, code: str) -> bool:
    """Whether a recovery code opens the newest recovery file in a family folder in Drive."""
    inside = [item for item in cloud.items.values() if cloud.inside(item, folder)]
    family = next(item.data for item in inside if item.name == "family.json")
    recoveries = {
        int(item.name.removesuffix(".bin")): item.data
        for item in inside
        if item.parent is not None and cloud.items[item.parent].name == "recovery"
    }
    version = max(recoveries)
    return Keeper.opens(family, recoveries[version], version, code)


async def test_the_keeper_hands_the_family_to_another_person_and_everyone_follows(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, _ = await joined_by_invitation(tmp_path, cloud)
    cousin, _ = await a_third_relative(tmp_path, cloud, keeper)
    old_code = await keeper.new_recovery_code()
    keeper.recovery_seen()
    await keeper.sync()  # what each relative says of itself, read
    assert keeper.setup is not None
    assert isinstance(keeper.computer, Keeper)
    old_folder, old_keeper = keeper.setup.folder, device_of(keeper)
    the_keepers = keeper.computer.sign.private_bytes_raw().hex()
    theirs_before = device_of(relative)

    await keeper.offer(OfferFamily(device=theirs_before, after="contributor"))
    offered = (await keeper.status()).offer_made
    assert offered is not None
    assert (offered.name, offered.after) == ("Mak Long's laptop", "contributor")
    with pytest.raises(RuleError) as keeping_nothing:
        await keeper.change_role(ChangeRole(device=theirs_before, role="viewer"))
    assert keeping_nothing.value.code == "offered"

    await relative.sync()
    here = (await relative.status()).offer_here
    assert here is not None
    assert (here.keeper, here.own) == ("Pak Hassan's PC", False)
    assert (await cousin.status()).offer_here is None  # offered to one computer alone

    await relative.accept()

    status = await relative.status()
    assert (status.setup, status.role) == ("keeper", "keeper")
    assert status.recovery_code is not None  # a new code, for the new keeper to keep
    assert relative.setup is not None
    new_folder = relative.setup.folder
    assert new_folder != old_folder
    assert cloud.items[new_folder].owner == RELATIVE  # in the new keeper's Drive
    assert set(cloud.items[new_folder].shared) == {KEEPER, COUSIN}
    assert opens(cloud, new_folder, status.recovery_code)
    assert not opens(cloud, new_folder, old_code)  # the old code opens nothing
    assert roles_in(status)[old_keeper] == "keeper"  # the keeper's place, this computer's now
    assert roles_in(status)[theirs_before] == "removed"  # its old place as a relative

    await keeper.sync()  # the new keeper's word: the old one keeps nothing more
    assert old_folder in cloud.binned  # so relatives' computers follow
    status = await keeper.status()
    assert status.setup == "member"
    assert status.handed is not None
    assert status.handed.to == "Mak Long's laptop"
    assert isinstance(keeper.computer, Member)
    assert device_of(keeper) not in (old_keeper, theirs_before)  # under a new identity
    kept = read_secret(keeper.data / "computer.bin")
    assert kept is not None
    assert the_keepers not in kept.decode()  # its copy of the keeper's keys: gone
    assert not (keeper.data / "published").exists()

    await keeper.sync()  # let in by the new keeper: the family, from its folder
    assert (await keeper.status()).role == "contributor"
    await cousin.sync()  # its folder gone: it follows the family to the new keeper's Drive
    assert cousin.setup is not None
    assert cousin.setup.folder == new_folder
    assert RELATIVE in cloud.items[cousin.setup.own_folder].shared

    someone(ours.graph, HASSAN)["nickname"] = "Tok Hassan"  # the old keeper's change
    await keeper.sync()
    await relative.sync()
    [waiting] = (await relative.status()).changes  # for the new keeper to look at
    assert waiting.device == device_of(keeper)


async def test_someone_invited_who_hasnt_joined_yet_is_shared_the_new_keepers_folder(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Invited by the old keeper, and not come yet: the old folder is gone when they do."""
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    await keeper.invite(Invite(email=COUSIN))
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    await relative.accept()
    assert relative.setup is not None
    assert set(cloud.items[relative.setup.folder].shared) == {KEEPER, COUSIN}


async def test_the_keeper_hands_the_family_to_a_computer_of_its_own(
    tmp_path: Path, cloud: Cloud
) -> None:
    """No move in Drive, and the same recovery code: its owner has it already."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    code = await keeper.new_recovery_code()
    keeper.recovery_seen()
    laptop = fresh(cloud, Family(tmp_path / "laptop-data"))
    await laptop.take_invitation(keeper.invitation().text())
    signed_in(laptop, KEEPER)
    await laptop.join(JoinFamily(computer="Pak Hassan's laptop"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="trusted"))
    await laptop.sync()
    await keeper.sync()
    assert keeper.setup is not None
    folder = keeper.setup.folder

    await keeper.offer(OfferFamily(device=asking.device))  # Trusted afterwards, by default
    await laptop.sync()
    here = (await laptop.status()).offer_here
    assert here is not None
    assert here.own
    await laptop.accept()

    status = await laptop.status()
    assert (status.setup, status.recovery_code) == ("keeper", None)
    assert laptop.setup is not None
    assert laptop.setup.folder == folder
    await keeper.sync()
    await keeper.sync()
    status = await keeper.status()
    assert (status.setup, status.role) == ("member", "trusted")
    assert folder in cloud.items  # the family folder stays where it was
    assert opens(cloud, folder, code)


async def test_an_offer_turned_down_leaves_the_family_with_its_keeper(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    await relative.decline()
    assert (await relative.status()).offer_here is None
    await keeper.sync()
    status = await keeper.status()
    assert status.offer_made is None
    assert status.problem == "Mak Long's laptop turned down the family: you keep it, as before."
    await keeper.change_role(ChangeRole(device=device_of(relative), role="viewer"))  # keeping


async def test_an_offer_withdrawn_cant_be_taken(tmp_path: Path, cloud: Cloud) -> None:
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    assert (await relative.status()).offer_here is not None
    await keeper.withdraw()
    assert (await keeper.status()).offer_made is None
    await relative.sync()
    assert (await relative.status()).offer_here is None
    with pytest.raises(RuleError) as gone:
        await relative.accept()
    assert gone.value.code == "no_offer"
    assert (await relative.status()).setup == "member"


async def test_an_offer_turned_down_cant_be_taken_after_all(tmp_path: Path, cloud: Cloud) -> None:
    """Not even before the keeper's computer has heard, with the offer still in the folder: it
    keeps the family again once it does, and there'd be two keepers."""
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    await relative.decline()
    with pytest.raises(RuleError) as gone:
        await relative.accept()
    assert gone.value.code == "no_offer"
    await keeper.sync()
    await relative.sync()
    assert (await keeper.status()).setup == "keeper"
    assert (await relative.status()).setup == "member"


async def test_taken_as_the_keeper_withdrew_leaves_one_keeper(tmp_path: Path, cloud: Cloud) -> None:
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    await relative.accept()
    await keeper.withdraw()  # too late: it's taken, and the new keeper's word says so
    status = await keeper.status()
    assert (status.setup, status.offer_made) == ("member", None)
    assert (await relative.status()).setup == "keeper"


@pytest.mark.parametrize("how", ["turned down", "withdrawn"])
async def test_an_offer_long_gone_cant_be_taken_by_a_program_of_its_own(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """The computer the family was offered to has had the keeper's keys since. Months after, it
    could still say it had taken the family: the keeper's computer put the family folder in
    Drive's bin, deleted its keys, and kept the family no more."""
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    await keeper.sync()
    device = device_of(relative)
    await keeper.offer(OfferFamily(device=device))
    await relative.sync()
    member = relative.computer
    assert isinstance(member, Member)
    offer = member.read_offer()
    assert offer is not None
    if how == "turned down":
        await relative.decline()
    else:
        await keeper.withdraw()
        await keeper.sync()
        monkeypatch.setattr("ancestree.services.familyfolder.WITHDRAWN_FOR", timedelta(days=-1))
    await keeper.sync()

    took = TookOver(offer=offer.id, folder="elsewhere", made=datetime.now(UTC).isoformat())
    signed = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(offer.keys.sign))
    word = seal(Kind.TOOK, f"took/{device}", took.model_dump_json().encode(), signed, None)
    member._write(f"took/{device}.bin", word)
    await relative.sync()
    # With those keys it could make a folder the family seems to have gone on in, too: that the
    # offer stands no more is all there is between it and the family.
    monkeypatch.setattr(keeper, "_gone_on", lambda *_: True)
    await keeper.sync()
    status = await keeper.status()
    assert (status.setup, status.role) == ("keeper", "keeper")
    assert keeper.setup is not None
    assert keeper.setup.folder in cloud.items


async def test_an_offer_waits_for_what_stands_in_its_way(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    keeper, _, relative, theirs = await joined_by_invitation(tmp_path, cloud)
    device = device_of(relative)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    await keeper.sync()
    with pytest.raises(RuleError) as held:
        await keeper.offer(OfferFamily(device=device))
    assert (held.value.code, held.value.message) == (
        "not_now",
        "Review the changes waiting first: the new keeper couldn't answer them.",
    )
    assert isinstance(keeper.computer, Keeper)
    [waiting] = (await keeper.status()).changes
    keeper.computer.answer(device, waiting.proposal, [], "")  # as Take none answers
    await keeper.sync()

    monkeypatch.setattr("ancestree.services.familyfolder.HANDOVER", 2)  # a later way of it
    with pytest.raises(RuleError) as earlier:
        await keeper.offer(OfferFamily(device=device))
    assert earlier.value.message.startswith("Mak Long's laptop runs an earlier AncesTree")
    assert (await keeper.status()).offer_made is None


async def test_an_offer_waits_until_all_of_the_family_went_out(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The new keeper goes on from what's in the family folder: a change, a photo or someone
    asking to join that isn't there, or isn't answered yet, would be lost to the family."""
    _, ours, relative, _ = await joined_by_invitation(tmp_path, cloud)
    device = device_of(relative)

    async def held(by: FamilyFolder) -> str:
        with pytest.raises(RuleError) as why:
            await by.offer(OfferFamily(device=device))
        assert why.value.code == "not_now"
        return why.value.message

    opened = fresh(cloud, ours)  # AncesTree just opened: nothing looked at yet
    signed_in(opened, KEEPER)
    assert (await held(opened)).startswith("The family isn't in step just now")
    await opened.sync()

    someone(ours.graph, HASSAN)["nickname"] = "Tok Hassan"
    assert (await held(opened)).startswith("Your latest changes haven't gone out yet")
    await opened.sync()

    waits = opened.local / "blobs" / "waits"
    waits.parent.mkdir(exist_ok=True)
    waits.write_bytes(b"a photo, still to go up")
    assert (await held(opened)).startswith("Photos and stories are still going up")
    waits.unlink()

    cousin = "cousin@example.com"
    await opened.invite(Invite(email=cousin))
    other = fresh(cloud, Family(tmp_path / "cousin-data"))
    await other.take_invitation(opened.invitation().text())
    signed_in(other, cousin)
    await other.join(JoinFamily(computer="Cousin's PC"))
    await opened.sync()
    assert await held(opened) == "Answer the computers asking to join first."
    [asking] = (await opened.status()).asking
    await opened.admit(Admit(device=asking.device, role="viewer"))
    await opened.sync()
    await opened.offer(OfferFamily(device=device))
    assert (await opened.status()).offer_made is not None


async def test_a_folder_is_the_family_gone_on_only_if_its_this_family_and_went_further(
    tmp_path: Path, cloud: Cloud
) -> None:
    """What the old keeper's computer looks for before it gives up its keys, in the folder the
    new keeper's word names: not its own record as it left it, nor another family's."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    other, _ = await keeper_with_project(tmp_path, cloud, "another-family", RELATIVE)
    assert isinstance(keeper.computer, Keeper)
    assert keeper.setup is not None
    assert keeper.mirror is not None
    assert other.setup is not None
    cloud.as_account(RELATIVE).share(other.setup.folder, KEEPER)
    drive, own = keeper.mirror.drive, keeper.setup.folder
    assert not keeper._gone_on(drive, own, keeper.computer)
    assert not keeper._gone_on(drive, other.setup.folder, keeper.computer)

    [record] = [item for item in drive.children(own) if item.name == "record"]
    drive.upload("00000099.chg", record.id, b"written by the new keeper")
    assert keeper._gone_on(drive, own, keeper.computer)


async def test_the_old_keeper_gives_nothing_up_until_the_record_goes_on(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Drive may show the new keeper's word before the change set it wrote: with the keys gone
    by the word alone, a new keeper stopped just there would leave the family with none."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    laptop = fresh(cloud, Family(tmp_path / "laptop-data"))
    await laptop.take_invitation(keeper.invitation().text())
    signed_in(laptop, KEEPER)
    await laptop.join(JoinFamily(computer="Pak Hassan's laptop"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="trusted"))
    await laptop.sync()
    await keeper.sync()
    await keeper.offer(OfferFamily(device=asking.device))
    before = {key for key, item in cloud.items.items() if item.name.endswith(".chg")}
    await laptop.sync()
    await laptop.accept()

    late = {
        key: item
        for key, item in cloud.items.items()
        if item.name.endswith(".chg") and key not in before
    }
    assert late
    for key in late:
        del cloud.items[key]
    for _ in range(2):
        await keeper.sync()
    assert isinstance(keeper.computer, Keeper)
    assert (await keeper.status()).setup == "keeper"

    cloud.items.update(late)
    for _ in range(2):
        await keeper.sync()
    assert (await keeper.status()).setup == "member"


async def test_while_its_offer_stands_the_keeper_publishes_nothing(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, _ = await joined_by_invitation(tmp_path, cloud)
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device_of(relative)))
    assert keeper.offering
    before = records_in(cloud)
    someone(ours.graph, SITI)["nickname"] = "Kak Siti"  # as if changed some other way
    await keeper.sync()
    assert records_in(cloud) == before
    assert (await keeper.status()).problem == (
        "Offered to Mak Long's laptop: nothing is kept here until they answer."
    )


async def test_an_offer_opens_for_its_computer_alone_and_only_from_the_keeper(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The offer carries the keeper's keys, in a folder every relative reads: locked for the
    computer it's for, and taken only from the keeper's key."""
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    cousin, _ = await a_third_relative(tmp_path, cloud, keeper)
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await cousin.sync()
    assert isinstance(cousin.computer, Member)
    assert isinstance(relative.computer, Member)
    offered = cousin.local / "offers" / f"{device_of(relative)}.bin"
    assert offered.is_file()  # it can see the file...
    mine = cousin.local / "offers" / f"{device_of(cousin)}.bin"
    mine.write_bytes(offered.read_bytes())
    assert cousin.computer.read_offer() is None  # ...but it isn't for it, and doesn't open

    forged = relative.local / "offers" / f"{device_of(relative)}.bin"
    forged.parent.mkdir(parents=True, exist_ok=True)
    stranger = Ed25519PrivateKey.generate()  # not the keeper's
    forged.write_bytes(seal(Kind.OFFER, f"offer/{device_of(relative)}", b"{}", stranger, None))
    assert relative.computer.read_offer() is None


# --- Your own computers invite and let in for you ----------------------------------------


async def keepers_laptop(
    tmp_path: Path, cloud: Cloud, keeper: FamilyFolder, *, allowed: bool = True
) -> tuple[FamilyFolder, Family]:
    """Another of the keeper's own computers, with the keeper's Google account, let in as
    Trusted; and allowed at the keeper's computer to invite and let in for it, or not."""
    family = Family(tmp_path / "keepers-laptop")
    laptop = fresh(cloud, family)
    await laptop.take_invitation(keeper.invitation().text())
    signed_in(laptop, KEEPER)
    await laptop.join(JoinFamily(computer="Pak Hassan's laptop"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="trusted"))
    await laptop.sync()
    if allowed:
        await keeper.allow_helper(Helper(device=asking.device, allowed=True))
        await keeper.sync()  # it leaves the laptop the invitation, and who's asking
        await laptop.sync()
    return laptop, family


async def asks_to_join(
    tmp_path: Path, cloud: Cloud, invitation: str
) -> tuple[FamilyFolder, Family, str]:
    """A relative's computer, its Google account invited, asking to join; and its code."""
    family = Family(tmp_path / "relative-data")
    relative = fresh(cloud, family)
    await relative.take_invitation(invitation)
    signed_in(relative, RELATIVE)
    await relative.join(JoinFamily(computer="Mak Long's laptop"))
    code = (await relative.status()).code
    assert code is not None
    return relative, family, code


def instruction_file(laptop: FamilyFolder, blob: bytes, number: int) -> None:
    """A file put where the laptop's instructions go, as a forger with its folder could."""
    assert laptop.computer is not None
    device = laptop.computer.device
    path = laptop.local / "instructions" / device / f"{number:08d}.ins"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)


async def test_your_own_computer_invites_and_lets_in_for_you(tmp_path: Path, cloud: Cloud) -> None:
    """The keeper's laptop, allowed at the keeper's computer, invites a relative's account, shows
    their computer with the code its screen shows, and lets it in: the keeper's computer does, at
    its next round, and both say so."""
    keeper, ours = await keeper_with_project(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    helping = (await laptop.status()).helping
    assert helping is not None
    assert (helping.keeper, helping.running) == ("Pak Hassan's PC", True)
    [laptops] = [m for m in (await keeper.status()).members if m.name == "Pak Hassan's laptop"]
    assert (laptops.own, laptops.helps) == (True, True)

    await laptop.invite(Invite(email=RELATIVE))
    assert keeper.setup is not None
    assert keeper.computer is not None
    assert RELATIVE in cloud.items[keeper.setup.folder].shared  # the laptop shared it
    invitation = laptop.invitation()  # the keeper's computer's, signed with its key
    assert invitation.signed_by(keeper.computer.keeper)
    relative, theirs, code = await asks_to_join(tmp_path, cloud, invitation.text())

    # The laptop reads the request itself: its code shows before the keeper's computer looks.
    await laptop.sync()
    [asking] = (await laptop.status()).asking
    assert (asking.code, asking.name) == (code, f"A computer on {RELATIVE}")
    await keeper.sync()  # the keeper's computer looks, and leaves the laptop the name
    await laptop.sync()
    [asking] = (await laptop.status()).asking
    assert asking.name == "Mak Long's laptop"

    await laptop.admit(Admit(device=asking.device, role="contributor"))
    status = await laptop.status()
    assert status.asking == []  # it waits for the keeper's computer, not to be let in twice
    assert status.helping is not None
    assert status.helping.waiting == ["Mak Long's laptop"]
    await keeper.sync()  # it checks the instruction, the code, and lets them in
    let_in = [m for m in (await keeper.status()).members if m.name == "Mak Long's laptop"]
    assert [m.role for m in let_in] == ["contributor"]
    helped = (await keeper.status()).helped
    assert [(h.action, h.name, h.done, h.by) for h in helped] == [
        ("let_in", "Mak Long's laptop", True, "Pak Hassan's laptop"),
        ("invited", RELATIVE, True, "Pak Hassan's laptop"),  # its word that it invited them
    ]
    await relative.sync()
    assert [restore["graph"] for restore in theirs.restores] == [ours.graph]
    await laptop.sync()
    status = await laptop.status()
    assert status.asking == []
    assert status.helping is not None
    assert status.helping.waiting == []
    newest = status.helping.done[0]
    assert (newest.action, newest.name, newest.done) == ("let_in", "Mak Long's laptop", True)


async def test_only_your_own_computers_allowed_may_invite_and_let_in(
    tmp_path: Path, cloud: Cloud
) -> None:
    """A relative's computer can't be allowed; and neither it, nor one of the keeper's own not
    allowed, can invite or let in: only the keeper can, they're told, as before."""
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    with pytest.raises(RuleError) as refused:
        await keeper.allow_helper(Helper(device=device_of(relative), allowed=True))
    assert refused.value.code == "not_your_own"
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper, allowed=False)
    assert (await laptop.status()).helping is None
    for computer in (relative, laptop):
        with pytest.raises(RuleError) as told:
            await computer.invite(Invite(email=COUSIN))
        assert told.value.code == "not_the_keeper"
        with pytest.raises(RuleError) as told:
            await computer.admit(Admit(device="0123456789abcdef", role="viewer"))
        assert told.value.code == "not_the_keeper"


async def test_an_instruction_forged_replayed_or_with_another_code_lets_no_one_in(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The attacks on the keeper's computer, through the laptop's folder: another code than the
    request gives, an instruction signed with another key, one moved to stand for another, one
    sent again, and one from a computer no longer allowed. Each is turned down, said so, and the
    computer asking is never let in."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    await laptop.invite(Invite(email=RELATIVE))
    _, _, code = await asks_to_join(tmp_path, cloud, laptop.invitation().text())
    await keeper.sync()
    await laptop.sync()
    [asking] = (await laptop.status()).asking
    member, setup = laptop.computer, laptop.setup
    assert isinstance(member, Member)
    assert setup is not None
    family = FamilyFile.model_validate_json((laptop.local / "family.json").read_bytes())

    async def turned_down(why: str) -> None:
        await laptop.sync()  # up to its own folder
        await keeper.sync()
        status = await keeper.status()
        assert [a.device for a in status.asking] == [asking.device]  # still only asking
        assert why in status.helped[0].why
        assert not status.helped[0].done

    # Another code than the request gives.
    laptop._instruct(member, setup, action="let_in", joining=asking.device, code="AAAA-AAAA")
    await turned_down("code")
    first = setup.instruction

    # Signed with another key than the laptop's.
    setup.instruction += 1
    number = setup.instruction
    forged = Instruction(
        device=member.device,
        number=number,
        made=datetime.now(UTC).isoformat(),
        action="let_in",
        joining=asking.device,
        code=code,
    )
    context = b"instruction " + f"{member.device}/{number}".encode()
    locked = seal_for(bytes.fromhex(family.keeper_dh), forged.model_dump_json().encode(), context)
    instruction_file(
        laptop,
        seal(Kind.INSTRUCTION, f"instruction/{member.device}/{number}", locked,
             Ed25519PrivateKey.generate(), None),
        number,
    )  # fmt: skip
    await turned_down("couldn't be checked")

    # The first one, moved to stand for a later number: its place is signed into it.
    setup.instruction += 1
    path = laptop.local / "instructions" / member.device / f"{first:08d}.ins"
    instruction_file(laptop, path.read_bytes(), setup.instruction)
    await turned_down("couldn't be checked")

    # Sent again as it was: done with already, so not even looked at.
    helped = len((await keeper.status()).helped)
    instruction_file(laptop, path.read_bytes(), first)
    await laptop.sync()
    await keeper.sync()
    assert len((await keeper.status()).helped) == helped

    # The right code, from the laptop once it's no longer allowed: as a changed app could send.
    await keeper.allow_helper(Helper(device=member.device, allowed=False))
    await keeper.sync()
    laptop._instruct(member, setup, action="let_in", joining=asking.device, code=code)
    await turned_down("isn't allowed")


async def test_instructions_out_of_shape_or_from_others_are_never_carried_out(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The attacks (security review of 0.8.0): the laptop's word naming an invited "account" of
    any length, one larger than an instruction is, and one named otherwise than the app names
    them; and a relative's computer's word, signed as its own. None is carried out, and none
    puts more than a name may be into the keeper's list."""
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    member, setup = laptop.computer, laptop.setup
    assert isinstance(member, Member)
    assert setup is not None
    assert isinstance(keeper.computer, Keeper)
    now = datetime.now(UTC).isoformat(timespec="seconds")

    def crafted(number: int, email: str) -> Instruction:
        return Instruction.model_construct(
            device=member.device, number=number, made=now, action="invited", email=email,
            joining="", code="", role="contributor",
        )  # fmt: skip

    # An "account" of any length, signed and locked as the laptop's own.
    setup.instruction += 1
    member.instruct(crafted(setup.instruction, "x" * 100_000 + "@example.com"))
    await laptop.sync()
    await keeper.sync()
    [helped] = (await keeper.status()).helped
    assert (helped.done, helped.name) == (False, "")
    assert "couldn't be checked" in helped.why

    # Larger than an instruction is: refused unread.
    setup.instruction += 1
    instruction_file(laptop, b"x" * (SMALL + 1), setup.instruction)
    await laptop.sync()
    await keeper.sync()
    place = f"instructions/{member.device}/{setup.instruction:08d}.ins"
    assert keeper.computer.suspect[place] == "larger than an instruction is"

    # Named otherwise than the app names them: never read, so never out of order.
    setup.instruction += 1
    member.instruct(crafted(setup.instruction, COUSIN))
    folder = laptop.local / "instructions" / member.device
    (folder / f"{setup.instruction:08d}.ins").rename(folder / f"{setup.instruction}.ins")
    await laptop.sync()
    await keeper.sync()
    assert len((await keeper.status()).helped) == 2  # those two, and no more

    # A relative's computer's word, signed with its own key: not one of the keeper's own.
    other = relative.computer
    assert isinstance(other, Member)
    other.instruct(
        Instruction(device=other.device, number=1, made=now, action="invited", email=COUSIN)
    )
    await relative.sync()
    await keeper.sync()
    assert [h.by for h in (await keeper.status()).helped] == ["Pak Hassan's laptop"] * 2
    assert keeper.setup is not None
    assert len(json.dumps(keeper.setup.helped)) < 2_000
    assert keeper.problem == ""


async def test_a_request_to_join_out_of_shape_stops_nothing(tmp_path: Path, cloud: Cloud) -> None:
    """The attack (security review of 0.8.0): a request to join, signed as its computer's own,
    whose keys aren't keys, put where the keeper's computer reads requests, by anyone the family
    folder is shared with. It's refused; the rounds go on, with the keeper's other computer
    allowed to let in; and the computers asking as they should are still listed."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    await keeper.invite(Invite(email=RELATIVE))
    _, _, code = await asks_to_join(tmp_path, cloud, keeper.invitation().text())
    for dh in ("zz", "00", "0" * 64 + "00"):
        key = Ed25519PrivateKey.generate()
        device = os.urandom(8).hex()
        ask = {
            "device": device,
            "sign": key.public_key().public_bytes_raw().hex(),
            "dh": dh,
            "name": "00",
        }
        path = keeper.local / "join" / f"{device}.req"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(seal(Kind.JOIN, f"join/{device}", json.dumps(ask).encode(), key, None))
    await keeper.sync()
    status = await keeper.status()
    assert keeper.problem == ""
    assert [asking.code for asking in status.asking] == [code]
    assert isinstance(keeper.computer, Keeper)
    assert sum(place.startswith("join/") for place in keeper.computer.suspect) == 3  # read
    await laptop.sync()
    assert laptop.problem == ""
    assert [asking.code for asking in (await laptop.status()).asking] == [code]


async def test_a_name_that_asks_to_join_stays_on_its_own_line(tmp_path: Path, cloud: Cloud) -> None:
    """The app takes a name of 60 characters; a program of a stranger's own, one with lines of
    its own, or turned round, to say beside the code what the app never said."""
    said = "Mak Long's laptop\n\u202eedoc eht dekcehc\u202c\n" + "\u2028 Checked by AncesTree. " * 9
    keeper, *_ = await two_computers(tmp_path, cloud)
    member, _ = Member.ask_to_join(keeper.local, tmp_path / "a-stranger", said)
    await keeper.sync()
    [name] = [ask.name for ask in (await keeper.status()).asking if ask.device == member.device]
    assert name == "Mak Long's laptop edoc eht dekcehc Checked by AncesTree. Che"


async def test_the_example_family_never_starts_nor_joins_a_family_folder(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Put right in the security review of 0.8.0: in the example family, made up, an
    invitation taken, a family folder joined, started or kept again would bring a real family
    into one marked made up, which the bar says is, and which is removed as the example. Each
    is refused, saying where to go, and nothing is kept."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    await keeper.invite(Invite(email=RELATIVE))
    looking = fresh(cloud, Family(tmp_path / "example"))
    looking.made_up = True
    invitation = keeper.invitation().text()
    attempts: list[Callable[[], Awaitable[object]]] = [
        lambda: looking.take_invitation(invitation),
        lambda: looking.join(JoinFamily(computer="Mak Long's laptop")),
        lambda: looking.start(StartFamily(family="Keluarga Contoh", computer="Mak Long's laptop")),
        lambda: looking.recover(Recover(code="AAAA BBBB CCCC DDDD EEEE FFFF GG")),
    ]
    for attempt in attempts:
        with pytest.raises(RuleError) as refused:
            await attempt()
        assert refused.value.code == "example_family"
        assert "a family of your own" in refused.value.message
    assert looking.setup is None
    assert not (tmp_path / "example" / "familyfolder").exists()


async def test_a_keepers_computer_starting_afresh_carries_out_nothing_asked_before(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Put right in the security review of 0.8.0: a keeper's computer recovered, or the family
    taken over, starts with no word of what its other computers asked, nor of whom it allowed.
    The laptop allowed before is told it isn't, and allowed again, what it asked before is
    never carried out a second time: only what it asks from then on."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    await laptop.invite(Invite(email=RELATIVE))
    await laptop.sync()
    await keeper.sync()
    assert [h.action for h in (await keeper.status()).helped] == ["invited"]
    setup = keeper.setup
    assert setup is not None
    # As a keeper's computer recovered, or taken over, has it: nothing of before.
    setup.helpers, setup.left, setup.instructed, setup.helped = [], {}, {}, []
    await keeper.sync()
    await laptop.sync()
    assert (await laptop.status()).helping is None  # told it isn't allowed
    # What it asked before, read again, is turned down: it isn't allowed here yet.
    assert [(h.action, h.done) for h in (await keeper.status()).helped] == [("invited", False)]
    setup.helped, setup.instructed = [], {}  # as if allowed again before that was read

    setup.recovering = True
    with pytest.raises(RuleError) as waiting:
        await keeper.allow_helper(Helper(device=device_of(laptop), allowed=True))
    assert waiting.value.code == "still_recovering"
    setup.recovering = False
    await keeper.allow_helper(Helper(device=device_of(laptop), allowed=True))
    await keeper.sync()
    assert (await keeper.status()).helped == []  # the invitation asked before isn't again
    await laptop.sync()
    assert (await laptop.status()).helping is not None
    await laptop.invite(Invite(email=COUSIN))
    await laptop.sync()
    await keeper.sync()
    assert [(h.action, h.name) for h in (await keeper.status()).helped] == [("invited", COUSIN)]


async def test_an_invitation_from_before_a_removal_doesnt_keep_the_folder_shared(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Put right in the security review of 0.8.0: the laptop's word that it invited an account,
    read after the keeper removed that account's computer, kept the folder shared with it. Only
    an invitation made after the removal does now."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    setup = keeper.setup
    assert setup is not None
    await laptop.invite(Invite(email=COUSIN))  # made now...
    assert COUSIN in cloud.items[setup.folder].shared
    later = (datetime.now(UTC) + timedelta(minutes=1)).isoformat(timespec="seconds")
    setup.unshare, setup.unshare_since = [COUSIN], {COUSIN: later}  # ...removed after
    await laptop.sync()
    await keeper.sync()
    [helped] = (await keeper.status()).helped
    assert (helped.action, helped.done) == ("invited", True)
    assert COUSIN not in cloud.items[setup.folder].shared  # the removal stands
    assert setup.unshare == []
    assert setup.unshare_since == {}

    earlier = (datetime.now(UTC) - timedelta(minutes=1)).isoformat(timespec="seconds")
    await laptop.invite(Invite(email=COUSIN))  # invited again, after a removal noted before
    setup.unshare, setup.unshare_since = [COUSIN], {COUSIN: earlier}
    await laptop.sync()
    await keeper.sync()
    assert COUSIN in cloud.items[setup.folder].shared


async def a_relative_and_the_laptop(
    tmp_path: Path, cloud: Cloud
) -> tuple[FamilyFolder, FamilyFolder, str]:
    """The keeper's computer, its laptop allowed to help, and a relative's computer let in:
    the relative's by its id."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    await keeper.invite(Invite(email=RELATIVE))
    relative, _, _ = await asks_to_join(tmp_path, cloud, keeper.invitation().text())
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="viewer"))
    await relative.sync()
    await laptop.sync()
    return keeper, laptop, asking.device


def clock(monkeypatch: pytest.MonkeyPatch, hours: float) -> None:
    """This module's clock, so many hours off: as another computer's might be."""
    off = timedelta(hours=hours)

    class Off(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return datetime.now(tz) + off

    monkeypatch.setattr(familyfolder_service, "datetime", Off)


async def test_an_invitation_before_a_removal_by_the_record_never_undoes_it(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The review's #11: which came first was the two computers' clocks. The
    laptop, its clock two hours fast, invites the relative again; then the keeper's computer
    removes theirs. By the clocks the invitation came after, and the folder stayed shared."""
    keeper, laptop, device = await a_relative_and_the_laptop(tmp_path, cloud)
    clock(monkeypatch, 2)
    await laptop.invite(Invite(email=RELATIVE))
    monkeypatch.undo()
    cloud.failing = {"unshare"}  # Drive refuses for now: the removal waits on the next round
    await keeper.remove(OneComputer(device=device))
    cloud.failing = set()
    await laptop.sync()
    await keeper.sync()
    assert keeper.setup is not None
    assert RELATIVE not in cloud.items[keeper.setup.folder].shared  # the removal stands


async def test_an_invitation_after_a_removal_by_the_record_stands(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keeper's computer removes the relative's; the laptop, having read that, its clock
    two hours slow, invites them again. By the clocks the invitation came first, and the folder
    stopped being shared with them."""
    keeper, laptop, device = await a_relative_and_the_laptop(tmp_path, cloud)
    cloud.failing = {"unshare"}
    await keeper.remove(OneComputer(device=device))
    await laptop.sync()  # it has the removal
    clock(monkeypatch, -2)
    await laptop.invite(Invite(email=RELATIVE))
    monkeypatch.undo()
    cloud.failing = set()
    await laptop.sync()
    await keeper.sync()
    assert keeper.setup is not None
    assert RELATIVE in cloud.items[keeper.setup.folder].shared  # invited again, after


async def test_removing_your_other_computer_takes_its_permission_away(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Removed at the keeper's computer, the laptop is told it may help no longer."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    assert (await laptop.status()).helping is not None
    device = device_of(laptop)
    await keeper.remove(OneComputer(device=device))
    assert keeper.setup is not None
    assert keeper.setup.helpers == []
    await keeper.sync()
    await laptop.sync()
    assert (await laptop.status()).helping is None
    [gone] = [m for m in (await keeper.status()).members if m.device == device]
    assert (gone.role, gone.helps) == ("removed", False)


async def test_your_other_computer_says_when_the_keepers_isnt_running(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The keeper's computer says it runs every few minutes: a quarter of an hour without a word,
    and the laptop says it isn't running, so what it asked waits."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    helping = laptop.helping
    assert helping is not None
    long_ago = datetime.now(UTC) - timedelta(minutes=16)
    laptop.helping = helping.model_copy(update={"looked": long_ago.isoformat()})
    status = (await laptop.status()).helping
    assert status is not None
    assert not status.running


# --- A clock that was wrong, put right -----------------------------------------------------------


async def test_a_clock_put_right_never_seems_in_step_for_as_long_as_it_was_ahead(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last round went through with the clock a year ahead: with no internet since it was
    put right, the family seemed in step "just now", with no warning, for that year."""
    keeper, _, _, _ = await joined_by_invitation(tmp_path, cloud)
    clock(monkeypatch, 365 * 24)
    await keeper.sync()
    monkeypatch.undo()
    cloud.offline = True
    await keeper.sync()
    status = await keeper.status()
    assert not status.through
    assert status.last_sync is not None
    assert status.last_sync <= datetime.now(UTC)
    kept = status.last_sync
    await keeper.sync()
    assert (await keeper.status()).last_sync == kept  # counted from then on, as ever


async def test_your_other_computer_hears_again_once_the_keepers_clock_is_put_right(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keeper's computer said it ran with its clock a day ahead, then said no more until
    that day came: to the laptop it ran all day, on or off."""
    keeper, _ = await keeper_with_project(tmp_path, cloud)
    laptop, _ = await keepers_laptop(tmp_path, cloud, keeper)
    clock(monkeypatch, 24)
    await keeper.sync()
    monkeypatch.undo()
    await keeper.sync()
    await laptop.sync()
    status = (await laptop.status()).helping
    assert status is not None
    assert status.looked is not None
    assert status.looked <= datetime.now(UTC)


async def test_an_offer_withdrawn_with_the_clock_ahead_is_heeded_a_week_all_the_same(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not for as long as the clock was ahead: the computer it was made to has had the keys."""
    keeper, _, relative, _ = await joined_by_invitation(tmp_path, cloud)
    await keeper.sync()
    await keeper.offer(OfferFamily(device=device_of(relative)))
    await relative.sync()
    clock(monkeypatch, 365 * 24)
    await keeper.withdraw()
    monkeypatch.undo()
    assert keeper.setup is not None
    await keeper.sync()
    assert len(keeper.setup.offers) == 1  # it may have been taken just then
    clock(monkeypatch, 8 * 24)
    await keeper.sync()
    assert keeper.setup.offers == []


# --- What came from the keeper while something sent waited -------------------------------------


async def test_what_came_from_the_keeper_while_something_waited_is_never_put_back(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, theirs, device = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Tok San"
    await relative.sync()  # sent, and waiting for the keeper
    someone(ours.graph, SITI)["occupation"] = "Teacher"
    await keeper.sync()
    await relative.sync()  # the keeper's own change arrives meanwhile
    assert someone(theirs.graph, SITI)["occupation"] == "Teacher"

    someone(ours.graph, SITI)["occupation"] = "Head teacher"  # changed again, then answered
    assert isinstance(keeper.computer, Keeper)
    keeper.computer.answer(device, 1, ["Hassan bin Ismail: Nickname"], "Not that one")
    await keeper.sync()
    await relative.sync()
    assert someone(theirs.graph, SITI)["occupation"] == "Head teacher"
    assert (await relative.status()).pending == 0


async def test_something_saved_as_the_family_arrives_is_never_lost(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    keeper, ours, relative, theirs, _device = await admitted(tmp_path, cloud)
    someone(ours.graph, SITI)["occupation"] = "Teacher"
    await keeper.sync()

    saving = ["Tok San"]

    def slow(*args: Any, **kept: Any) -> Any:
        made = build_archive(*args, **kept)
        if saving:  # saved here while the photos were gathered
            someone(theirs.graph, HASSAN)["nickname"] = saving.pop()
        return made

    monkeypatch.setattr(familyfolder_service, "build_archive", slow)
    await relative.sync()
    assert someone(theirs.graph, SITI)["occupation"] == "Teacher"
    assert someone(theirs.graph, HASSAN)["nickname"] == "Tok San"
    await keeper.sync()
    [waiting] = (await keeper.status()).changes  # and sent
    assert waiting.changed == 1

    # Someone who never stops typing: the family waits for the next round, and says so.
    saving += [str(n) for n in range(9)]
    someone(ours.graph, SITI)["occupation"] = "Head teacher"
    await keeper.sync()
    await relative.sync()
    assert someone(theirs.graph, SITI)["occupation"] == "Teacher"
    assert (await relative.status()).problem == familyfolder_service.CHANGING
    saving.clear()
    await relative.sync()
    assert someone(theirs.graph, SITI)["occupation"] == "Head teacher"
    assert someone(theirs.graph, HASSAN)["nickname"] == "6"


# --- Stopped half-way, damaged, or up to no good ------------------------------------------------


class PowerCutError(BaseException):
    """The app ended just here."""


def started_again(tmp_path: Path, cloud: Cloud, email: str, family: Family) -> FamilyFolder:
    """The same computer, the app started again: only what it kept is left of it."""
    folder = computer(tmp_path, cloud, email, family)
    folder._make_mirror()
    return folder


async def test_a_family_being_taken_in_as_the_app_ended_leaves_no_copy_behind(
    tmp_path: Path, cloud: Cloud
) -> None:
    """Windows ends AncesTree with the computer, whatever it's at. Each time it was taking the
    family in, a copy of all of it stayed, every photo in it, and nothing ever took it away."""
    _, _, _, theirs, _ = await admitted(tmp_path, cloud)
    received = theirs.data_dir / "familyfolder" / "received"
    photo = received / "ancestree-received-k3v9x2" / "people" / HASSAN / "profile" / "display.webp"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"a photo")
    (received / "ancestree-backup-2026-12-29T20-00-00.zip").write_bytes(b"all of it, packed")

    again = started(cloud, theirs, RELATIVE)
    assert not received.exists() or list(received.iterdir()) == []
    await again.sync()
    assert (await again.status()).problem == ""


async def test_a_round_with_nothing_new_writes_and_looks_up_next_to_nothing(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A round comes every minute for weeks. Each wrote the whole list of the family's files
    twice over, a gigabyte a day for 1,900 files, and a relative's computer worked out where
    every one of them really was, twice, which took most of the round."""
    keeper, _, relative, _, _ = await admitted(tmp_path, cloud)
    for folder in (keeper, relative):
        await folder.sync()
    wrote: list[str] = []
    looked: list[Path] = []
    replace, resolve = Path.replace, Path.resolve

    def replaced(self: Path, target: Path) -> Path:
        wrote.append(Path(target).name)
        return replace(self, target)

    def resolved(self: Path, strict: bool = False) -> Path:
        if self.is_relative_to(relative.local):
            looked.append(self)
        return resolve(self, strict)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "replace", replaced)
        patched.setattr(Path, "resolve", resolved)
        for folder in (keeper, relative):
            await folder.sync()
            assert (await folder.status()).through
    assert set(wrote) <= {"setup.json"}  # when it was last in step
    assert looked == []

    (relative.dir / "mirror.json").unlink()  # gone by another's hand: there again in a minute
    await relative.sync()
    assert (relative.dir / "mirror.json").is_file()


@pytest.mark.parametrize("ended", ["before", "after"])
async def test_a_change_set_half_written_is_still_the_keepers_own(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch, ended: str
) -> None:
    keeper, ours, relative, theirs, _device = await admitted(tmp_path, cloud)
    someone(ours.graph, HASSAN)["nickname"] = "Pak Hassan"
    write = Computer._write

    def ends(self: Computer, relative: str, blob: bytes) -> None:
        if ended == "after" or not relative.startswith("record/"):
            write(self, relative, blob)
        if relative.startswith("record/"):
            raise PowerCutError

    with monkeypatch.context() as patched:
        patched.setattr(Computer, "_write", ends)
        with pytest.raises(PowerCutError):
            await keeper.sync()
    keeper = started_again(tmp_path, cloud, KEEPER, ours)
    await keeper.sync()
    assert not (await keeper.status()).replaced
    await relative.sync()
    assert someone(theirs.graph, HASSAN)["nickname"] == "Pak Hassan"


async def test_a_folder_that_cant_be_read_just_now_isnt_emptied_everywhere(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    keeper, ours, _relative, _theirs, _device = await admitted(tmp_path, cloud)
    photo = Path("people") / HASSAN / "profile" / "display.webp"
    (ours.data_dir / photo).parent.mkdir(parents=True)
    (ours.data_dir / photo).write_bytes(b"a made-up photo")
    await keeper.sync()

    listed = os.scandir

    def refused(folder: str) -> Any:
        if Path(folder).name == HASSAN:
            raise PermissionError(13, "Access is denied", str(folder))
        return listed(folder)

    with monkeypatch.context() as patched:
        patched.setattr(os, "scandir", refused)
        await keeper.sync()
    assert keeper.computer is not None
    assert f"file/{photo.as_posix()}" in keeper.computer.state["people"]  # not said to be gone
    # In plain words, with no number or file's path, which say nothing to the family.
    assert "this computer didn't let AncesTree use a file it needs" in keeper.problem
    assert "Errno" not in keeper.problem
    assert str(ours.data_dir) not in keeper.problem
    await keeper.sync()
    assert not keeper.problem


async def test_a_disk_that_fills_never_spoils_what_the_keeper_wrote(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    keeper, ours, relative, theirs, _device = await admitted(tmp_path, cloud)
    photo = Path("people") / HASSAN / "profile" / "display.webp"
    (ours.data_dir / photo).parent.mkdir(parents=True)
    (ours.data_dir / photo).write_bytes(b"a made-up photo" * 100)
    write = Path.write_bytes

    def full(self: Path, data: bytes) -> int:
        if "computer" in self.parts:  # its own copy of what it wrote
            write(self, data[: len(data) // 2])
            raise OSError(28, "No space left on device")
        return write(self, data)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "write_bytes", full)
        await keeper.sync()
        status = await keeper.status()
        assert status.trouble == "problem"  # never a green light
        assert "disk is full" in status.problem
    await keeper.sync()
    await relative.sync()
    assert (await relative.status()).problem == ""
    assert (theirs.data_dir / photo).read_bytes() == b"a made-up photo" * 100


@pytest.mark.parametrize("why", ["the app ended", "the disk was full"])
async def test_a_removal_stopped_anywhere_is_carried_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    write = Computer._write
    for at in range(20):
        here, there = tmp_path / str(at), Cloud()
        keeper, ours, relative, theirs = await joined_by_invitation(here, there)
        device = device_of(relative)
        cousin, cousins = await a_third_relative(here, there, keeper)
        written = 0

        def ends(self: Computer, relative: str, blob: bytes, at: int = at) -> None:
            nonlocal written
            written += 1
            if written == at + 1:
                raise PowerCutError if why == "the app ended" else OSError(28, "No space left")
            write(self, relative, blob)

        stopped = False
        with monkeypatch.context() as patched:
            patched.setattr(Computer, "_write", ends)
            try:
                await keeper.remove(OneComputer(device=device))
            except PowerCutError, OSError, RuleError:
                stopped = True
        if why == "the app ended":
            keeper = started_again(here, there, KEEPER, ours)
        await keeper.sync()
        await cousin.sync()  # reads whatever got out before it stopped
        await keeper.remove(OneComputer(device=device))  # asked again, if it wasn't kept
        someone(ours.graph, SITI)["occupation"] = "Teacher"
        await keeper.sync()
        await cousin.sync()
        await relative.sync()
        assert (await cousin.status()).problem == "", at
        assert someone(cousins.graph, SITI)["occupation"] == "Teacher", at
        assert "occupation" not in someone(theirs.graph, SITI), at
        assert keeper.setup is not None
        assert there.items[keeper.setup.folder].shared.keys() == {COUSIN}, at
        if not stopped:
            break
    assert at > 4  # each of its writes was tried


async def test_an_answer_heard_as_the_app_ends_is_heard_after_all(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    keeper, _ours, relative, theirs, device = await admitted(tmp_path, cloud)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    await keeper.sync()
    assert isinstance(keeper.computer, Keeper)
    keeper.computer.answer(device, 1, ["Hassan bin Ismail: Nickname"], "Not that one, please")
    await keeper.sync()

    def ends(*_: Any) -> None:
        raise PowerCutError

    with monkeypatch.context() as patched:
        patched.setattr(FamilyFolder, "_heard_back", ends)
        with pytest.raises(PowerCutError):
            await relative.sync()
    relative = started_again(tmp_path, cloud, RELATIVE, theirs)
    await relative.sync()
    someone(theirs.graph, SITI)["occupation"] = "Teacher"
    await relative.sync()
    await keeper.sync()
    assert [changes.changed for changes in (await keeper.status()).changes] == [1]


async def test_one_relatives_folder_never_stops_the_family_or_their_own_removal(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, ours, relative, _theirs = await joined_by_invitation(tmp_path, cloud)
    device = device_of(relative)
    cousin, cousins = await a_third_relative(tmp_path, cloud, keeper)
    drive = cloud.as_account(RELATIVE)
    assert relative.setup is not None
    inbox = drive.create_folder("inbox", relative.setup.own_folder)
    own = drive.create_folder(device, inbox.id)
    drive.upload("00000009.prop", own.id, b"a file")
    await keeper.sync()
    folder = drive.create_folder("00000009.prop", own.id)  # and a folder of the same name
    drive.upload("a.prop", folder.id, b"a file in it")
    someone(ours.graph, SITI)["occupation"] = "Teacher"
    await keeper.sync()
    await cousin.sync()
    assert someone(cousins.graph, SITI)["occupation"] == "Teacher"
    assert "Mak Long's laptop" in (await keeper.status()).problem

    await keeper.remove(OneComputer(device=device))
    assert keeper.setup is not None
    assert RELATIVE not in cloud.items[keeper.setup.folder].shared
    assert (await keeper.status()).problem == ""


async def test_a_computer_nothing_can_be_locked_for_never_asks(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _ours, relative, _theirs, _device = await admitted(tmp_path, cloud)
    assert relative.computer is not None
    device, sign = "ab" * 8, Ed25519PrivateKey.generate()
    ask = JoinRequest(
        device=device,
        sign=sign.public_key().public_bytes_raw().hex(),
        dh="00" * 32,
        name=seal_for(
            bytes.fromhex(
                FamilyFile.model_validate_json(
                    (relative.local / "family.json").read_bytes()
                ).keeper_dh
            ),
            b"Pak Su's PC",
            b"join " + device.encode(),
        ).hex(),
    )
    drive = cloud.as_account(RELATIVE)
    own = drive.create_folder(f"{OWN_FOLDER} ({family_of(relative)}, {device})", None)
    drive.share(own.id, KEEPER)
    blob = seal(Kind.JOIN, f"join/{device}", ask.model_dump_json().encode(), sign, None)
    drive.upload(f"{device}.req", drive.create_folder("join", own.id).id, blob)
    await keeper.sync()
    assert (await keeper.status()).asking == []


async def test_what_a_power_cut_damaged_is_found_out_again(tmp_path: Path, cloud: Cloud) -> None:
    keeper, ours, relative, theirs, _device = await admitted(tmp_path, cloud)
    for family in (ours, theirs):
        for name in ("mirror.json", "named.json"):
            path = family.data_dir / "familyfolder" / name
            path.write_bytes(bytes(path.stat().st_size))
    keeper = started_again(tmp_path, cloud, KEEPER, ours)
    relative = started_again(tmp_path, cloud, RELATIVE, theirs)
    someone(ours.graph, SITI)["occupation"] = "Teacher"
    await keeper.sync()
    await relative.sync()
    assert (await keeper.status()).problem == (await relative.status()).problem == ""
    assert someone(theirs.graph, SITI)["occupation"] == "Teacher"


async def test_a_relatives_own_folder_put_in_the_bin_is_made_again(
    tmp_path: Path, cloud: Cloud
) -> None:
    keeper, _ours, relative, theirs, _device = await admitted(tmp_path, cloud)
    assert relative.setup is not None
    cloud.as_account(RELATIVE).trash(relative.setup.own_folder)
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    assert (await relative.status()).problem == ""
    await keeper.sync()
    assert [changes.changed for changes in (await keeper.status()).changes] == [1]


async def test_a_relatives_own_folder_renamed_in_drive_is_made_again(
    tmp_path: Path, cloud: Cloud
) -> None:
    """The keeper's computer finds relatives' folders by name: one renamed by its owner was never
    heard from again, and neither computer said so."""
    keeper, _ours, relative, theirs, _device = await admitted(tmp_path, cloud)
    assert relative.setup is not None
    before = relative.setup.own_folder
    cloud.items[before].name = "Old things"
    someone(theirs.graph, HASSAN)["nickname"] = "Pak Hassan"
    await relative.sync()
    assert (await relative.status()).problem == ""
    await keeper.sync()
    assert [changes.changed for changes in (await keeper.status()).changes] == [1]
    assert cloud.items[before].name == "Old things"  # theirs, left as it is
    own = relative.setup.own_folder
    await relative.sync()
    assert relative.setup.own_folder == own  # made again once


async def test_what_a_relative_chooses_as_the_family_arrives_stays(
    tmp_path: Path, cloud: Cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Who they are, their language and their tree's colours never travel: making the family
    ready to take in, with its photos to fetch, can take minutes, and they may choose meanwhile."""
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    write_kinship_settings(ours.data_dir, KinshipSettings(language="ms"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role="contributor"))
    await relative.sync()

    ours.graph["people"][0]["nickname"] = "Tok Su"
    await keeper.sync()
    build = build_archive
    chosen = MeSettings(person=UUID(ours.graph["people"][0]["id"]))

    def slow(*args: Any, **options: Any) -> Path | None:
        made = build(*args, **options)
        if read_me(theirs.data_dir) != chosen:
            write_me(theirs.data_dir, chosen)
            write_kinship_settings(theirs.data_dir, KinshipSettings(language="jv"))
            write_tree_settings(theirs.data_dir, TreeSettings(colours="generation"))
        return made

    monkeypatch.setattr(familyfolder_service, "build_archive", slow)
    await relative.sync()
    assert theirs.graph["people"][0]["nickname"] == "Tok Su"  # the family came in
    assert read_me(theirs.data_dir) == chosen
    assert read_kinship_settings(theirs.data_dir).language == "jv"
    assert read_tree_settings(theirs.data_dir).colours == "generation"
