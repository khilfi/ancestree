"""The family folder: computers kept in step through one shared folder.

`Drive` stands in for Google Drive: each computer has its own copy of the folder, and a
sync copies what's new, late, in any order, and sometimes half a file before the rest.
Names are the fictional family's.
"""

from __future__ import annotations

import base64
import json
import os
import random
import re
import shutil
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ancestree.familyfolder.computers import Computer, Keeper, Member, requested
from ancestree.familyfolder.models import (
    Delete,
    Helping,
    JoinRequest,
    MemberFile,
    Note,
    Put,
    Snapshot,
    TookOver,
)
from ancestree.familyfolder.protect import write_secret
from ancestree.familyfolder.seals import (
    HEADER,
    MAGIC,
    NO_NONCE,
    Kind,
    RefusedError,
    recovery_code,
    seal,
    seal_for,
    unseal,
)


class Drive:
    """Every computer's copy of one folder, and the service's own copy between them."""

    def __init__(self, root: Path, names: list[str], seed: int = 7) -> None:
        self.root = root
        self.copies: dict[str, Path] = {}
        self.cloud: dict[str, bytes] = {}
        self.synced: dict[str, dict[str, bytes]] = {}
        self.half: set[tuple[str, str]] = set()
        self.rng = random.Random(seed)  # noqa: S311 - a made-up sync order, not a secret
        for name in names:
            self.add(name)

    def add(self, name: str) -> Path:
        self.copies[name] = self.root / f"{name}-copy"
        self.copies[name].mkdir(parents=True)
        self.synced[name] = {}
        return self.copies[name]

    def _files(self, copy: Path) -> dict[str, bytes]:
        return {
            path.relative_to(copy).as_posix(): path.read_bytes()
            for path in copy.rglob("*")
            if path.is_file() and not path.name.endswith(".part")
        }

    def sync(self, *, halves: bool = False) -> None:
        # Up: what each computer changed, added or took away since its last sync.
        for name, copy in self.copies.items():
            here = self._files(copy)
            for relative, data in here.items():
                if (name, relative) not in self.half and self.synced[name].get(relative) != data:
                    self.cloud[relative] = data
                    self.synced[name][relative] = data
            for relative in list(self.synced[name]):
                if relative not in here and (name, relative) not in self.half:
                    self.cloud.pop(relative, None)
                    del self.synced[name][relative]
        # Down: what's new in the service, in any order, a file sometimes only half there.
        for name, copy in self.copies.items():
            waiting = [r for r, data in self.cloud.items() if self.synced[name].get(r) != data]
            self.rng.shuffle(waiting)
            for relative in waiting:
                path = copy / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                data = self.cloud[relative]
                if halves and (name, relative) not in self.half and self.rng.random() < 0.3:
                    path.write_bytes(data[: len(data) // 2])
                    self.half.add((name, relative))
                    continue
                path.write_bytes(data)
                self.synced[name][relative] = data
                self.half.discard((name, relative))
            for relative in [r for r in self.synced[name] if r not in self.cloud]:
                (copy / relative).unlink(missing_ok=True)
                del self.synced[name][relative]


def person(key: str, **data: object) -> Put:
    return Put(id=key, data={"full_name": key, **data})


@pytest.fixture
def drive(tmp_path: Path) -> Drive:
    return Drive(tmp_path, ["keeper", "salmah", "zul"])


@pytest.fixture
def keeper(drive: Drive, tmp_path: Path) -> Keeper:
    keeper, _ = Keeper.start(drive.copies["keeper"], tmp_path / "keeper-data", "Hassan")
    return keeper


def join(drive: Drive, keeper: Keeper, name: str, role: str = "contributor") -> Member:
    drive.sync()
    member, code = Member.ask_to_join(drive.copies[name], drive.root / f"{name}-data", name.title())
    drive.sync()
    (ask,) = [ask for ask in keeper.asking() if ask.device == member.device]
    assert ask.code == code  # what the two owners read to each other on the phone
    assert ask.name == name.title()
    keeper.admit(ask, role)  # type: ignore[arg-type]
    drive.sync()
    member.receive()
    return member


def test_a_relative_joins_and_receives_the_family(drive: Drive, keeper: Keeper) -> None:
    keeper.publish([person("Hassan bin Ismail", born=1938)])
    salmah = join(drive, keeper, "salmah")

    assert salmah.role == "contributor"
    assert salmah.state == keeper.state
    assert salmah.state["people"]["Hassan bin Ismail"]["born"] == 1938
    names = {m["name"] for m in salmah.state["members"].values()}
    assert names == {"Hassan", "Salmah"}


def test_a_family_file_switched_before_joining_shows_on_the_phone(
    drive: Drive, keeper: Keeper, tmp_path: Path
) -> None:
    impostor_folder = tmp_path / "impostor"
    Keeper.start(impostor_folder, tmp_path / "impostor-data", "Someone")
    drive.sync()
    salmah_copy = drive.copies["salmah"]
    shutil.copy(impostor_folder / "family.json", salmah_copy / "family.json")

    salmah, code = Member.ask_to_join(salmah_copy, tmp_path / "salmah-data", "Salmah")
    drive.sync()

    # The real keeper can't read her request: it was locked for the impostor's key...
    assert all(ask.device != salmah.device for ask in keeper.asking())
    assert any(path.startswith("join/") for path in keeper.suspect)
    # ...and no code on the keeper's screen matches the one she reads out.
    assert code not in {ask.code for ask in keeper.asking()}


def test_a_proposal_reaches_the_keeper_and_what_is_taken_comes_back(
    drive: Drive, keeper: Keeper
) -> None:
    salmah = join(drive, keeper, "salmah")
    salmah.send([person("Aminah binti Hassan", born=1962), person("Karim bin Hassan")])
    assert list(salmah.waiting) == [1]  # shown at once on her computer, waiting
    drive.sync()

    (arrived,) = keeper.inbox()
    assert arrived.name == "Salmah"
    keeper.decide(arrived, taken=[0], note="Karim: a source for him first, please")
    assert keeper.inbox() == []
    drive.sync()
    salmah.receive()

    assert "Aminah binti Hassan" in salmah.state["people"]
    assert "Karim bin Hassan" not in salmah.state["people"]
    assert salmah.waiting == {}
    assert salmah.answers[1].left == [1]
    assert salmah.answers[1].note.startswith("Karim")


def test_a_trusted_computers_changes_go_through_unless_they_clash(
    drive: Drive, keeper: Keeper
) -> None:
    keeper.publish([person("Nor binti Hassan")])
    zul = join(drive, keeper, "zul", role="trusted")
    zul.send([person("Zulkifli bin Hassan", nickname="Zul")])
    keeper.publish([person("Nor binti Hassan", born=1968)])  # changed by the keeper meanwhile
    zul.send([person("Nor binti Hassan", born=1969)])  # made before he saw that: a clash
    zul.send([Delete(id="Zulkifli bin Hassan")])  # taking something out waits too
    drive.sync()

    published = keeper.approve_trusted()

    assert len(published) == 1
    assert keeper.state["people"]["Zulkifli bin Hassan"]["nickname"] == "Zul"
    assert [a.proposal.seq for a in keeper.inbox()] == [2, 3]  # left for the keeper
    assert keeper.state["people"]["Nor binti Hassan"]["born"] == 1968


def test_a_changed_record_file_is_refused_then_put_back(drive: Drive, keeper: Keeper) -> None:
    salmah = join(drive, keeper, "salmah")
    seq = keeper.publish([person("Yusof bin Ismail")])
    drive.sync()
    (path,) = (drive.copies["salmah"] / "record").glob(f"{seq:08d}-*.chg")
    changed = bytearray(path.read_bytes())
    changed[-80] ^= 0x01
    path.write_bytes(bytes(changed))  # damaged, or changed on purpose, in her copy

    salmah.receive()
    assert salmah.applied == seq - 1
    assert "record/" + path.name in salmah.suspect

    drive.sync()  # her copy's change reaches everyone, the keeper too...
    assert keeper.repair() == ["record/" + path.name]  # ...who puts the original back
    drive.sync()
    salmah.receive()
    assert salmah.applied == seq
    assert salmah.suspect == {}


def test_a_round_with_nothing_new_reads_none_of_the_folder_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Repair runs every minute, all day: it read every photo and change set each time, 281 MB
    for a family of 500 with 1,000 changes behind it."""
    folder, data = tmp_path / "folder", tmp_path / "data"
    keeper, _ = Keeper.start(folder, data, "Hassan")
    photo = f"files/{keeper.put_file(b'a photo of Hassan')}.bin"
    keeper.publish([person("Yusof bin Ismail")])
    # Written just now, a file could change again and look the same: it's read each time.
    good = (folder / photo).read_bytes()
    looks = (folder / photo).stat()
    assert keeper.repair() == []
    (folder / photo).write_bytes(good[:-1] + b"?")
    os.utime(folder / photo, ns=(looks.st_atime_ns, looks.st_mtime_ns))
    assert keeper.repair() == [photo]
    earlier = time.time() - 60
    for path in tmp_path.rglob("*"):
        if path.is_file():
            os.utime(path, (earlier, earlier))
    read: list[str] = []
    whole = Path.read_bytes

    def counted(path: Path) -> bytes:
        read.append(path.name)
        return whole(path)

    monkeypatch.setattr(Path, "read_bytes", counted)
    assert keeper.repair() == []
    assert read  # each looked at once
    read.clear()
    assert keeper.repair() == []
    assert read == []  # nothing changed: nothing read

    # What's changed, or gone, is still put back, however alike it looks.
    for changed in (time.time(), earlier + 30):  # just now, or since it was last looked at
        (folder / photo).write_bytes(good[:-1] + b"?")
        os.utime(folder / photo, (changed, changed))
        assert keeper.repair() == [photo]
        assert whole(folder / photo) == good
        os.utime(folder / photo, (earlier, earlier))
        assert keeper.repair() == []
    (folder / photo).unlink()
    assert keeper.repair() == [photo]
    assert whole(folder / photo) == good


def test_a_change_set_forged_by_a_member_is_refused(drive: Drive, keeper: Keeper) -> None:
    salmah = join(drive, keeper, "salmah")
    zul = join(drive, keeper, "zul")
    drive.sync()
    zul.receive()
    seq = zul.applied + 1
    epoch = max(zul.keys)
    forged = f'{{"seq":{seq},"prev":"{zul.last}","made":"now","changes":[]}}'.encode()
    blob = seal(Kind.RECORD, f"record/{seq}", forged, zul.sign, zul.keys[epoch], epoch)
    zul._write(f"record/{seq:08d}-ffffffff.chg", blob)  # right key, right place, wrong signer
    drive.sync()

    salmah.receive()
    assert salmah.applied == seq - 1
    assert salmah.suspect == {
        f"record/{seq:08d}-ffffffff.chg": "signed by a computer that may not write it"
    }

    keeper.publish([person("Khadijah binti Ismail")])  # the real change set takes that number
    drive.sync()
    salmah.receive()
    assert "Khadijah binti Ismail" in salmah.state["people"]


def test_a_change_set_in_the_keepers_name_but_not_signed_by_it_is_refused(
    drive: Drive, keeper: Keeper
) -> None:
    """Every computer let in has the family's key: only the signature says the keeper wrote it."""
    zul = join(drive, keeper, "zul")
    seq, epoch, nonce = zul.applied + 1, max(zul.keys), os.urandom(12)
    forged = f'{{"seq":{seq},"prev":"{zul.last}","made":"now","changes":[]}}'.encode()
    keepers = keeper.sign.public_key().public_bytes_raw()
    header = HEADER.pack(MAGIC, Kind.RECORD, epoch, keepers, nonce)
    context = header + f"record/{seq}".encode()
    body = AESGCM(zul.keys[epoch]).encrypt(nonce, forged, context)
    zul._write(f"record/{seq:08d}-ffffffff.chg", header + body + zul.sign.sign(context + body))

    zul.receive()
    assert zul.applied == seq - 1
    assert zul.suspect == {
        f"record/{seq:08d}-ffffffff.chg": "its signature doesn't match: changed, or half-synced"
    }


def test_of_two_change_sets_with_one_number_a_relative_follows_the_one_carried_on(
    drive: Drive, keeper: Keeper, tmp_path: Path
) -> None:
    """The keeper brought back on a new computer just as the old one published."""
    salmah = join(drive, keeper, "salmah")
    shutil.copytree(drive.copies["keeper"], tmp_path / "old-copy")
    shutil.copytree(tmp_path / "keeper-data", tmp_path / "old-data")
    old = Keeper.load(tmp_path / "old-copy", tmp_path / "old-data")
    number = old.publish([person("Aminah")])  # gone no further than this
    keeper.publish([person("Karim")])
    keeper.publish([person("Nor")])
    [beside] = (tmp_path / "old-copy" / "record").glob(f"{number:08d}-*")
    shutil.copy(beside, drive.copies["keeper"] / "record")
    drive.sync()
    salmah.receive()
    assert set(salmah.state["people"]) == {"Karim", "Nor"}


def test_a_change_set_of_anothers_is_no_gap_in_the_keepers_record(
    drive: Drive, keeper: Keeper
) -> None:
    """The keeper's computer stops at a gap, or once another keeps the family: a relative's file
    numbered further on says neither."""
    zul = join(drive, keeper, "zul")
    further = keeper.applied + 5
    for signer, gap in ((zul.sign, False), (keeper.sign, True)):
        blob = seal(Kind.RECORD, f"record/{further}", b"{}", signer, None)
        (keeper.folder / "record" / f"{further:08d}-ffffffff.chg").write_bytes(blob)
        assert (keeper.short(), keeper.overtaken()) == (gap, gap)


def test_the_family_was_taken_on_the_keepers_word_and_on_an_offer_still_standing(
    drive: Drive, keeper: Keeper
) -> None:
    """The keeper's computer stops keeping the family on it: never on a relative's word, nor on
    one left from a handover before."""
    zul = join(drive, keeper, "zul")
    (keeper.folder / "took").mkdir()
    for signer, offer, taken in (
        (zul.sign, "now", False),
        (keeper.sign, "before", False),
        (keeper.sign, "now", True),
    ):
        said = TookOver(offer=offer, folder="elsewhere", made="now").model_dump_json().encode()
        word = seal(Kind.TOOK, f"took/{zul.device}", said, signer, None)
        (keeper.folder / "took" / f"{zul.device}.bin").write_bytes(word)
        assert (keeper.taken_over({"now"}) is not None) == taken


def test_what_only_the_keeper_writes_is_refused_from_a_relatives_computer(
    drive: Drive, keeper: Keeper
) -> None:
    """A relative's computer has the family's key and can write anywhere in the folder: it can't
    answer for the keeper, take another's place in the family away, or hand out another family."""
    keeper.publish([person("Rahman bin Ismail")])
    salmah, zul = join(drive, keeper, "salmah"), join(drive, keeper, "zul")
    salmah.send([person("Karim bin Hassan")])
    epoch, device, dh = max(zul.keys), salmah.device, salmah.dh.public_key().public_bytes_raw()

    def forge(path: str, kind: Kind, place: str, said: bytes, key: bytes | None = None) -> str:
        zul._write(path, seal(kind, place, said, zul.sign, key, epoch if key else 0))
        return path

    answer = Note(proposal=1, taken=[], left=[0], note="No").model_dump_json().encode()
    signs = salmah.sign.public_key().public_bytes_raw().hex()
    out = MemberFile(
        device=device, version=9, role="removed", sign=signs, dh=dh.hex(), keys=None
    ).model_dump_json()
    helping = Helping(device=device, allowed=True, keeper="Zul", looked="now").model_dump_json()
    at = keeper.applied
    empty = Snapshot(seq=at, hash="", state={"people": {}, "members": {}}, changed={})
    family = zul.keys[epoch]
    forged = [
        forge(f"notes/{device}/00000001.note", Kind.NOTE, f"note/{device}/1", answer, family),
        forge(f"members/{device}/00000009.mem", Kind.MEMBER, f"member/{device}/9", out.encode()),
        forge(
            f"helping/{device}.bin",
            Kind.HELPING,
            f"helping/{device}",
            seal_for(dh, helping.encode(), b"helping " + device.encode()),
        ),
    ]
    snapshot = forge(
        f"snapshots/{at:08d}-ffffffff.snap",
        Kind.SNAPSHOT,
        f"snapshot/{at}",
        empty.model_dump_json().encode(),
        family,
    )
    drive.sync()

    salmah.receive()
    assert salmah.read_helping() is None
    refused = "signed by a computer that may not write it"
    assert salmah.suspect == dict.fromkeys(forged, refused)
    assert (salmah.role, list(salmah.waiting), salmah.answers) == ("contributor", [1], {})
    assert "Rahman bin Ismail" in salmah.state_at(at)["people"]
    drive.add("aminah")
    aminah = join(drive, keeper, "aminah")
    assert "Rahman bin Ismail" in aminah.state["people"]
    assert aminah.suspect == {snapshot: refused}


def test_a_request_to_join_is_its_own_computers(drive: Drive, keeper: Keeper) -> None:
    salmah, zul = join(drive, keeper, "salmah"), join(drive, keeper, "zul")
    keys = {
        "sign": salmah.sign.public_key().public_bytes_raw().hex(),
        "dh": salmah.dh.public_key().public_bytes_raw().hex(),
    }
    ask = JoinRequest(device=salmah.device, name="", **keys).model_dump_json().encode()
    for place, signer in ((salmah.device, zul.sign), (zul.device, salmah.sign)):
        with pytest.raises(RefusedError):
            requested(seal(Kind.JOIN, f"join/{place}", ask, signer, None), place)
    own = seal(Kind.JOIN, f"join/{salmah.device}", ask, salmah.sign, None)
    assert requested(own, salmah.device).device == salmah.device


def test_another_photo_under_a_photos_name_is_refused(drive: Drive, keeper: Keeper) -> None:
    zul = join(drive, keeper, "zul")
    name = keeper.put_file(b"the real photo")
    epoch = max(zul.keys)
    other = seal(Kind.FILE, f"file/{name}", b"another photo", zul.sign, zul.keys[epoch], epoch)
    zul._write(f"files/{name}.bin", other)
    with pytest.raises(RefusedError, match="not the photo its name says"):
        zul.get_file(name)


def test_a_recovery_code_is_too_long_to_guess(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sixteen bytes no one could know, every one of them in the code."""
    assert recovery_code() != recovery_code()
    monkeypatch.setattr(os, "urandom", lambda length: bytes(range(length)))
    assert base64.b32decode(recovery_code().replace(" ", "") + "======") == bytes(range(16))


def test_every_familys_keys_are_its_own_and_new_once_someone_is_let_go(
    drive: Drive, keeper: Keeper, tmp_path: Path
) -> None:
    salmah = join(drive, keeper, "salmah")
    other, _ = Keeper.start(tmp_path / "other", tmp_path / "other-data", "Hassan")
    keeper.remove(salmah.device)
    keys = [*keeper.keys.values(), *other.keys.values(), keeper.naming, other.naming]
    assert (len(keys), len({*keys, bytes(32)})) == (5, 6)
    assert other.sign.private_bytes_raw() != keeper.sign.private_bytes_raw()


def test_nothing_is_locked_twice_the_same_way(keeper: Keeper) -> None:
    """With one key, two files locked with the same number used once would give both away."""
    key = keeper.keys[max(keeper.keys)]
    first, second = (
        seal(Kind.FILE, "files/a", b"the same photo", keeper.sign, key) for _ in range(2)
    )
    used = [blob[HEADER.size - 12 : HEADER.size] for blob in (first, second)]
    assert len({*used, NO_NONCE}) == 3
    with pytest.raises(RefusedError, match="a file where a note belongs"):
        unseal(first, "files/a", Kind.NOTE, None, key)


@pytest.mark.parametrize(
    ("at", "later", "why"),
    [(MAGIC.index(b"1"), b"2", "not a family folder file"), (len(MAGIC), b"\xc8", "unknown kind")],
)
def test_a_file_only_a_later_version_knows_is_refused(
    at: int, later: bytes, why: str, keeper: Keeper
) -> None:
    """Passed over like any other that can't be opened: the round goes on without it."""
    blob = seal(Kind.NOTE, "outbox/1", b"{}", keeper.sign, None)
    with pytest.raises(RefusedError, match=why):
        unseal(blob[:at] + later + blob[at + 1 :], "outbox/1", Kind.NOTE, None, None)


def test_a_proposal_in_another_computers_name_is_refused(drive: Drive, keeper: Keeper) -> None:
    salmah = join(drive, keeper, "salmah")
    zul = join(drive, keeper, "zul")
    epoch = max(zul.keys)
    payload = b'{"seq":1,"base":0,"made":"now","changes":[{"op":"delete","id":"x"}]}'
    blob = seal(
        Kind.PROPOSAL, f"inbox/{salmah.device}/1", payload, zul.sign, zul.keys[epoch], epoch
    )
    zul._write(f"inbox/{salmah.device}/00000001.prop", blob)
    drive.sync()

    assert keeper.inbox() == []
    assert keeper.suspect[f"inbox/{salmah.device}/00000001.prop"] == (
        "signed by a computer that may not write it"
    )


def test_a_file_moved_to_another_place_is_refused(drive: Drive, keeper: Keeper) -> None:
    salmah = join(drive, keeper, "salmah")
    first = keeper.publish([person("Rahman bin Ismail")])
    drive.sync()
    (path,) = (drive.copies["salmah"] / "record").glob(f"{first:08d}-*.chg")
    moved = path.with_name(f"{first + 1:08d}-{path.name.split('-')[1]}")
    shutil.copy(path, moved)  # the same file again, as the next change set
    salmah.receive()

    assert salmah.applied == first
    assert "record/" + moved.name in salmah.suspect


def test_a_removed_computer_reads_nothing_new(drive: Drive, keeper: Keeper) -> None:
    salmah = join(drive, keeper, "salmah")
    zul = join(drive, keeper, "zul")
    keeper.remove(zul.device)
    keeper.publish([person("Karim bin Hassan", born=1965)])
    drive.sync()

    salmah.receive()
    zul.receive()

    assert salmah.state["people"]["Karim bin Hassan"]["born"] == 1965
    assert salmah.state["members"][zul.device]["role"] == "removed"
    assert zul.role == "removed"
    assert "Karim bin Hassan" not in zul.state["people"]
    assert max(zul.keys) < max(salmah.keys)  # the new family key never reached him
    with pytest.raises(PermissionError):
        zul.send([person("Zulkifli bin Hassan")])
    zul.role = "trusted"  # by an app of his own making, with the key he still has
    zul.send([person("Zulkifli bin Hassan")])
    drive.sync()
    assert keeper.inbox() == []


def test_letting_someone_go_is_carried_on_wherever_it_was_stopped(
    drive: Drive, keeper: Keeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new key is kept before anyone is given it, or those who had it would be left with one
    no other computer knows; and who's going is known until the family has been told."""
    zul = join(drive, keeper, "zul")

    def stopped(*_: object) -> None:
        raise OSError("the disk is full")

    def removed() -> None:
        keeper.remove(zul.device)

    for step, tried in (("let_go", removed), ("publish", keeper.let_go)):
        with monkeypatch.context() as patched:
            patched.setattr(Keeper, step, stopped)
            with pytest.raises(OSError, match="disk is full"):
                tried()
        assert keeper.going == {zul.device}
        again = Keeper.load(keeper.folder, keeper.data)
        assert (again.going, again.keys) == ({zul.device}, keeper.keys)
    keeper.let_go()
    assert keeper.state["members"][zul.device]["role"] == "removed"


@pytest.mark.parametrize("how", ["half", "zeroes"])
def test_a_copy_kept_here_that_was_damaged_is_never_put_back(
    drive: Drive, keeper: Keeper, how: str
) -> None:
    """What the keeper wrote, kept beside the folder and damaged there: it went over the whole
    one in the folder, and so to everyone, for good."""
    salmah = join(drive, keeper, "salmah")
    keeper.publish([person("Yusof bin Ismail")])
    keeper.put_file(b"a made-up photo")
    keeper.snapshot()
    keeper.answer(salmah.device, 1, [], "Thank you")
    assert keeper.repair() == []

    def files(folder: Path) -> dict[str, bytes]:
        return {
            path.relative_to(folder).as_posix(): path.read_bytes()
            for path in folder.rglob("*")
            if path.is_file()
        }

    published = keeper.data / "published"
    whole, everything = files(published), files(keeper.folder)
    kinds = {"family.json", "members", "record", "snapshots", "notes", "files", "recovery"}
    assert {relative.split("/")[0] for relative in whole} == kinds
    for relative, blob in whole.items():
        damaged = blob[: len(blob) // 2] if how == "half" else bytes(len(blob))
        (published / relative).write_bytes(damaged)
    assert keeper.repair() == []
    assert files(keeper.folder) == everything
    assert files(published) == whole


def test_a_family_file_damaged_everywhere_is_made_again(drive: Drive, keeper: Keeper) -> None:
    """As one is whose copy kept here was damaged, and went over the other as it was:
    nobody could join, nor could the recovery code open the family folder."""
    whole = (keeper.folder / "family.json").read_bytes()
    for folder in (keeper.folder, keeper.data / "published"):
        (folder / "family.json").write_bytes(whole[:40])
    assert keeper.repair() == ["family.json"]
    for folder in (keeper.folder, keeper.data / "published"):
        assert (folder / "family.json").read_bytes() == whole


def test_a_new_computer_starts_from_a_snapshot(drive: Drive, keeper: Keeper) -> None:
    for n in range(30):
        keeper.publish([person(f"Cousin {n}", born=1950 + n)])
    keeper.snapshot()
    keeper.publish([person("Cousin 30")])
    drive.sync()
    for path in sorted((drive.copies["keeper"] / "record").glob("*.chg"))[:25]:
        path.unlink()  # the early record is gone from the folder
    drive.sync()

    salmah = join(drive, keeper, "salmah")

    assert salmah.state == keeper.state
    assert salmah.applied == keeper.applied
    assert len(salmah.state["people"]) == 31


def test_a_change_set_gone_for_good_is_passed_by_a_later_snapshot(
    drive: Drive, keeper: Keeper
) -> None:
    """One was deleted in Drive, and the keeper's computer lost with the only other copy. A
    relative who hadn't read as far had nothing new ever again, though the whole family, as it
    was after it, was there to read; and nothing was said."""
    salmah = join(drive, keeper, "salmah")
    number = keeper.publish([person("Cousin 0")])
    keeper.publish([person("Cousin 1")])
    [gone] = (drive.copies["keeper"] / "record").glob(f"{number:08d}-*.chg")
    gone.unlink()
    drive.sync()
    assert salmah.receive() == 0  # it may still be on its way
    keeper.publish([person("Cousin 2")])
    keeper.snapshot()
    keeper.publish([person("Cousin 3")])
    drive.sync()
    salmah.receive()
    assert salmah.state == keeper.state
    assert salmah.applied == keeper.applied


def test_only_the_newest_snapshot_that_serves_is_read(
    drive: Drive, keeper: Keeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A snapshot holds the whole family, one for every 10 change sets: a computer starting out,
    and the keeper's comparing what a relative sent, each minute it waits, read every one."""
    for number in range(6):
        keeper.publish([person("Yusof bin Ismail", name=f"Yusof {number}")])
        keeper.snapshot()
    newest = keeper.applied
    read: list[str] = []
    whole = Computer._read

    def counted(computer: Computer, path: Path) -> bytes | None:
        if path.suffix == ".snap":
            read.append(path.name.split("-")[0])
        return whole(computer, path)

    monkeypatch.setattr(Computer, "_read", counted)
    assert keeper.state_at(newest)["people"]["Yusof bin Ismail"]["name"] == "Yusof 5"
    assert read == [f"{newest:08d}"]
    read.clear()
    # An earlier family: from its own snapshot, or from the one before where that's damaged.
    assert keeper.state_at(newest - 2)["people"]["Yusof bin Ismail"]["name"] == "Yusof 3"
    assert read == [f"{newest - 2:08d}"]
    [damaged] = (keeper.folder / "snapshots").glob(f"{newest - 2:08d}-*.snap")
    damaged.write_bytes(damaged.read_bytes()[:-1])
    read.clear()
    assert keeper.state_at(newest - 2)["people"]["Yusof bin Ismail"]["name"] == "Yusof 3"
    assert read == [f"{newest - 2:08d}", f"{newest - 3:08d}"]

    read.clear()
    salmah = join(drive, keeper, "salmah")
    assert salmah.state["people"] == keeper.state["people"]
    assert read == [f"{newest:08d}"]


def test_the_family_stays_in_step_however_the_sync_delivers(drive: Drive, keeper: Keeper) -> None:
    salmah = join(drive, keeper, "salmah")
    zul = join(drive, keeper, "zul", role="trusted")
    rng = random.Random(3)  # noqa: S311 - made-up comings and goings, not a secret
    for round_ in range(40):
        if rng.random() < 0.4:
            keeper.publish([person(f"Keeper's {round_}")])
        if rng.random() < 0.4:
            salmah.send([person(f"Salmah's {round_}")])
        if rng.random() < 0.4:
            zul.send([person(f"Zul's {round_}")])
        drive.sync(halves=True)
        for arrived in keeper.inbox():
            if arrived.device == salmah.device:
                keeper.decide(arrived, taken=[0])
        keeper.approve_trusted()
        salmah.receive()
        zul.receive()
    for _ in range(6):  # then let everything arrive whole
        drive.sync()
        keeper.approve_trusted()
        for arrived in keeper.inbox():
            keeper.decide(arrived, taken=[0])
        salmah.receive()
        zul.receive()

    assert salmah.state == keeper.state == zul.state
    assert salmah.waiting == {}
    assert zul.waiting == {}
    assert salmah.suspect == zul.suspect == keeper.suspect == {}


def test_photos_are_kept_once_and_checked(drive: Drive, keeper: Keeper) -> None:
    salmah = join(drive, keeper, "salmah")
    photo = b"\xff\xd8 a small made-up photo"
    name = salmah.put_file(photo)
    assert salmah.put_file(photo) == name
    drive.sync()

    assert keeper.get_file(name) == photo
    path = drive.copies["keeper"] / "files" / f"{name}.bin"
    damaged = bytearray(path.read_bytes())
    damaged[70] ^= 0x01
    path.write_bytes(bytes(damaged))
    with pytest.raises(RefusedError):
        keeper.get_file(name)


def test_the_keeper_comes_back_from_the_recovery_code(drive: Drive, tmp_path: Path) -> None:
    keeper, code = Keeper.start(drive.copies["keeper"], tmp_path / "keeper-data", "Hassan")
    salmah = join(drive, keeper, "salmah")
    salmah.send([person("Aminah binti Hassan")])
    drive.sync()
    (arrived,) = keeper.inbox()
    keeper.decide(arrived, taken=[0])
    drive.sync()
    shutil.rmtree(tmp_path / "keeper-data")  # the keeper's computer is lost

    again = Keeper.recover(drive.copies["keeper"], tmp_path / "new-computer", code.lower())

    assert again.inbox() == []  # what was answered stays answered
    assert again.known[salmah.device].name == "Salmah"
    again.publish([person("Nor binti Hassan")])
    drive.sync()
    salmah.receive()
    assert "Nor binti Hassan" in salmah.state["people"]


def test_the_recovery_code_brings_back_what_came_after_someone_was_let_go(
    drive: Drive, tmp_path: Path
) -> None:
    """The family has a new key from then on, and one computer another role: the sheet with the
    code was printed before either. The one let go says it's trusted still, in its own hand."""
    keeper, code = Keeper.start(drive.copies["keeper"], tmp_path / "keeper-data", "Hassan")
    salmah = join(drive, keeper, "salmah")
    zul = join(drive, keeper, "zul")
    keeper.change_role(salmah.device, "trusted")
    keeper.remove(zul.device)
    keeper.publish([person("Nor binti Hassan")])
    signs, dh = (key.public_key().public_bytes_raw().hex() for key in (zul.sign, zul.dh))
    says = MemberFile(device=zul.device, version=9, role="trusted", sign=signs, dh=dh, keys=None)
    place, said = f"member/{zul.device}/9", says.model_dump_json().encode()
    forged = drive.copies["keeper"] / "members" / zul.device / "00000009.mem"
    forged.write_bytes(seal(Kind.MEMBER, place, said, zul.sign, None))

    again = Keeper.recover(drive.copies["keeper"], tmp_path / "new-computer", code)

    assert again.state == keeper.state
    assert again.keys == keeper.keys
    roles = {device: known.role for device, known in again.known.items()}
    assert (roles[salmah.device], roles[zul.device]) == ("trusted", "removed")

    # With a new code, before the file locked with the old one is out of the folder.
    new, _ = keeper.new_recovery()
    assert Keeper.recover(drive.copies["keeper"], tmp_path / "another", new).keys == keeper.keys


def test_nothing_in_the_folder_names_the_family(drive: Drive, keeper: Keeper) -> None:
    salmah = join(drive, keeper, "salmah")
    keeper.publish([person("Hassan bin Ismail", born=1938)])
    salmah.send([person("Aminah binti Hassan", lives_in="Klang")])
    salmah.put_file(b"a made-up photo of Aminah")
    drive.sync()

    words = [b"Hassan", b"Salmah", b"Aminah", b"Klang"]
    # The year standing alone: keys written in hex spell it now and then, by chance.
    year = re.compile(rb"(?<![0-9a-f])1938(?![0-9a-f])")
    for path in drive.copies["keeper"].rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert not [word for word in words if word in data], path.name
            assert year.search(data) is None, path.name


# --- Put right in 0.3.1 -------------------------------------------------------------------------


def test_a_change_set_written_but_not_counted_is_counted_after_a_restart(
    drive: Drive, keeper: Keeper, tmp_path: Path
) -> None:
    """The app ended between writing a change set and counting it: it's counted when the app
    starts again, so the next isn't numbered the same, and it's never taken for another
    keeper's."""
    data = tmp_path / "keeper-data"
    counted = (data / "computer.bin").read_bytes()
    seq = keeper.publish([person("Siti")])
    (data / "computer.bin").write_bytes(counted)  # as if it ended before counting it
    again = Keeper.load(drive.copies["keeper"], data)
    assert again.applied == seq - 1
    assert not again.overtaken()  # its own: counted now
    assert again.applied == seq
    assert again.publish([person("Ali")]) == seq + 1
    member = join(drive, again, "salmah")
    assert {"Siti", "Ali"} <= member.state["people"].keys()


@pytest.mark.parametrize("ended", ["before counting it", "before it was in the folder"])
def test_what_a_change_set_cut_short_said_is_never_lost_to_the_next(
    drive: Drive, keeper: Keeper, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ended: str
) -> None:
    """The next came before a round had looked, as someone removed as the app opens does: both
    were numbered the same, and every relative's computer stopped at the first."""
    data = tmp_path / "keeper-data"
    counted = (data / "computer.bin").read_bytes()
    if ended == "before counting it":
        keeper.publish([person("Siti")])
        (data / "computer.bin").write_bytes(counted)
    else:

        def full(self: Computer, relative: str, blob: bytes) -> None:
            raise OSError(28, "No space left on device")

        with monkeypatch.context() as patched:
            patched.setattr(Computer, "_write", full)
            with pytest.raises(OSError, match="No space"):
                keeper.publish([person("Siti")])

    again = Keeper.load(drive.copies["keeper"], data)
    again.publish([person("Ali")])

    again.repair()
    assert not again.overtaken()
    member = join(drive, again, "salmah")
    assert {"Siti", "Ali"} <= member.state["people"].keys()


def test_another_computer_with_the_keepers_keys_is_noticed(tmp_path: Path) -> None:
    """The keeper's keys brought back on another computer with the recovery code: once it adds
    to the record, the first sees the record move on without it, and must stop."""
    drive = Drive(tmp_path, ["first"])
    first, code = Keeper.start(drive.copies["first"], tmp_path / "first-data", "Hassan")
    first.publish([person("Siti")])
    copy = drive.add("second")
    drive.sync()
    second = Keeper.recover(copy, tmp_path / "second-data", code)
    assert not first.overtaken()
    assert not second.overtaken()
    second.publish([person("Ali")])
    drive.sync()
    assert first.overtaken()
    assert not second.overtaken()


def test_a_new_recovery_code_is_numbered_after_every_recovery_file(tmp_path: Path) -> None:
    drive = Drive(tmp_path, ["keeper"])
    keeper, old = Keeper.start(drive.copies["keeper"], tmp_path / "keeper-data", "Hassan")
    new, older = keeper.new_recovery()
    assert older == ["recovery/000001.bin"]
    for path in older:
        keeper.forget(path)  # out of the folder, as once it's in Drive's bin
    assert keeper.repair() == []  # never put back
    assert keeper._write_recovery() == "recovery/000003.bin"  # after them all, the gone one too
    copy = drive.add("again")
    drive.sync()
    with pytest.raises(RefusedError):
        Keeper.recover(copy, tmp_path / "old-code", old)
    assert Keeper.recover(copy, tmp_path / "new-code", new).family == keeper.family


def test_a_role_changed_reaches_computers_through_what_they_read_since_0_4_0(
    drive: Drive, keeper: Keeper
) -> None:
    """Changing a role asks nothing new of relatives' computers: a newer member file, and
    "joined" in the record, which a computer has read since 0.4.0. Its side here is 0.4.0's."""
    salmah = join(drive, keeper, "salmah")
    zul = join(drive, keeper, "zul", role="viewer")
    for role in ("trusted", "viewer", "contributor"):
        keeper.change_role(salmah.device, role)
        drive.sync()
        salmah.receive()
        zul.receive()
        assert salmah.role == role
        assert zul.state["members"][salmah.device]["role"] == role  # every list shows it
        assert salmah.keys == keeper.keys  # no new family key: every role reads the family
    # A viewer sends since 0.8.0: only its words about people are taken from it.
    zul.send([person("Zulkifli bin Hassan")])
    drive.sync()
    assert [(arrived.device, arrived.words_only) for arrived in keeper.inbox()] == [
        (zul.device, True)
    ]
    keeper.change_role(zul.device, "contributor")
    drive.sync()
    keeper.went_up()
    zul.receive()
    zul.send([person("Zulkifli bin Hassan")])
    drive.sync()
    # The one sent as a viewer was made before its role changed, so it's looked at as it is.
    assert [
        (arrived.device, arrived.before_role, arrived.words_only) for arrived in keeper.inbox()
    ] == [(zul.device, True, False), (zul.device, False, False)]
    keeper.remove(zul.device)
    drive.sync()
    zul.receive()
    with pytest.raises(PermissionError):
        zul.send([person("Zulkifli bin Hassan")])


def test_what_was_sent_before_a_role_changed_is_taken_as_it_was_then(
    drive: Drive, keeper: Keeper
) -> None:
    """A contributor's proposal on its way as it became trusted never comes in by itself; a
    viewer-to-be's is still heard, never dropped unseen."""
    salmah = join(drive, keeper, "salmah")
    zul = join(drive, keeper, "zul")
    salmah.send([person("Aminah binti Hassan")])  # made as contributors...
    zul.send([person("Zulkifli bin Hassan")])
    keeper.change_role(salmah.device, "trusted")  # ...reaching the keeper after
    keeper.change_role(zul.device, "viewer")
    drive.sync()

    assert keeper.approve_trusted() == []
    assert sorted(
        (arrived.device, arrived.before_role, arrived.words_only) for arrived in keeper.inbox()
    ) == sorted([(salmah.device, True, False), (zul.device, True, False)])
    keeper.went_up()  # the keeper's round sends the new roles up

    salmah.receive()  # she knows she's trusted now
    salmah.send([person("Nor binti Hassan")])
    drive.sync()
    assert len(keeper.approve_trusted()) == 1  # made as trusted: in by itself
    assert "Nor binti Hassan" in keeper.state["people"]
    assert "Aminah binti Hassan" not in keeper.state["people"]  # still the keeper's to look at


def test_what_arrives_as_a_new_role_goes_up_was_sent_before_it(
    drive: Drive, keeper: Keeper
) -> None:
    salmah = join(drive, keeper, "salmah")
    keeper.change_role(salmah.device, "trusted")
    salmah.send([person("Aminah binti Hassan")])  # she hasn't heard yet
    drive.sync()
    keeper.went_up()
    assert keeper.approve_trusted() == []
    assert [arrived.before_role for arrived in keeper.inbox()] == [True]


def test_settling_what_was_sent_leaves_what_came_after(drive: Drive, keeper: Keeper) -> None:
    salmah = join(drive, keeper, "salmah")
    for name in ("Aminah", "Karim", "Nor"):
        salmah.send([person(name)])
    drive.sync()
    keeper.settle(salmah.device, 2)
    assert [arrived.proposal.seq for arrived in keeper.inbox()] == [3]


def test_taking_what_one_computer_sent_answers_no_other(drive: Drive, keeper: Keeper) -> None:
    """Each numbers what it sends from one: what waits still would be out of its own sight."""
    salmah, zul = join(drive, keeper, "salmah"), join(drive, keeper, "zul")
    salmah.send([person("Aminah")])
    zul.send([person("Karim")])
    drive.sync()
    [hers] = [arrived for arrived in keeper.inbox() if arrived.device == salmah.device]
    keeper.decide(hers, taken=[0])
    drive.sync()
    salmah.receive()
    zul.receive()
    assert (list(salmah.waiting), list(zul.waiting)) == ([], [1])


def test_a_computer_saying_it_sent_before_its_role_changed_is_held_to_what_the_keeper_saw(
    drive: Drive, keeper: Keeper
) -> None:
    """Which proposals were made before a role changed is the keeper's computer's to know: those
    it had by the time the change went up to Drive. What a proposal says of itself, the record
    it was made on, is its sender's to choose: a viewer claiming an old one is still held to its
    words, and a trusted computer's own comes in by itself."""
    salmah = join(drive, keeper, "salmah", role="viewer")  # a viewer from the first
    zul = join(drive, keeper, "zul")
    zul.send([person("Zulkifli bin Hassan")], family="whole", changed=1)  # made as a contributor
    drive.sync()
    keeper.change_role(zul.device, "viewer")
    drive.sync()
    keeper.went_up()
    salmah.receive()
    zul.receive()
    assert zul.role == "viewer"

    # Each says it was made on the record as it was before the keeper's first change set.
    salmah.send([person("Salmah binti Hassan")], family="whole", changed=1, base=0)
    zul.send([person("Zulkifli bin Hassan")], family="whole", changed=1, base=0)
    drive.sync()
    assert sorted(
        (arrived.device, arrived.proposal.seq, arrived.before_role, arrived.words_only)
        for arrived in keeper.inbox()
    ) == sorted(
        [
            (salmah.device, 1, False, True),
            (zul.device, 1, True, False),  # here before the change: the keeper's to look at
            (zul.device, 2, False, True),
        ]
    )
    newest = {arrived.device: arrived for arrived in keeper.newest()}
    assert newest[salmah.device].before_role is False
    assert newest[salmah.device].words_only is True

    # Kept as it is across a restart, not worked out again from what proposals say.
    again = Keeper.load(keeper.folder, keeper.data)
    assert sorted(
        (arrived.device, arrived.proposal.seq, arrived.before_role) for arrived in again.inbox()
    ) == sorted([(salmah.device, 1, False), (zul.device, 1, True), (zul.device, 2, False)])

    # A trusted computer saying it sent before it was trusted only keeps its own back.
    keeper.change_role(salmah.device, "trusted")
    drive.sync()
    keeper.went_up()
    salmah.receive()
    salmah.send([person("Aminah binti Hassan")], base=0)
    drive.sync()
    assert "Aminah binti Hassan" not in keeper.state["people"]
    keeper.approve_trusted()
    assert "Aminah binti Hassan" in keeper.state["people"]  # made as trusted: in by itself
    assert "Salmah binti Hassan" not in keeper.state["people"]  # made as a viewer: looked at


def test_proposals_here_as_a_keeper_kept_by_0_7_0_starts_are_taken_as_they_say_once(
    drive: Drive, keeper: Keeper
) -> None:
    """A keeper's computer kept by a version before 0.8.0 has no list of what was made before a
    role changed: those here as it starts are taken as they say, once; after, by what it sees."""
    zul = join(drive, keeper, "zul")
    zul.send([person("Zulkifli bin Hassan")])  # made as a contributor, on its way
    keeper.change_role(zul.device, "viewer")
    drive.sync()
    zul.receive()
    keeper.went_up()  # as 0.7.0 had it: nothing kept
    keeper.before.clear()
    saved = keeper._saved()
    del saved["before"], saved["going_up"]
    write_secret(keeper.data / "computer.bin", json.dumps(saved).encode())

    again = Keeper.load(keeper.folder, keeper.data)
    zul.send([person("Zulkifli bin Hassan")], base=0)  # said to be from before, but after
    drive.sync()
    assert [(arrived.proposal.seq, arrived.before_role) for arrived in again.inbox()] == [
        (1, True),
        (2, False),
    ]


def test_a_round_reads_again_only_what_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keeper, _ = Keeper.start(tmp_path / "folder", tmp_path / "keeper", "Keeper's PC")
    name = keeper.put_file(b"a made-up photo" * 100)
    for _ in range(12):
        keeper.publish([Put(id="person/1", data={"full_name": "Hassan bin Ismail"})])
        keeper.snapshot()
    for path in tmp_path.rglob("*"):  # written a while ago: one just written is read again
        os.utime(path, (1_790_000_000, 1_790_000_000))
    assert keeper.repair() == []
    reads: list[str] = []
    read = Path.read_bytes

    def reading(self: Path) -> bytes:
        reads.append(self.name)
        return read(self)

    monkeypatch.setattr(Path, "read_bytes", reading)
    assert keeper.repair() == []
    assert reads == []  # nothing changed: nothing read, photos least of all

    # Changed in the folder or gone from it: still put back.
    photo = tmp_path / "folder" / "files" / f"{name}.bin"
    whole = read(photo)
    photo.write_bytes(whole[:-1] + b"x")
    assert keeper.repair() == [f"files/{name}.bin"]
    photo.unlink()
    assert keeper.repair() == [f"files/{name}.bin"]
    assert read(photo) == whole

    # An earlier family is worked out from the snapshot nearest before it, and no other.
    reads.clear()
    keeper.state_at(8)
    assert len(reads) == 1
