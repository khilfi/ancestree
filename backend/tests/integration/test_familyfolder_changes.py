"""Changes sent back through the family folder, with a real database on the keeper's
computer: the keeper's review of what a relative's computer sent, as changes from a copy to edit
were reviewed; bringing them in, turning them down, a trusted computer's coming in by
themselves, and Take back. The relative's computer stands in for its database, as in the unit
tests. The made-up family, Keluarga Contoh."""

from __future__ import annotations

from contextlib import suppress
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from neo4j import AsyncDriver
from PIL import Image

from ancestree.config import Settings
from ancestree.domain.biography import BiographyUpdate
from ancestree.domain.familyfolder import (
    Admit,
    BringIn,
    ChangeRole,
    Invite,
    JoinFamily,
    ReviewChanges,
    StartFamily,
    TurnDown,
)
from ancestree.domain.kinship import KinshipSettings
from ancestree.domain.map import MapPins, Pin
from ancestree.exchange.backup import create_backup
from ancestree.exchange.restore import restore_archive
from ancestree.familyfolder.changes import pack, unpack
from ancestree.familyfolder.computers import Keeper
from ancestree.familyfolder.google import Client, Tokens
from ancestree.familyfolder.models import Proposal, RecordChange
from ancestree.familyfolder.seals import Kind, peek, unseal
from ancestree.migrations.runner import apply_migrations
from ancestree.repo.export import export_graph
from ancestree.seed.loader import load_seed
from ancestree.services import (
    biography,
    exports,
    familyfolder,
    imports,
    journal,
    people,
    photos,
)
from ancestree.services.context import Context, NotFoundError, RuleError
from ancestree.services.familyfolder import ROUNDS_ALIKE, FamilyFolder
from ancestree.services.history import History
from ancestree.storage import files
from ancestree.storage.settings import (
    read_kinship_settings,
    read_pins,
    write_kinship_settings,
    write_pins,
)
from tests.fake_drive import Cloud
from tests.unit.test_familyfolder_service import KEEPER, RELATIVE, Family, computer

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

AMINAH = "00000000-0000-4000-8000-00000000a001"
LINK = "00000000-0000-4000-8000-00000000a0a1"


async def keepers_family(driver: AsyncDriver, settings: Settings) -> list[dict[str, Any]]:
    graph = await export_graph(driver, settings.neo4j_database)
    people: list[dict[str, Any]] = graph["people"]
    return people


async def two_computers(
    driver: AsyncDriver, settings: Settings, tmp_path: Path, role: str = "contributor"
) -> tuple[FamilyFolder, FamilyFolder, Family, str, Context]:
    """The keeper's computer, on the made-up family in the database, and a relative's, let in
    with `role` and the family received."""
    await apply_migrations(driver, settings.neo4j_database)
    await load_seed(driver, settings.neo4j_database)
    cloud = Cloud()
    ctx = Context(driver, settings.neo4j_database, settings.data_dir)
    keeper = FamilyFolder(
        ctx,
        client=Client("made-up-client", "made-up-secret"),
        drive=lambda session: cloud.as_account(session.email),
        history=History(),
    )
    keeper._signed_in(Client("made-up-client", "made-up-secret"), Tokens("r", KEEPER))
    keeper.history.journal = lambda step, how: journal.record(
        ctx.data_dir, step, keeper.journaling() or "", how
    )  # as the app has it: who changed this
    await keeper.start(StartFamily(family="Keluarga Contoh", computer="Keeper's PC"))
    await keeper.invite(Invite(email=RELATIVE))
    theirs = Family(tmp_path / "relative-data")
    relative = computer(tmp_path, cloud, RELATIVE, theirs)
    [shared] = await relative.shared()
    await relative.join(JoinFamily(folder=shared.id, computer="Mak Long's laptop"))
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role=role))  # type: ignore[arg-type]
    await relative.sync()
    assert len(theirs.restores) == 1
    return keeper, relative, theirs, asking.device, ctx


def someone_real(graph: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = next(
        p for p in sorted(graph["people"], key=lambda p: p["id"]) if not p.get("placeholder")
    )
    return found


def add_a_daughter(graph: dict[str, Any], parent: str) -> None:
    graph["people"].append(
        {
            "id": AMINAH,
            "full_name": "Aminah binti Ali",
            "gender": "female",
            "placeholder": False,
            "has_photo": False,
            "photo_version": 0,
        }
    )
    graph["links"].append(
        {
            "type": "PARENT_OF",
            "source": parent,
            "target": AMINAH,
            "properties": {"id": LINK, "kind": "biological"},
        }
    )


async def test_the_keeper_reviews_and_brings_in_what_a_relative_sent(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    keeper, relative, theirs, device, ctx = await two_computers(driver, settings, tmp_path)
    who = someone_real(theirs.graph)
    who["nickname"] = "Tok Su"
    add_a_daughter(theirs.graph, who["id"])
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes

    preview = await keeper.review(device, waiting.proposal, ReviewChanges())
    kinds = sorted(change.kind for change in preview.changes)
    assert kinds == ["add_link", "add_person", "set"]
    assert all(change.ticked for change in preview.changes)
    assert not any(change.clash for change in preview.changes)

    done = await keeper.bring_in(device, BringIn(proposal=waiting.proposal))
    assert (done.people, done.links, done.changed, done.left_out) == (1, 1, 1, 0)
    assert done.label == "Changes from Mak Long's laptop"
    people = {p["id"]: p for p in await keepers_family(driver, settings)}
    assert people[who["id"]]["nickname"] == "Tok Su"
    assert people[AMINAH]["full_name"] == "Aminah binti Ali"
    assert (await keeper.status()).changes == []
    with pytest.raises(NotFoundError):
        await keeper.bring_in(device, BringIn(proposal=waiting.proposal))  # once only

    [line] = journal.journal_of(ctx.data_dir, who["id"])  # who changed this
    assert (line.what, line.by, line.from_computer, line.from_email) == (
        "Changes from Mak Long's laptop",
        "Keeper's PC",
        "Mak Long's laptop",
        RELATIVE,
    )

    await relative.sync()  # what was taken is the family's now
    files = theirs.restores[-1]["files"]
    assert f"people/{who['id']}/journal.json" in files  # who changed it, there too
    status = await relative.status()
    assert status.pending == 0
    assert status.answers == []  # all taken: no note
    assert relative.computer is not None
    assert relative.computer.waiting == {}

    [earlier] = await imports.list_imports(ctx)
    assert (earlier.kind, earlier.for_name, earlier.people) == ("folder", "Mak Long's laptop", 1)
    taken = await imports.take_back(ctx, keeper.history, earlier.id)
    assert taken.moved == 1
    people = {p["id"]: p for p in await keepers_family(driver, settings)}
    assert AMINAH not in people
    assert people[who["id"]].get("nickname") != "Tok Su"


@pytest.mark.parametrize("next_change", ["again", "story", "taken out"])
async def test_what_a_relative_changes_as_the_keeper_reviews_comes_next(
    driver: AsyncDriver, settings: Settings, tmp_path: Path, next_change: str
) -> None:
    """A relative changed someone, then took them out a minute later, just as the keeper brought
    in the first. The keeper's computer waited for a fresher sending than the second, made before
    the first was answered; and the relative's took it for sent, being the same as before. The
    keeper never saw it, until that relative changed something else. Another edit of the same
    person, or of their story, always came."""
    keeper, relative, theirs, device, _ = await two_computers(driver, settings, tmp_path)
    who = someone_real(theirs.graph)["id"]
    story = theirs.data_dir / "people" / who / "biography.md"
    someone_real(theirs.graph)["nickname"] = "Tok Su"
    if next_change == "story":
        story.parent.mkdir(parents=True, exist_ok=True)
        story.write_bytes(b"She kept a garden.\n")
    await relative.sync()
    await keeper.sync()
    [first] = (await keeper.status()).changes
    if next_change == "again":
        someone_real(theirs.graph)["nickname"] = "Tok Su Ali"
    elif next_change == "story":
        story.write_bytes(b"She kept a garden, and sang in it.\n")
    else:
        theirs.graph["people"] = [p for p in theirs.graph["people"] if p["id"] != who]
        theirs.graph["links"] = [
            link for link in theirs.graph["links"] if who not in (link["source"], link["target"])
        ]
    await relative.sync()
    await keeper.bring_in(device, BringIn(proposal=first.proposal))

    await relative.sync()
    await keeper.sync()
    [second] = (await keeper.status()).changes
    changes = (await keeper.review(device, second.proposal, ReviewChanges())).changes
    if next_change == "again":
        assert [change.after for change in changes] == ["Tok Su Ali"]
    else:
        kind = {"story": "story", "taken out": "remove_person"}[next_change]
        assert kind in {change.kind for change in changes}
    await relative.sync()  # and no more than once for each answer
    await keeper.sync()
    [still] = (await keeper.status()).changes
    assert still.proposal == second.proposal


async def test_a_sending_written_again_under_its_number_isnt_what_the_keeper_said_yes_to(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    """A computer whose owner changed the app replaces its sending in its own Drive while the
    keeper reads the first: the same number, signed as rightly, with other words in it."""
    keeper, relative, theirs, device, _ = await two_computers(driver, settings, tmp_path)
    who = someone_real(theirs.graph)
    who["nickname"] = "Tok Su"
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    read = await keeper.review(device, waiting.proposal, ReviewChanges())
    assert [change.after for change in read.changes] == ["Tok Su"]

    member = relative.computer
    assert member is not None
    name = f"inbox/{device}/{waiting.proposal:08d}.prop"
    place = f"inbox/{device}/{waiting.proposal}"
    blob = (relative.local / name).read_bytes()
    key = member.keys[max(member.keys)]
    signer = {member.sign.public_key().public_bytes_raw()}
    sent = Proposal.model_validate_json(unseal(blob, place, Kind.PROPOSAL, signer, key).payload)
    family = unpack(sent.family)
    next(p for p in family["family"]["people"] if p["id"] == who["id"])["nickname"] = "The thief"
    sent = sent.model_copy(update={"family": pack(family)})
    member._write(name, member._sealed(Kind.PROPOSAL, place, sent.model_dump_json().encode()))
    await relative.sync()
    await keeper.sync()

    yes = BringIn(proposal=waiting.proposal, chosen=[read.changes[0].id], sending=read.sending)
    with pytest.raises(RuleError, match="sent something else since"):
        await keeper.bring_in(device, yes)
    people = {p["id"]: p for p in await keepers_family(driver, settings)}
    assert people[who["id"]].get("nickname") is None
    again = await keeper.review(device, waiting.proposal, ReviewChanges())
    assert [change.after for change in again.changes] == ["The thief"]  # shown for what it is


async def test_what_the_keeper_doesnt_take_goes_back_with_a_note(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    keeper, relative, theirs, device, _ = await two_computers(driver, settings, tmp_path)
    who = someone_real(theirs.graph)
    who["nickname"] = "Tok Su"
    add_a_daughter(theirs.graph, who["id"])
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    preview = await keeper.review(device, waiting.proposal, ReviewChanges())
    chosen = [change.id for change in preview.changes if change.kind == "set"]
    await keeper.bring_in(
        device, BringIn(proposal=waiting.proposal, chosen=chosen, note="Who are her parents?")
    )
    await relative.sync()
    [answer] = (await relative.status()).answers
    assert answer.note == "Who are her parents?"
    assert any("Aminah binti Ali" in line for line in answer.left_out)
    latest = theirs.restores[-1]["graph"]
    assert AMINAH not in {p["id"] for p in latest["people"]}  # not taken: gone here too
    assert next(p for p in latest["people"] if p["id"] == who["id"])["nickname"] == "Tok Su"

    del next(p for p in theirs.graph["people"] if p["id"] == who["id"])["nickname"]
    theirs.graph["people"][0]["occupation"] = "Teacher"
    await relative.sync()
    await keeper.sync()
    [again] = (await keeper.status()).changes
    await keeper.turn_down(device, TurnDown(proposal=again.proposal, note="Not now, please"))
    await relative.sync()
    answers = (await relative.status()).answers
    assert answers[-1].note == "Not now, please"
    assert answers[-1].left_out  # everything it sent, in words
    assert (await relative.status()).pending == 0


async def test_a_clash_with_the_keepers_own_change_waits_for_a_tick(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    keeper, relative, theirs, device, _ = await two_computers(driver, settings, tmp_path)
    who = someone_real(theirs.graph)
    who["nickname"] = "Tok Su"
    await relative.sync()
    await driver.execute_query(
        "MATCH (p:Person {id: $id}) SET p.nickname = 'Pak Long'",
        id=who["id"],
        database_=settings.neo4j_database,
    )
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    [change] = (await keeper.review(device, waiting.proposal, ReviewChanges())).changes
    assert change.clash
    assert not change.ticked  # the keeper's stays unless ticked


async def test_a_trusted_computers_changes_come_in_unless_they_take_something_out(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    keeper, relative, theirs, _, _ = await two_computers(driver, settings, tmp_path, role="trusted")
    who = someone_real(theirs.graph)
    who["nickname"] = "Tok Su"
    await relative.sync()
    assert (await keeper.status()).came_in is None
    await keeper.sync()  # in by itself
    assert (await keeper.status()).changes == []
    assert (await keeper.status()).came_in is not None  # the page reads the family again
    people = {p["id"]: p for p in await keepers_family(driver, settings)}
    assert people[who["id"]]["nickname"] == "Tok Su"
    await relative.sync()
    assert (await relative.status()).pending == 0

    gone = next(
        p for p in theirs.graph["people"] if not p.get("placeholder") and p["id"] != who["id"]
    )
    theirs.graph["people"].remove(gone)
    theirs.graph["links"] = [
        link for link in theirs.graph["links"] if gone["id"] not in (link["source"], link["target"])
    ]
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes  # taking someone out waits for the keeper
    assert waiting.role == "trusted"


async def test_a_trusted_computers_story_left_as_zeroes_never_takes_the_place_of_the_keepers(
    driver: AsyncDriver, settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As a power cut can leave one, sent by an earlier version, which puts none back: it came
    in by itself, over the story the keeper had, and so on everyone's."""
    monkeypatch.setattr(familyfolder, "lost_files", lambda *_: [])
    keeper, relative, theirs, device, ctx = await two_computers(
        driver, settings, tmp_path, role="trusted"
    )
    who = someone_real(theirs.graph)["id"]
    story = ctx.data_dir / "people" / who / "biography.md"
    story.parent.mkdir(parents=True, exist_ok=True)
    story.write_text("# Her life\n\nA made-up story.\n", encoding="utf-8")
    await keeper.sync()
    await relative.sync()
    there = theirs.data_dir / "people" / who / "biography.md"
    there.write_bytes(bytes(there.stat().st_size))
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    [change] = (await keeper.review(device, waiting.proposal, ReviewChanges())).changes
    assert (change.kind, change.detail, change.ticked) == ("story", "taken out", False)
    assert story.read_text(encoding="utf-8").startswith("# Her life")


async def test_a_lost_database_is_told_from_one_a_backup_was_restored_into(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    """The keeper's database gone and made anew: the family comes back from the family folder.
    Unless a backup has been restored into it since: that's the family someone chose."""
    keeper, relative, theirs, _, ctx = await two_computers(driver, settings, tmp_path)
    family = await export_graph(driver, settings.neo4j_database)
    chosen = await create_backup(driver, settings.neo4j_database, ctx.data_dir, ctx.backups)

    async def lost() -> FamilyFolder:
        assert keeper.setup is not None
        keeper.setup.in_step = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
        keeper._save_setup()
        await driver.execute_query("MATCH (n) DETACH DELETE n", database_=settings.neo4j_database)
        await apply_migrations(driver, settings.neo4j_database)
        assert not await keepers_family(driver, settings)
        assert keeper.mirror is not None
        drive = keeper.mirror.drive
        again = FamilyFolder(
            ctx,
            client=Client("made-up-client", "made-up-secret"),
            drive=lambda _: drive,
            history=History(),
        )
        again._signed_in(Client("made-up-client", "made-up-secret"), Tokens("r", KEEPER))
        again._make_mirror()
        return again

    again = await lost()
    await again.sync()
    assert "was brought back from the family folder" in (await again.status()).problem
    back = await export_graph(driver, settings.neo4j_database)
    assert back["people"] == family["people"]
    assert back["links"] == family["links"]
    await relative.sync()
    assert len(theirs.restores) == 1  # nothing went out

    keeper = again
    who = family["people"][0]
    await driver.execute_query(
        "MATCH (p:Person {id: $id}) SET p.nickname = 'since'",
        id=who["id"],
        database_=settings.neo4j_database,
    )
    await keeper.sync()
    again = await lost()
    await restore_archive(ctx, chosen.path)
    await again.sync()
    assert (await again.status()).problem == ""
    await relative.sync()
    people = {person["id"]: person for person in theirs.restores[-1]["graph"]["people"]}
    assert "nickname" not in people[who["id"]]  # as the backup has it


async def test_what_the_keeper_takes_out_goes_out_however_much_it_is(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    """Through the app itself: a story and a photo taken off, half the family moved to the Trash
    and the Trash emptied, the titles and pins cleared, an older, smaller backup restored, and
    at last everyone. None of it is taken for something this computer lost."""
    keeper, relative, theirs, _, ctx = await two_computers(driver, settings, tmp_path)
    picture = BytesIO()
    Image.new("RGB", (40, 40), "teal").save(picture, "PNG")
    who = UUID(someone_real(theirs.graph)["id"])
    folder = f"people/{who}/"

    async def out() -> dict[str, Any]:
        await keeper.sync()
        status = await keeper.status()
        assert (status.problem, status.trouble, status.through) == ("", "", True)
        await relative.sync()
        return theirs.restores[-1]

    async def with_files() -> None:
        await photos.upload_photo(ctx, who, picture.getvalue(), None)
        now = await biography.read_biography(ctx, who)
        await biography.save_biography(
            ctx, who, BiographyUpdate(story="A made-up story.", base_version=now.version)
        )
        came = (await out())["files"]
        assert folder + "biography.md" in came
        assert any(name.startswith(folder + "profile/original") for name in came)

    smaller = await create_backup(driver, settings.neo4j_database, ctx.data_dir, ctx.backups)
    write_pins(
        ctx.data_dir, MapPins(pins=[Pin(country="Malaysia", town="Kuala A", lat=3.1, lon=101.6)])
    )
    write_kinship_settings(ctx.data_dir, KinshipSettings(titles=["long", "ngah", "andak"]))
    await with_files()
    assert read_pins(theirs.data_dir).pins

    await photos.remove_photo(ctx, who)
    now = await biography.read_biography(ctx, who)
    await biography.save_biography(ctx, who, BiographyUpdate(story="", base_version=now.version))
    write_pins(ctx.data_dir, MapPins())
    write_kinship_settings(ctx.data_dir, KinshipSettings(titles=[]))
    came = (await out())["files"]
    assert folder + "biography.md" not in came
    assert not any(
        name.startswith(folder + "profile/") and "/previous/" not in name for name in came
    )
    assert read_pins(theirs.data_dir) == MapPins()
    assert read_kinship_settings(theirs.data_dir).titles == []

    # A backup from before there was any photo or story: that's how it is for everyone.
    await with_files()
    await exports.restore_backup(ctx, smaller.path.name)
    came = (await out())["files"]
    assert not any(name.startswith(folder) for name in came)
    assert not (ctx.data_dir / folder / "biography.md").exists()

    everyone = [p["id"] for p in await keepers_family(driver, settings)]
    for pid in everyone[: len(everyone) // 2]:
        with suppress(NotFoundError):  # an unknown parent went with their child
            await people.delete_person(ctx, UUID(pid))
    files.purge_trash(ctx.data_dir, days=0)
    left = {p["id"] for p in await keepers_family(driver, settings)}
    assert {p["id"] for p in (await out())["graph"]["people"]} == left
    for pid in left:
        with suppress(NotFoundError):
            await people.delete_person(ctx, UUID(pid))
    assert (await out())["graph"]["people"] == []


async def test_a_contributors_changes_on_their_way_never_come_in_by_themselves(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    """Sent as a contributor, and reaching the keeper after it became trusted, its changes
    wait for the keeper; so does what it sends next, which carries them too, until they're
    looked at. Then what it sends as trusted comes in by itself."""
    keeper, relative, theirs, device, _ = await two_computers(driver, settings, tmp_path)
    who = someone_real(theirs.graph)
    who["nickname"] = "Tok Su"
    await relative.sync()  # sent before the keeper's round had seen it
    await keeper.change_role(ChangeRole(device=device, role="trusted"))
    [waiting] = (await keeper.status()).changes
    assert waiting.role == "trusted"

    await relative.sync()  # it knows it's trusted now
    other = next(
        p for p in theirs.graph["people"] if not p.get("placeholder") and p["id"] != who["id"]
    )
    other["nickname"] = "Mak Su"
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    people = {p["id"]: p for p in await keepers_family(driver, settings)}
    assert people[who["id"]].get("nickname") != "Tok Su"
    assert people[other["id"]].get("nickname") != "Mak Su"

    await keeper.turn_down(device, TurnDown(proposal=waiting.proposal))
    await relative.sync()  # what was left out goes from here
    again = next(p for p in theirs.graph["people"] if p["id"] == other["id"])
    again["nickname"] = "Mak Su"
    await relative.sync()
    await keeper.sync()
    assert (await keeper.status()).changes == []
    people = {p["id"]: p for p in await keepers_family(driver, settings)}
    assert people[other["id"]]["nickname"] == "Mak Su"
    assert people[who["id"]].get("nickname") != "Tok Su"


def sources_of(keeper: FamilyFolder) -> dict[int, str | None]:
    """Each change set in the keeper's record: the relative's computer it came from, if any."""
    computer = keeper.computer
    assert isinstance(computer, Keeper)
    found: dict[int, str | None] = {}
    for path in (keeper.local / "record").glob("*.chg"):
        blob = path.read_bytes()
        seq = int(path.name.split("-")[0])
        _, epoch, _ = peek(blob)
        opened = unseal(blob, f"record/{seq}", Kind.RECORD, {computer.keeper}, computer.keys[epoch])
        change = RecordChange.model_validate_json(opened.payload)
        found[seq] = change.source.device if change.source else None
    return found


async def test_the_keepers_own_changes_go_out_first_and_as_the_keepers(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    """Bringing in a relative's changes publishes them as theirs, in a change set of their
    own: what the keeper changed meanwhile goes out first, as the keeper's (0.3.1)."""
    keeper, relative, theirs, device, _ = await two_computers(driver, settings, tmp_path)
    who = someone_real(theirs.graph)
    who["nickname"] = "Tok Su"
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    other = next(
        p
        for p in sorted(theirs.graph["people"], key=lambda p: p["id"])
        if not p.get("placeholder") and p["id"] != who["id"]
    )
    await driver.execute_query(
        "MATCH (p:Person {id: $id}) SET p.occupation = 'Teacher'",
        id=other["id"],
        database_=settings.neo4j_database,
    )  # the keeper's own, not published yet
    await keeper.bring_in(device, BringIn(proposal=waiting.proposal))
    assert isinstance(keeper.computer, Keeper)
    changed = keeper.computer.changed
    mine, brought = changed[f"person/{other['id']}"], changed[f"person/{who['id']}"]
    assert mine < brought
    sources = sources_of(keeper)
    assert (sources[mine], sources[brought]) == (None, device)


async def test_a_trusted_computers_change_never_takes_the_place_of_the_keepers_unasked(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    keeper, relative, theirs, device, ctx = await two_computers(
        driver, settings, tmp_path, "trusted"
    )
    people = [p for p in await keepers_family(driver, settings) if not p.get("placeholder")]
    who = str(someone_real({"people": people})["id"])

    async def here(detail: str) -> object:
        found = await keepers_family(driver, settings)
        return next(p for p in found if p["id"] == who).get(detail)

    # Both change the same detail; the keeper's reaches the relative's computer, which lays
    # its own over it and sends it.
    theirs_now = next(p for p in theirs.graph["people"] if p["id"] == who)
    theirs_now["nickname"] = "Tok Su"
    await driver.execute_query(
        "MATCH (p:Person {id: $id}) SET p.nickname = 'Pak Long'",
        id=who,
        database_=settings.neo4j_database,
    )
    story = ctx.data_dir / "people" / who / "biography.md"
    story.parent.mkdir(parents=True, exist_ok=True)
    story.write_bytes(b"The keeper's words.\n")
    written = theirs.data_dir / "people" / who / "biography.md"
    written.parent.mkdir(parents=True, exist_ok=True)
    written.write_bytes(b"The relative's words.\n")
    await keeper.sync()
    for _ in range(3):
        await relative.sync()
        await keeper.sync()
    assert await here("nickname") == "Pak Long"
    assert story.read_text(encoding="utf-8") == "The keeper's words.\n"
    [waiting] = (await keeper.status()).changes
    review = await keeper.review(device, waiting.proposal, ReviewChanges())
    assert {change.column for change in review.changes if change.clash} == {
        "Nickname",
        "Life story",
    }
    assert not any(change.ticked for change in review.changes)

    # Another change sent since doesn't let the first one in with it, nor does something else of
    # the keeper's that arrives meanwhile.
    other = next(p for p in people if p["id"] != who)
    await driver.execute_query(
        "MATCH (p:Person {id: $id}) SET p.nickname = 'Mak Ngah'",
        id=other["id"],
        database_=settings.neo4j_database,
    )
    await keeper.sync()
    next(p for p in theirs.graph["people"] if p["id"] == who)["occupation"] = "Tailor"
    for _ in range(2):
        await relative.sync()
        await keeper.sync()
    assert "Mak Ngah" in {p.get("nickname") for p in theirs.graph["people"]}
    assert await here("nickname") == "Pak Long"
    [waiting] = (await keeper.status()).changes

    # Once the keeper has decided, the next change comes in by itself again.
    changes = (await keeper.review(device, waiting.proposal, ReviewChanges())).changes
    kept = [change.id for change in changes if change.column in ("Nickname", "Occupation")]
    await keeper.bring_in(device, BringIn(proposal=waiting.proposal, chosen=kept))
    assert await here("nickname") == "Tok Su"
    await relative.sync()
    next(p for p in theirs.graph["people"] if p["id"] == who)["nickname"] = "Tok Su Man"
    await relative.sync()
    await keeper.sync()
    assert (await keeper.status()).changes == []
    assert await here("nickname") == "Tok Su Man"


async def test_what_was_written_about_someone_taken_out_since_is_said(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    keeper, relative, theirs, _device, ctx = await two_computers(
        driver, settings, tmp_path, "trusted"
    )
    first, second, third = sorted(
        (p for p in theirs.graph["people"] if not p.get("placeholder")), key=lambda p: p["id"]
    )[:3]
    first["nickname"] = "Tok Su"
    await relative.sync()  # sent before the keeper takes them out: the keeper's answer says so
    await people.delete_person(ctx, UUID(str(first["id"])))
    await keeper.sync()
    await relative.sync()
    [answer] = (await relative.status()).answers
    assert first["full_name"] in " ".join(answer.left_out)
    relative.answers_seen()

    # A story alone, with their details as they were, is said too.
    story = theirs.data_dir / "people" / third["id"] / "biography.md"
    story.parent.mkdir(parents=True, exist_ok=True)
    story.write_bytes(b"Tok's words.\n")
    await relative.sync()
    await people.delete_person(ctx, UUID(str(third["id"])))
    await keeper.sync()
    await relative.sync()
    [answer] = (await relative.status()).answers
    assert third["full_name"] in " ".join(answer.left_out)

    # Written after, and never sent: said here, and what was written is in a backup.
    mine = next(p for p in theirs.graph["people"] if p["id"] == second["id"])
    mine["nickname"] = "Tok Ngah"
    await people.delete_person(ctx, UUID(str(second["id"])))
    await keeper.sync()
    await relative.sync()
    said = f"Your keeper has taken out {second['full_name']}, so what you changed about them"
    assert said in (await relative.status()).problem
    assert theirs.restores[-1]["backup_first"]


async def test_what_the_keeper_changes_as_a_relatives_changes_come_in_is_kept(
    driver: AsyncDriver, settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A backup is made between comparing what they sent with the tree and bringing it in: with
    many photos, long enough for the keeper to change the same detail or link."""
    keeper, relative, theirs, _, _ = await two_computers(driver, settings, tmp_path, "trusted")
    who = str(someone_real(theirs.graph)["id"])
    theirs_now = next(p for p in theirs.graph["people"] if p["id"] == who)
    theirs_now |= {"nickname": "Tok Su", "occupation": "Tailor"}
    marriage = next(link for link in theirs.graph["links"] if link["type"] == "SPOUSE_OF")
    marriage["properties"]["status"] = "widowed"
    await relative.sync()

    make_export = exports.make_export

    async def slow_backup(*args: Any, **options: Any) -> Any:
        made = await make_export(*args, **options)
        await driver.execute_query(
            "MATCH (p:Person {id: $id}) SET p.nickname = 'Pak Long' WITH p "
            "MATCH ()-[r:SPOUSE_OF {id: $link}]->() SET r.status = 'divorced'",
            id=who,
            link=marriage["properties"]["id"],
            database_=settings.neo4j_database,
        )
        return made

    monkeypatch.setattr(exports, "make_export", slow_backup)
    await keeper.sync()  # in by itself
    graph = await export_graph(driver, settings.neo4j_database)
    person = next(p for p in graph["people"] if p["id"] == who)
    assert (person["nickname"], person["occupation"]) == ("Pak Long", "Tailor")
    link = next(r for r in graph["links"] if r["properties"]["id"] == marriage["properties"]["id"])
    assert link["properties"]["status"] == "divorced"
    await relative.sync()
    [answer] = (await relative.status()).answers  # and they hear why
    assert len(answer.left_out) == 2
    assert all("changed in the app since" in line for line in answer.left_out)


async def test_a_round_reads_the_family_only_once_something_was_saved(
    driver: AsyncDriver,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The keeper's rounds, one a minute: the family is read whole only when something was
    saved in the database since, by whatever; and files are looked at each time, as people
    write stories in other programs. Read again all the same after a round that failed, and
    every so often."""
    keeper, relative, theirs, _device, ctx = await two_computers(
        driver, settings, tmp_path, "trusted"
    )
    read, going = 0, keeper._graph

    async def counted() -> dict[str, Any]:
        nonlocal read
        read += 1
        return await going()

    monkeypatch.setattr(keeper, "_graph", counted)

    async def reads() -> int:
        nonlocal read
        read = 0
        await keeper.sync()
        await relative.sync()
        return read

    await reads()
    assert [await reads() for _ in range(3)] == [0, 0, 0]

    # Written in another program: a story, then the same story again.
    someone = someone_real({"people": await keepers_family(driver, settings)})["id"]
    story = ctx.data_dir / "people" / someone / "biography.md"
    story.parent.mkdir(parents=True, exist_ok=True)
    for words in (b"Written in Notepad.\n", b"And again, in Obsidian.\n"):
        story.write_bytes(words)
        assert await reads() == 0
        there = theirs.data_dir / "people" / someone / "biography.md"
        assert there.read_bytes() == words

    # Saved by something else, straight in the database: read, sent, and then not read again.
    await driver.execute_query(
        "MATCH (p:Person {id: $id}) SET p.nickname = 'Tok Su'",
        id=someone,
        database_=settings.neo4j_database,
    )
    assert await reads() == 1
    assert next(p for p in theirs.graph["people"] if p["id"] == someone)["nickname"] == "Tok Su"
    assert await reads() == 0

    # A trusted relative's change comes in by itself, and what came in is read.
    next(p for p in theirs.graph["people"] if p["id"] == someone)["occupation"] = "Teacher"
    await relative.sync()
    assert await reads() >= 1
    here = next(p for p in await keepers_family(driver, settings) if p["id"] == someone)
    assert here["occupation"] == "Teacher"
    await reads()
    assert await reads() == 0

    # After a round that failed, and at least every ROUNDS_ALIKE rounds.
    with monkeypatch.context() as patched:
        patched.setattr(keeper.mirror, "push", fails)
        assert await reads() == 0
    assert keeper.trouble
    assert await reads() == 1
    assert not keeper.trouble
    assert sum([await reads() for _ in range(ROUNDS_ALIKE)]) == 1


def fails() -> int:
    raise OSError("made up")


async def test_a_relative_reads_what_wasnt_taken_as_they_had_it(
    driver: AsyncDriver, settings: Settings, tmp_path: Path
) -> None:
    """Someone they took out, who is back, is never said as if gone. What they had written isn't
    said: every relative's computer can open the answer."""
    keeper, relative, theirs, device, _ = await two_computers(driver, settings, tmp_path)
    people = [p for p in theirs.graph["people"] if not p.get("placeholder")]
    told = people[0]
    told |= {"nickname": "Tok Su", "occupation": None}
    new = {**people[2], "id": str(uuid4()), "full_name": "Aina binti Contoh"}
    new |= {"occupation": "Tailor in Muar", "nickname": None}
    theirs.graph["people"].append(new)
    gone = people[1]
    theirs.graph["people"].remove(gone)
    theirs.graph["links"] = [
        link for link in theirs.graph["links"] if gone["id"] not in (link["source"], link["target"])
    ]
    await relative.sync()
    await keeper.sync()
    [waiting] = (await keeper.status()).changes
    await keeper.turn_down(device, TurnDown(proposal=waiting.proposal))
    await relative.sync()
    [answer] = (await relative.status()).answers
    assert f"{told['full_name']}: Nickname" in answer.left_out
    assert "Tok Su" not in answer.model_dump_json()
    assert "Aina binti Contoh: someone new" in answer.left_out
    assert "Muar" not in answer.model_dump_json()
    assert f"{gone['full_name']}: taken out" in answer.left_out
