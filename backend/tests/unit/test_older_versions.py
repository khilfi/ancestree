"""Computers of one family on different versions: they update on different days, and some stay on
an earlier one for weeks. What an earlier version's computer writes, as it writes it, read by
this one. Names are the fictional family's."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from ancestree.domain.biography import lines_ended
from ancestree.domain.familyfolder import Admit
from ancestree.exchange.locked import key_for, unlock
from ancestree.exchange.restore import check_archive
from ancestree.familyfolder import entries as entries_module
from ancestree.familyfolder import protect
from ancestree.familyfolder.computers import Keeper, Member
from ancestree.familyfolder.invitations import Invitation
from ancestree.familyfolder.models import Put
from ancestree.familyfolder.seals import (
    Kind,
    file_name,
    join_code,
    open_for,
    recovery_key,
    unseal,
)
from ancestree.services.familyfolder import FamilyFolder
from tests.fake_drive import Cloud
from tests.unit.test_familyfolder_service import (
    HASSAN,
    KEEPER,
    SITI,
    Family,
    computer,
    two_computers,
)

pytestmark = pytest.mark.anyio


async def _let_in(keeper: FamilyFolder, relative: FamilyFolder, role: str) -> None:
    await keeper.sync()
    [asking] = (await keeper.status()).asking
    await keeper.admit(Admit(device=asking.device, role=role))  # type: ignore[arg-type]
    await relative.sync()


async def _published_half_written(keeper: FamilyFolder) -> None:
    """What the keeper's computer of an earlier version publishes when a save was cut short in its
    folder: the half-written files too, as if they were the family's."""
    assert isinstance(keeper.computer, Keeper)
    assert keeper.mirror is not None
    half = b"# Has"
    said = {
        "size": len(half),
        "sha256": hashlib.sha256(half).hexdigest(),
        "blob": keeper.computer.put_file(half),
    }
    folder = f"file/people/{HASSAN}"
    names = (".biography.md.k3x9.tmp", "profile/.display.webp.p0q2.tmp")
    keeper.computer.publish([Put(id=f"{folder}/{name}", data=said) for name in names])
    await asyncio.to_thread(keeper.mirror.push)


@pytest.mark.parametrize("role", ["trusted", "contributor"])
async def test_half_a_file_an_earlier_keeper_sent_is_no_change_of_this_computers(
    tmp_path: Path, role: str
) -> None:
    """It isn't kept here, and that's nothing to tell the keeper: they'd be asked to take
    something out that nobody touched, by every relative, at every round."""
    keeper, _, relative, theirs, _ = await two_computers(tmp_path, Cloud())
    await _let_in(keeper, relative, role)
    await _published_half_written(keeper)
    assert isinstance(relative.computer, Member)
    for _ in range(2):
        await relative.sync()
        assert ((await relative.status()).pending, relative.computer.sent) == (0, 0)

    # The same on a computer that took them in before it was updated, and has cleared them since.
    received = relative.dir / "received.json"
    received.write_text(json.dumps(relative.computer.state["people"]), encoding="utf-8")
    await relative.sync()
    assert ((await relative.status()).pending, relative.computer.sent) == (0, 0)

    siti = next(person for person in theirs.graph["people"] if person["id"] == SITI)
    siti["nickname"] = "Ti"  # what it does change goes, alone
    await relative.sync()
    assert ((await relative.status()).pending, relative.computer.sent) == (1, 1)


STORY = "# Hassan\r\n\r\nDia lahir di Ipoh, café “Contoh”.\r\n"


@pytest.mark.parametrize("encoding", ["utf-16", "cp1252", "utf-8-sig", "utf-8"])
async def test_a_story_another_program_saved_reaches_an_earlier_version_as_it_reads_them(
    tmp_path: Path, encoding: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An earlier version reads UTF-8 alone: given another, everything that computer had to send
    stopped, with nothing said. The keeper's own file stays as they saved it."""
    cloud = Cloud()
    keeper, ours, relative, theirs, _ = await two_computers(tmp_path, cloud)
    story = ours.data_dir / "people" / HASSAN / "biography.md"
    story.parent.mkdir(parents=True)
    story.write_bytes(STORY.encode(encoding))
    # First as an earlier version's keeper published it: just as it was saved.
    monkeypatch.setattr(entries_module, "in_utf8", lambda data: data, raising=False)
    await _let_in(keeper, relative, "contributor")
    there = theirs.data_dir / "people" / HASSAN / "biography.md"
    assert there.read_bytes() == story.read_bytes()
    assert (await relative.status()).pending == 0  # as it arrived: no change of this computer's
    monkeypatch.undo()

    updated = Family(ours.data_dir, ours.graph)
    keeper = computer(tmp_path, cloud, KEEPER, updated)  # started again, on this version
    keeper._make_mirror()
    await keeper.sync()
    await relative.sync()
    assert lines_ended(there.read_bytes().decode("utf-8-sig")) == lines_ended(STORY)
    assert story.read_bytes() == STORY.encode(encoding)
    assert isinstance(keeper.computer, Keeper)
    published = keeper.computer.applied
    for _ in range(2):
        await keeper.sync()
        await relative.sync()
    assert (keeper.computer.applied, (await relative.status()).pending) == (published, 0)


# --- What 0.9.3 wrote, byte for byte: made with it, from made-up keys --------------------------

KEEPERS_KEY = Ed25519PrivateKey.from_private_bytes(b"k" * 32).public_key().public_bytes_raw()
SEALED = (
    "QVRGMQEAAAADgyClGXfYw4yopJJ8Zw31gh5El2GUXhXp77JqFQnSMOoC+Jd3l6ryL6YMBKz0aVMyoO5QXyFcCemx"
    "K9/RvS+7hi17/b7HYcmuftm66ewLgziewt7AInYZ0vted+JAcnRtFSXtqjlYZSR5Z6FNHko3Ak+we2GMVB+X/IGM"
    "R2cNkB/H7fjUTioaAx4gDw=="
)
LOCKED_FOR_ONE = (
    "uMwDx+vXpPXOlR4gZjzcoDQx2P61g85NG7y8YdrjlRs5uTZ1O9h77PB+2jazRce+1PbOUTwVpvdzjr1Og/WPfeRP"
    "NBMid1URRa7/"
)
INVITATION = (
    "ATI1-eyJjbGllbnQiOiIxMjM0NTY3ODkwMTItYTFiMmMzZDRlNWY2ZzdoOGk5ajAuYXBwcy5nb29nbGV1c2VyY29"
    "udGVudC5jb20iLCJmYW1pbHkiOiIzZjljMGExYjJjM2Q0ZTVmIiwicHJvamVjdCI6ImtlbHVhcmdhLWNvbnRvaCI"
    "sInNlY3JldCI6Im1hZGUtdXAtc2VjcmV0Iiwic2lnIjoiSHZ5N3VVanUzT1Q5RVNHb0xrZHJoN1hqY3dOVG96UmJ"
    "leU5jOERsNkpUZzROMHk2SU5zdXlIU2NHWFQ4VUU1cG8xckNhbTUyc1AwNjRmS3BOSkJTRGcifQ-967a28"
)
LOCKED_BACKUP = (
    "QW5jZXNUcmVlIGxvY2tlZCBiYWNrdXAgMQp7ImtkZiI6InBia2RmMi1zaGEyNTYiLCJyb3VuZHMiOjEwMDAwMCwi"
    "c2FsdCI6ImMzTnpjM056YzNOemMzTnpjM056Y3c9PSIsIm5vbmNlIjoiT2NMbzlGNnhCTUk9IiwicGllY2UiOjIw"
    "LCJjaGVjayI6IkJKc0hISkUyaGdsSndTenBPTVVwOWc9PSJ9CpYgrOqpnWI3y7tCotODLWndiPc0AVBLtQ9t02Gf"
    "RYuLT8D/UG/xYib7aZlgLF+2dfVaTvV7oCY8G3lB59SpLvr7WPPX1UFdYKlMfsycHXnrnZCEIjr7aUMtcasu"
)


def test_a_file_an_earlier_version_sealed_opens() -> None:
    """Changed together, writing and reading would still agree on this computer, and with no
    other of the family's."""
    opened = unseal(base64.b64decode(SEALED), "record/7", Kind.RECORD, {KEEPERS_KEY}, key=b"f" * 32)
    assert (opened.epoch, opened.payload) == (3, b"Keluarga Contoh")
    device = X25519PrivateKey.from_private_bytes(b"t" * 32)
    assert open_for(device, base64.b64decode(LOCKED_FOR_ONE), b"member 1a2b") == b"Keluarga Contoh"
    assert [kind.name for kind in sorted(Kind)] == [
        *("RECORD", "SNAPSHOT", "PROPOSAL", "MEMBER", "JOIN", "NOTE", "FILE", "RECOVERY"),
        *("OFFER", "ABOUT", "TOOK", "HELPING", "INSTRUCTION"),
    ]


def test_the_codes_and_names_are_an_earlier_versions() -> None:
    """The code both screens show as a computer joins, what a recovery code on paper opens, and
    a photo's name in the folder."""
    assert join_code(b"k" * 32, b"s" * 32, b"d" * 32) == "4C3T-H2JE"
    assert recovery_key("abcd efgh", "3f9c0a1b2c3d4e5f").hex() == (
        "f3fbe46ea905133b53c7ba2bdfa2f60dcac240f3724d36aba597e6fb00b0283a"
    )
    assert file_name(b"n" * 32, b"a photo") == "51b4b00a205678ecadcb2e8c916b445a"


def test_an_invitation_an_earlier_version_made_still_reads() -> None:
    invitation = Invitation.read(INVITATION)
    assert (invitation.client.client_secret, invitation.family) == (
        "made-up-secret",
        "3f9c0a1b2c3d4e5f",
    )
    assert invitation.signed_by(KEEPERS_KEY)


def test_a_backup_an_earlier_version_locked_opens(tmp_path: Path) -> None:
    kept = tmp_path / "backup.zip.locked"
    kept.write_bytes(base64.b64decode(LOCKED_BACKUP))
    opened = unlock(kept, tmp_path / "backup.zip", key_for(kept, "a made-up password"))
    assert opened.read_bytes() == b"The family's backup, whole, in three pieces."


def test_what_this_computer_keeps_is_locked_as_an_earlier_version_locked_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its keys and its Google sign-in, which only this computer opens: locked otherwise, an
    update would leave every computer out of its family's folder."""
    assert protect._PROTECTED == b"AncesTree protected 1\n"
    assert protect._ENTROPY == b"AncesTree family folder"
    if sys.platform == "win32":
        kept = protect.protect(b"a made-up key")
        monkeypatch.setattr(protect, "_ENTROPY", b"another program's")
        with pytest.raises(protect.ProtectError):
            protect.unprotect(kept)


def test_a_backup_an_earlier_version_made_can_be_restored(tmp_path: Path) -> None:
    graph = {
        "schema_version": 3,
        "people": [{"id": SITI, "full_name": "Siti binti Hassan"}],
        "links": [],
        "relationship_kinds": [
            {
                "key": "biological",
                "label": "Biological",
                "builtin": True,
                "blood": True,
                "active": True,
                "in_layout": True,
                "sort_order": 1,
                "parent_label": "parent",
                "child_label": "child",
            }
        ],
    }
    held = {
        "graph.json": json.dumps(graph),
        f"people/{SITI}/biography.md": "Her story.",
        "settings/app.json": "{}",
        "trash/2026-10-01T10-00-00-000001/tombstone.json": "{}",
    }
    manifest = {
        "format": 1,
        "app_version": "0.9.3",
        "schema_version": 3,
        "created_at": "2026-12-01T20:00:00+08:00",
        "counts": {"people": 1, "unknown_parents": 0, "links": 0, "files": 3},
        "sha256": {name: hashlib.sha256(text.encode()).hexdigest() for name, text in held.items()},
        "family": {"id": "3f9c0a1b2c3d4e5f", "name": "Keluarga Contoh"},
    }
    path = tmp_path / "ancestree-backup-2026-12-01T20-00-00.zip"
    with ZipFile(path, "w") as archive:
        for name, text in (held | {"manifest.json": json.dumps(manifest)}).items():
            archive.writestr(name, text)

    found = check_archive(path)
    assert (found.people, found.files, found.family_name) == (1, 3, "Keluarga Contoh")
