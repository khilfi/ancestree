"""The family folder over HTTP: its status, and a relative's computer keeping the family
as the keeper sends it, with only its own choices open to change."""

import asyncio
import json
from pathlib import Path
from typing import Any, Literal

import httpx
import pytest
from starlette.requests import Request

from ancestree.config import Settings
from ancestree.exchange.backup import create_backup
from ancestree.exchange.restore import ChangedMeanwhileError
from ancestree.familyfolder.computers import Member
from ancestree.familyfolder.google import CERTIFICATE, CertificateError, Client, OfflineError
from ancestree.familyfolder.invitations import Invitation
from ancestree.main import _changes_family, _keepers_own, create_app
from ancestree.services.familyfolder import Setup
from tests.integration.conftest import create_person

ARRIVED = "2026-12-29T20:00:00+00:00"  # when a relative's computer first received the family

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture(autouse=True)
def no_google_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """None named while developing: the family has its own, or none (0.4.0), and the tests
    never reach Google."""
    monkeypatch.delenv("ANCESTREE_GOOGLE_CLIENT", raising=False)


def app_folder(client: httpx.AsyncClient) -> Any:
    transport: Any = client._transport
    return transport.app.state.family_folder


async def test_a_trouble_that_reaches_the_api_unsaid_is_still_a_sentence(
    client: httpx.AsyncClient,
) -> None:
    """Should one escape every plain sentence, the API says it (0.3.1); and a certificate this
    computer couldn't check as itself, never "check the internet" (0.8.6, D89)."""
    transport: Any = client._transport

    async def unchecked() -> None:
        raise CertificateError(CERTIFICATE)

    async def offline() -> None:
        raise OfflineError("Google Drive can't be reached just now")

    transport.app.add_api_route("/api/test-unchecked", unchecked)
    transport.app.add_api_route("/api/test-offline", offline)
    answer = await client.get("/api/test-unchecked")
    assert answer.status_code == 409
    assert answer.json()["detail"] == {"code": "certificate", "message": CERTIFICATE}
    answer = await client.get("/api/test-offline")
    assert answer.json()["detail"]["code"] == "offline"


async def test_a_new_computer_takes_part_in_no_family_folder(client: httpx.AsyncClient) -> None:
    body = (await client.get("/api/family-folder")).json()
    assert body["setup"] is None
    assert body["email"] is None
    assert body["available"] is False
    refused = await client.post("/api/family-folder/sign-in")
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "no_google_client"
    start = await client.post(
        "/api/family-folder/start", json={"family": "Keluarga Contoh", "computer": "PC"}
    )
    assert start.json()["detail"]["code"] == "signed_out"
    leave = await client.post("/api/family-folder/leave")
    assert (leave.status_code, leave.json()["detail"]["code"]) == (409, "no_family_folder")
    code = await client.post("/api/family-folder/new-recovery-code")
    assert (code.status_code, code.json()["detail"]["code"]) == (409, "signed_out")
    assert body["may_leave"] is False


CLIENT_FILE = json.dumps(
    {
        "installed": {
            "client_id": "123456789012-ourclient.apps.googleusercontent.com",
            "project_id": "keluarga-contoh",
            "client_secret": "made-up-secret",
        }
    }
)


async def test_the_familys_own_project_and_an_invitation(client: httpx.AsyncClient) -> None:
    """A family's Google project, from its client's file, or a keeper's invitation (0.4.0)."""
    refused = await client.post("/api/family-folder/project", json={"client": "{}"})
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "not_a_client_file")
    body = (await client.post("/api/family-folder/project", json={"client": CLIENT_FILE})).json()
    assert (body["available"], body["project"], body["project_invited"]) == (
        True,
        "keluarga-contoh",
        False,
    )
    asked = await client.get("/api/family-folder/invitation")
    assert (asked.status_code, asked.json()["detail"]["code"]) == (409, "not_the_keeper")

    pasted = await client.post("/api/family-folder/invitation", json={"invitation": "Hello"})
    assert (pasted.status_code, pasted.json()["detail"]["code"]) == (409, "not_an_invitation")
    invitation = Invitation(
        Client("987654321098-theirs.apps.googleusercontent.com", "s", "keluarga-lain"),
        "3f9c0a1b2c3d4e5f",
    )
    body = (
        await client.post("/api/family-folder/invitation", json={"invitation": invitation.text()})
    ).json()
    assert (body["project"], body["project_invited"], body["invited"]) == (
        "keluarga-lain",
        True,
        True,
    )
    join = await client.post("/api/family-folder/join", json={"computer": "Mak Long's laptop"})
    assert (join.status_code, join.json()["detail"]["code"]) == (409, "signed_out")


async def test_a_relatives_computer_changes_only_its_own_choices(
    client: httpx.AsyncClient,
) -> None:
    ali = await create_person(client, "Ali bin Hassan")
    app_folder(client).setup = Setup(
        "member", "folder-id", "Keluarga Contoh", "PC", "x@example.com"
    )

    refused = [
        await client.post("/api/persons", json={"full_name": "Someone new"}),
        await client.patch(f"/api/persons/{ali['id']}", json={"nickname": "Li"}),
        await client.post("/api/history/undo"),
        await client.put("/api/places/pins", json={"pins": []}),
        await client.post("/api/relationship-kinds", json={"label": "Guardian"}),
        await client.post("/api/backups/ancestree-backup-x.zip/restore"),
    ]
    assert [r.status_code for r in refused] == [409] * len(refused)
    assert {r.json()["detail"]["code"] for r in refused} == {"kept_by_the_keeper"}

    allowed = [
        await client.get("/api/persons"),
        await client.put("/api/family/me", json={"person": ali["id"]}),
        await client.get(f"/api/persons/{ali['id']}"),
    ]
    assert [r.status_code for r in allowed] == [200, 200, 200]
    preview = await client.post("/api/imports/preview")
    assert preview.status_code != 409  # a preview changes nothing

    app_folder(client).setup = None  # the keeper's, or no family folder: everything opens
    assert (await client.post("/api/persons", json={"full_name": "Someone new"})).status_code == 201


async def test_a_keepers_computer_changes_nothing_while_its_offer_stands(
    client: httpx.AsyncClient,
) -> None:
    """Offered to another computer, the family can't be changed here: it would reach no
    one, as this computer publishes nothing until the offer's answered or withdrawn."""
    ali = await create_person(client, "Ali bin Hassan")
    offer = {
        "id": "0a1b2c3d4e5f6071",
        "to": "0123456789abcdef",
        "after": "trusted",
        "made": "2026-10-10T09:00:00+00:00",
    }
    app_folder(client).setup = Setup(
        "keeper", "folder-id", "Keluarga Contoh", "PC", "x@example.com", offer=offer
    )

    refused = [
        await client.post("/api/persons", json={"full_name": "Someone new"}),
        await client.patch(f"/api/persons/{ali['id']}", json={"nickname": "Li"}),
        await client.post("/api/history/undo"),
        await client.put("/api/places/pins", json={"pins": []}),
        await client.post("/api/relationship-kinds", json={"label": "Guardian"}),
        await client.post("/api/backups/ancestree-backup-x.zip/restore"),
        await client.put("/api/kinship/settings", json={"titles": ["long", "ngah"]}),
    ]
    assert [r.status_code for r in refused] == [409] * len(refused)
    assert {r.json()["detail"]["code"] for r in refused} == {"offered"}
    assert refused[0].json()["detail"]["message"] == (
        "The family is offered to another computer: nothing is kept here until they answer, "
        "or you withdraw the offer."
    )
    allowed = [
        await client.get("/api/persons"),
        await client.put("/api/family/me", json={"person": ali["id"]}),
        await client.put("/api/kinship/settings", json={"language": "ms"}),
    ]
    assert [r.status_code for r in allowed] == [200, 200, 200]


async def test_a_relatives_computer_that_sends_changes_makes_them_here(
    client: httpx.AsyncClient, tmp_path: Path
) -> None:
    """People, links, Undo and the Trash change here and wait for the keeper; the
    family's own settings, imports and restoring a backup stay the keeper's."""
    ali = await create_person(client, "Ali bin Hassan")
    folder = app_folder(client)
    folder.setup = Setup(
        "member", "folder-id", "Keluarga Contoh", "PC", "x@example.com", received=ARRIVED
    )
    member = Member(tmp_path / "folder", tmp_path / "computer")
    member.role = "contributor"
    folder.computer = member

    allowed = [
        await client.post("/api/persons", json={"full_name": "Aminah binti Ali"}),
        await client.patch(f"/api/persons/{ali['id']}", json={"gender": "male"}),
        await client.post("/api/history/undo"),
    ]
    assert [r.status_code for r in allowed] == [201, 200, 200]
    refused = [
        await client.put("/api/places/pins", json={"pins": []}),
        await client.post("/api/relationship-kinds", json={"label": "Guardian"}),
        await client.post("/api/backups/ancestree-backup-x.zip/restore"),
        await client.post("/api/imports"),
    ]
    assert [r.status_code for r in refused] == [409] * len(refused)
    assert {r.json()["detail"]["code"] for r in refused} == {"kept_by_the_keeper"}
    assert {r.json()["detail"]["message"] for r in refused} == {
        "Only the family's keeper can do that: what they change arrives here from the "
        "family folder."
    }

    member.role = "viewer"  # a viewer's computer changes nothing
    viewer = await client.post("/api/persons", json={"full_name": "Someone new"})
    assert viewer.status_code == 409


async def test_a_viewers_computer_writes_its_own_words_and_nothing_else(
    client: httpx.AsyncClient, settings: Settings, tmp_path: Path
) -> None:
    """A viewer writes what it says about someone, as you chose it may, signed
    with its computer's name while it has no Me, for the keeper to review. Anyone else's words
    it can't change or take out, and the story itself stays the keeper's. A computer let go
    writes nothing."""
    hassan = await create_person(client, "Hassan bin Ismail")
    folder = app_folder(client)
    folder.setup = Setup(
        "member", "folder-id", "Keluarga Contoh", "Mak Long's laptop", "x@x.com", received=ARRIVED
    )
    member = Member(tmp_path / "folder", tmp_path / "computer")
    member.role = "viewer"
    folder.computer = member

    said = await client.post(f"/api/persons/{hassan['id']}/said", json={"text": "A kind man."})
    assert said.status_code == 201, said.text
    [words] = said.json()["said"]
    assert (words["writer"], words["device"], words["yours"]) == (
        "Mak Long's laptop",
        member.device,
        True,
    )
    changed = await client.put(
        f"/api/persons/{hassan['id']}/said/{words['id']}", json={"text": "The kindest man."}
    )
    assert changed.status_code == 200, changed.text

    # The keeper's words, as they arrived here: not this computer's to change or take out.
    path = settings.data_dir / "people" / hassan["id"] / "biography.md"
    keepers = "> He built the surau.\n\n— Zulkifli bin Hassan <!-- said 0a0b0c0d -->\n"
    text = path.read_text(encoding="utf-8").rstrip("\n")
    path.write_text(text + "\n\n" + keepers, encoding="utf-8")
    attempts = [
        await client.put(f"/api/persons/{hassan['id']}/said/0a0b0c0d", json={"text": "Not so."}),
        await client.delete(f"/api/persons/{hassan['id']}/said/0a0b0c0d"),
    ]
    assert [r.status_code for r in attempts] == [409, 409]
    assert {r.json()["detail"]["code"] for r in attempts} == {"not_yours"}
    assert "He built the surau." in path.read_text(encoding="utf-8")
    refused = [
        await client.put(
            f"/api/persons/{hassan['id']}/biography",
            json={"story": "Rewritten.", "sources": [], "base_version": "none"},
        ),
        await client.post(f"/api/persons/{hassan['id']}/media"),
    ]
    assert [r.status_code for r in refused] == [409, 409]
    assert {r.json()["detail"]["code"] for r in refused} == {"kept_by_the_keeper"}

    member.role = "removed"
    gone = await client.post(f"/api/persons/{hassan['id']}/said", json={"text": "Still here?"})
    assert gone.status_code == 409
    assert gone.json()["detail"]["code"] == "kept_by_the_keeper"


@pytest.mark.parametrize("role", ["trusted", "contributor", "viewer"])
async def test_nothing_changes_before_the_family_first_arrives(
    client: httpx.AsyncClient, tmp_path: Path, role: Literal["trusted", "contributor", "viewer"]
) -> None:
    """Its first arrival takes the place of what's here: someone added in those minutes went
    from the tree, into a backup, and never reached the keeper."""
    hassan = await create_person(client, "Hassan bin Ismail")
    folder = app_folder(client)
    folder.setup = Setup("member", "folder-id", "Keluarga Contoh", "PC", "x@example.com")
    member = Member(tmp_path / "folder", tmp_path / "computer")
    member.role = role
    folder.computer = member
    refused = [
        await client.post("/api/persons", json={"full_name": "Someone new"}),
        await client.post(f"/api/persons/{hassan['id']}/said", json={"text": "A kind man."}),
        await client.post("/api/imports/not-one/take-back"),
    ]
    assert [r.status_code for r in refused] == [409, 409, 409]
    assert {r.json()["detail"]["code"] for r in refused} == {"still_arriving"}

    folder.setup.received = ARRIVED
    said = await client.post(f"/api/persons/{hassan['id']}/said", json={"text": "A kind man."})
    assert said.status_code == 201, said.text


async def test_who_changed_someone_is_in_their_journal(client: httpx.AsyncClient) -> None:
    """With no family folder, this computer's changes are its own."""
    ali = await create_person(client, "Ali bin Hassan")
    await client.put(
        f"/api/persons/{ali['id']}", json={"full_name": "Ali bin Hassan", "nickname": "Li"}
    )
    lines = (await client.get(f"/api/persons/{ali['id']}/journal")).json()
    assert len(lines) == 2
    assert all(line["by"] == "" and line["from_computer"] is None for line in lines)
    await client.post("/api/history/undo")
    lines = (await client.get(f"/api/persons/{ali['id']}/journal")).json()
    assert lines[0]["what"].startswith("Undid: ")


async def test_the_familys_titles_are_the_keepers_and_the_language_each_computers(
    client: httpx.AsyncClient,
) -> None:
    """On a relative's computer, the Malay titles arrive from the keeper, as the family's;
    the kinship language is its own (0.3.1)."""
    app_folder(client).setup = Setup(
        "member", "folder-id", "Keluarga Contoh", "PC", "x@example.com"
    )
    now = (await client.get("/api/kinship/settings")).json()
    titles = await client.put(
        "/api/kinship/settings", json={**now, "titles": ["long", "ngah", "andak"]}
    )
    assert (titles.status_code, titles.json()["detail"]["code"]) == (409, "kept_by_the_keeper")
    language = await client.put("/api/kinship/settings", json={**now, "language": "ms"})
    assert (language.status_code, language.json()["language"]) == (200, "ms")

    app_folder(client).setup = None  # the keeper's, or no family folder: the titles are its own
    titles = await client.put(
        "/api/kinship/settings", json={**now, "titles": ["long", "ngah", "andak"]}
    )
    assert titles.status_code == 200


# What each computer has of its own, whoever keeps the family: everything else that can be
# written to is the family's.
THIS_COMPUTERS = (
    "/api/layout/",
    "/api/settings",
    "/api/kinship/settings",  # the titles in it are the keeper's: the service sees to that
    "/api/family/me",
    "/api/exports",
    "/api/downloads",
    "/api/backups",
    "/api/imports/preview",
    "/api/family-folder/",
    "/api/places/lookup",
    "/api/map/",
    "/api/sample/",
)


def test_every_address_that_writes_is_the_familys_or_this_computers_own() -> None:
    """One the app doesn't know as the family's could be changed on a computer that may only
    look, or while the family is offered to another."""
    familys: set[str] = set()
    keepers: set[str] = set()
    own: set[str] = set()
    for path, methods in create_app().openapi()["paths"].items():
        for method in methods.keys() - {"get"}:
            request = Request(
                {"type": "http", "method": method.upper(), "path": path, "headers": []}
            )
            (familys if _changes_family(request) else own).add(path)
            if _keepers_own(request):
                keepers.add(path)
    restores = {"/api/backups/{name}/restore"}
    assert own == {path for path in familys | own if path.startswith(THIS_COMPUTERS)} - restores
    assert keepers == restores | {
        "/api/imports",
        "/api/imports/{import_id}/take-back",
        "/api/places/pins",
        "/api/relationship-kinds",
        "/api/relationship-kinds/{key}",
    }


async def test_the_folder_hears_of_a_change_to_the_family_at_once(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[str] = []
    monkeypatch.setattr(app_folder(client), "nudge", lambda: told.append("nudged"))
    ali = await create_person(client, "Ali bin Hassan")
    assert told == ["nudged"]
    await client.post("/api/persons", json={"full_name": ""})  # refused
    await client.put("/api/family/me", json={"person": ali["id"]})
    await client.get("/api/persons")
    assert told == ["nudged"]


async def test_the_family_arriving_is_taken_in_as_a_restore_is(
    client: httpx.AsyncClient,
) -> None:
    """What's here is backed up first when it's asked for, nothing before can be undone, no
    change is under way, and nothing is taken in once something here has changed."""
    await create_person(client, "Hassan bin Ismail")
    ctx, take_in = app_folder(client).ctx, app_folder(client)._restore
    kept = (await create_backup(ctx.driver, ctx.database, ctx.data_dir, ctx.backups)).path
    await create_person(client, "Ali bin Hassan")

    async def names() -> set[str]:
        return {person["full_name"] for person in (await client.get("/api/graph")).json()["people"]}

    async def changed() -> bool:
        return False

    with pytest.raises(ChangedMeanwhileError):
        await take_in(kept, False, changed)
    assert await names() == {"Hassan bin Ismail", "Ali bin Hassan"}

    transport: Any = client._transport
    async with transport.app.state.history.lock:  # a change is being made
        arriving = asyncio.create_task(take_in(kept, True, None))
        await asyncio.wait([arriving], timeout=0.5)
        assert await names() == {"Hassan bin Ismail", "Ali bin Hassan"}
    restored = await arriving
    assert await names() == {"Hassan bin Ismail"}
    assert restored.backup
    assert (ctx.backups / restored.backup).is_file()
    assert (await client.get("/api/history")).json() == {"undo": None, "redo": None}
