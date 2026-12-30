"""Copies of the backups in a second place (0.4.0): a USB stick, another disk, or a cloud's
folder. Made-up backups and folders only."""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ancestree.config import WhichFamily
from ancestree.exchange.locked import MAGIC, Key, key_for, unlock
from ancestree.familyfolder.protect import write_secret
from ancestree.services import elsewhere
from ancestree.services.context import Context, RuleError
from ancestree.storage import files

FAMILY = WhichFamily("3f9c0a1b2c3d4e5f", "Keluarga Contoh")


@pytest.fixture
def ctx(tmp_path: Path) -> Context:
    data = tmp_path / "family"
    data.mkdir()
    return Context(None, "neo4j", data, tmp_path / "backups", True, FAMILY)  # type: ignore[arg-type]


def backups(ctx: Context, *names: str) -> None:
    ctx.backups.mkdir(exist_ok=True)
    for name in names:
        (ctx.backups / name).write_bytes(b"a made-up archive: " + name.encode())


def test_every_backup_is_copied_to_the_familys_own_folder_there(
    ctx: Context, tmp_path: Path
) -> None:
    usb = tmp_path / "usb"
    usb.mkdir()
    backups(ctx, "ancestree-backup-2026-10-01T09-00-00.zip")
    elsewhere.choose(ctx, str(usb), None)
    assert elsewhere.catch_up(ctx) == 1
    inside = usb / "AncesTree 3f9c0a1b2c3d4e5f"  # by the family's id, never its name
    assert [path.name for path in inside.iterdir()] == ["ancestree-backup-2026-10-01T09-00-00.zip"]

    backups(ctx, "ancestree-backup-2026-10-02T09-00-00-automatic.zip")
    assert elsewhere.catch_up(ctx) == 1  # only what isn't there yet
    status = elsewhere.status(ctx)
    assert status is not None
    assert (status.copies, status.waiting, status.locked, status.problem) == (2, 0, False, "")
    assert status.inside == str(inside)
    assert status.copied is not None


def test_copies_locked_with_a_password_open_with_it_alone(ctx: Context, tmp_path: Path) -> None:
    cloud = tmp_path / "OneDrive"
    cloud.mkdir()
    backups(ctx, "ancestree-backup-2026-10-01T09-00-00.zip")
    elsewhere.choose(ctx, str(cloud), "a made-up password")
    assert elsewhere.catch_up(ctx) == 1
    [copy] = (cloud / "AncesTree 3f9c0a1b2c3d4e5f").iterdir()
    assert copy.name == "ancestree-backup-2026-10-01T09-00-00.locked"
    assert copy.read_bytes().startswith(MAGIC)
    assert b"a made-up archive" not in copy.read_bytes()
    assert "a made-up password" not in (ctx.data_dir / elsewhere.SETTINGS).read_text("utf-8")
    opened = unlock(copy, tmp_path / "opened.zip", key_for(copy, "a made-up password"))
    assert opened.read_bytes() == b"a made-up archive: ancestree-backup-2026-10-01T09-00-00.zip"


def test_a_password_of_8_from_before_still_locks_and_opens(ctx: Context, tmp_path: Path) -> None:
    """Up to 0.9.3 one of 8 characters was taken: only a new one needs 10."""
    cloud = tmp_path / "OneDrive"
    cloud.mkdir()
    backups(ctx, "ancestree-backup-2026-10-01T09-00-00.zip")
    elsewhere.choose(ctx, str(cloud), "ten letters")
    write_secret(ctx.data_dir / elsewhere.KEY, Key.from_password("8letters").saved())
    assert elsewhere.catch_up(ctx) == 1
    copy = next((cloud / "AncesTree 3f9c0a1b2c3d4e5f").iterdir())
    opened = unlock(copy, tmp_path / "opened.zip", key_for(copy, "8letters"))
    assert opened.read_bytes().startswith(b"a made-up archive")


def test_a_place_out_of_reach_waits_and_catches_up(ctx: Context, tmp_path: Path) -> None:
    usb = tmp_path / "usb"
    usb.mkdir()
    elsewhere.choose(ctx, str(usb), None)
    usb.rmdir()  # the USB stick taken out
    backups(ctx, "ancestree-backup-2026-10-01T09-00-00.zip")
    assert elsewhere.catch_up(ctx) == 0
    status = elsewhere.status(ctx)
    assert status is not None
    assert (status.reachable, status.waiting) == (False, 1)
    assert "can't be reached" in status.problem

    usb.mkdir()  # back
    assert elsewhere.catch_up(ctx) == 1
    status = elsewhere.status(ctx)
    assert status is not None
    assert (status.reachable, status.waiting, status.problem) == (True, 0, "")


def test_what_cant_be_chosen_is_said(ctx: Context, tmp_path: Path) -> None:
    for folder, password, code in (
        (str(tmp_path / "nowhere"), None, "no_such_folder"),
        ("relative/path", None, "no_such_folder"),
        (str(ctx.backups), None, "same_place"),
        (str(tmp_path), "short", "short_password"),
        (str(tmp_path), "9 letters", "short_password"),
    ):
        ctx.backups.mkdir(exist_ok=True)
        with pytest.raises(RuleError) as refused:
            elsewhere.choose(ctx, folder, password)
        assert refused.value.code == code
    assert elsewhere.status(ctx) is None


def test_stopping_leaves_the_copies_made(ctx: Context, tmp_path: Path) -> None:
    usb = tmp_path / "usb"
    usb.mkdir()
    backups(ctx, "ancestree-backup-2026-10-01T09-00-00.zip")
    elsewhere.choose(ctx, str(usb), "a made-up password")
    elsewhere.catch_up(ctx)
    elsewhere.stop(ctx)
    assert elsewhere.status(ctx) is None
    assert not (ctx.data_dir / elsewhere.KEY).exists()
    assert len(list((usb / "AncesTree 3f9c0a1b2c3d4e5f").iterdir())) == 1


def test_places_found_are_folders_there_now() -> None:
    for place in elsewhere.places():
        assert Path(place.path).is_dir()
        assert place.kind in ("disk", "cloud")


def while_copying(monkeypatch: pytest.MonkeyPatch, happens: Callable[[], object]) -> None:
    """`happens` as the first copy is being made: with many backups, minutes go by."""
    copyfile = shutil.copyfile
    waiting = [happens]

    def slow(source: Path, target: Path) -> object:
        if waiting:
            waiting.pop()()
        return copyfile(source, target)

    monkeypatch.setattr(shutil, "copyfile", slow)


def test_a_place_chosen_while_copies_are_made_stays_chosen(
    ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usb, cloud = tmp_path / "usb", tmp_path / "OneDrive"
    usb.mkdir()
    cloud.mkdir()
    backups(
        ctx, "ancestree-backup-2026-10-01T09-00-00.zip", "ancestree-backup-2026-10-02T09-00-00.zip"
    )
    elsewhere.choose(ctx, str(usb), None)
    while_copying(monkeypatch, lambda: elsewhere.choose(ctx, str(cloud), "a made-up password"))
    assert elsewhere.catch_up(ctx) == 1  # no more go to the old place
    status = elsewhere.status(ctx)
    assert status is not None
    assert (status.folder, status.locked, status.waiting) == (str(cloud), True, 2)
    assert elsewhere.catch_up(ctx) == 2
    inside = cloud / "AncesTree 3f9c0a1b2c3d4e5f"
    assert {path.suffix for path in inside.iterdir()} == {".locked"}


def test_stopping_while_copies_are_made_stops_them(
    ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usb = tmp_path / "usb"
    usb.mkdir()
    backups(
        ctx, "ancestree-backup-2026-10-01T09-00-00.zip", "ancestree-backup-2026-10-02T09-00-00.zip"
    )
    elsewhere.choose(ctx, str(usb), None)
    while_copying(monkeypatch, lambda: elsewhere.stop(ctx))
    assert elsewhere.catch_up(ctx) == 1
    assert elsewhere.status(ctx) is None


@pytest.mark.parametrize("password", [None, "a made-up password"], ids=["plain", "locked"])
def test_a_copy_has_its_name_only_once_its_on_the_disk(
    ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, password: str | None
) -> None:
    """A copy there by its name is never made again, so one that a USB stick taken out, or a
    power cut, left cut short would be thought good for good."""
    usb = tmp_path / "usb"
    usb.mkdir()
    backups(ctx, "ancestree-backup-2026-10-01T09-00-00.zip")
    elsewhere.choose(ctx, str(usb), password)
    done: list[str] = []
    fsync, replace = os.fsync, os.replace

    def synced(file: int) -> None:
        done.append("on the disk")
        fsync(file)

    def named(source: Any, target: Any) -> None:
        done.append(Path(target).name)
        replace(source, target)

    monkeypatch.setattr(os, "fsync", synced)
    monkeypatch.setattr(os, "replace", named)
    assert elsewhere.catch_up(ctx) == 1
    assert done[0] == "on the disk"
    assert done[1].startswith("ancestree-backup-")


def test_a_copy_made_is_never_said_to_have_failed(
    ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With what's kept of the copies in use as it was noted, Back up now said it had failed,
    though the backup was made, and its copy."""
    usb = tmp_path / "usb"
    usb.mkdir()
    backups(ctx, "ancestree-backup-2026-10-01T09-00-00.zip")
    elsewhere.choose(ctx, str(usb), None)
    replace = os.replace

    def in_use(source: Any, target: Any) -> None:
        if Path(target).name == elsewhere.SETTINGS:
            raise PermissionError(13, "The process cannot access the file")
        replace(source, target)

    monkeypatch.setattr(files, "_WAITS", (0.0,))
    monkeypatch.setattr(os, "replace", in_use)
    assert elsewhere.catch_up(ctx) == 1


def test_why_copies_cant_be_made_is_in_plain_words(
    ctx: Context, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usb = tmp_path / "usb"
    usb.mkdir()
    backups(ctx, "ancestree-backup-2026-10-01T09-00-00.zip")
    elsewhere.choose(ctx, str(usb), None)

    def full(*args: Any) -> None:
        raise OSError(28, "No space left on device", str(usb))

    monkeypatch.setattr(shutil, "copyfile", full)
    assert elsewhere.catch_up(ctx) == 0
    status = elsewhere.status(ctx)
    assert status is not None
    assert status.problem == f"The copies couldn't be made in {usb}: the disk is full."


def test_what_the_macs_finder_left_isnt_offered_as_a_place_for_copies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clouds = tmp_path / "Library" / "CloudStorage"
    (clouds / "GoogleDrive-someone@example.com").mkdir(parents=True)
    (clouds / ".DS_Store").write_bytes(b"\0\0\0\1Bud1")
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    here = [place.name for place in elsewhere.places() if str(tmp_path) in place.path]
    assert here == ["GoogleDrive"]
