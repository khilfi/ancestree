import json
import os
import sys
import zipfile
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest

from ancestree.desktop import downloads
from ancestree.exchange.locked import Key, lock
from ancestree.familyfolder.protect import write_secret
from ancestree.ownneo4j.runtime import Runtime, unpack
from ancestree.ownneo4j.server import OwnNeo4j
from ancestree.services.context import Context
from ancestree.services.history import _own_files
from ancestree.services.people import in_the_trash
from ancestree.storage import files, imports
from ancestree.storage.biography import read_story, write_story
from ancestree.storage.files import (
    atomic_write,
    clean_photos,
    end_move,
    list_trash,
    move_to_trash,
    person_dir,
    photos_cleaned,
    purge_trash,
    read_trash_item,
    remove_bare_folders,
    take_out_of_trash,
    write_json,
    write_snapshot,
)

WHO = str(uuid7())


def test_only_folders_holding_nothing_but_person_json_are_removed(tmp_path: Path) -> None:
    bare, with_photo, missing = str(uuid7()), str(uuid7()), str(uuid7())
    write_snapshot(tmp_path, bare, {"full_name": "Bare"})
    write_snapshot(tmp_path, with_photo, {"full_name": "Pictured"})
    atomic_write(person_dir(tmp_path, with_photo) / "profile" / "original.jpg", b"jpeg")

    removed = remove_bare_folders(tmp_path, [bare, with_photo, missing])

    assert removed == 1
    assert not person_dir(tmp_path, bare).exists()
    assert (person_dir(tmp_path, with_photo) / "profile" / "original.jpg").exists()


def test_a_folder_that_cant_be_read_is_never_taken_as_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Her folder another program's to itself for a moment: taken as holding nothing of hers,
    Undo of a new photo would find none before it, and her folder would be removed as bare."""
    pid = "0192a000-0000-7000-8000-000000000001"
    ctx = Context(None, "neo4j", tmp_path)  # type: ignore[arg-type]
    photo = person_dir(tmp_path, pid) / "profile" / "original.jpg"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"a made-up photo")
    listed = os.scandir

    def refused(folder: Any) -> Any:
        if Path(folder).name == "profile":
            raise PermissionError(13, "Access is denied", str(folder))
        return listed(folder)

    monkeypatch.setattr(files, "_WAITS", (0.0,))
    with monkeypatch.context() as patched:
        patched.setattr(os, "scandir", refused)
        with pytest.raises(PermissionError):
            _own_files(ctx, [pid])
        assert remove_bare_folders(tmp_path, [pid]) == 0
        with pytest.raises(PermissionError):
            clean_photos(tmp_path)
    assert not photos_cleaned(tmp_path)  # so they're looked at again
    assert _own_files(ctx, [pid]) == {f"people/{pid}/profile/original.jpg": b"a made-up photo"}


def test_atomic_write_replaces_the_whole_file_and_leaves_no_temp_files(tmp_path: Path) -> None:
    target = tmp_path / "people" / "x" / "person.json"
    atomic_write(target, b"first")
    atomic_write(target, b"second")

    assert target.read_bytes() == b"second"
    assert [p.name for p in target.parent.iterdir()] == ["person.json"]


def test_person_folders_are_named_by_id_only(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="badly formed"):
        person_dir(tmp_path, "../../Windows")


def test_trash_keeps_the_folder_and_tombstone_until_restored(tmp_path: Path) -> None:
    person_id = str(uuid7())
    story = person_dir(tmp_path, person_id) / "biography.md"
    story.parent.mkdir(parents=True)
    story.write_text("A life.", encoding="utf-8")

    entry = move_to_trash(tmp_path, person_id, {"person": {"id": person_id}, "links": []})

    assert not story.exists()
    assert [item.entry for item in list_trash(tmp_path)] == [entry]
    assert read_trash_item(tmp_path, entry).tombstone["person"]["id"] == person_id

    take_out_of_trash(tmp_path, entry, person_id)

    assert story.read_text(encoding="utf-8") == "A life."
    assert list_trash(tmp_path) == []


@pytest.mark.parametrize("damaged", [b'{"person": {"id"', b"[]", b"{}"])
def test_someone_whose_tombstone_is_damaged_is_still_listed(tmp_path: Path, damaged: bytes) -> None:
    """They dropped out of the Trash's list with nothing said, their files there all the while."""
    ok, bad = str(uuid7()), str(uuid7())
    write_json(person_dir(tmp_path, bad) / "person.json", {"full_name": "Zainab binti Yusof"})
    whole = {"person": {"id": ok, "full_name": "Hassan bin Ismail"}, "links": []}
    kept = move_to_trash(tmp_path, ok, whole)
    entry = move_to_trash(tmp_path, bad, {"person": {"id": bad}, "links": []})
    (tmp_path / "trash" / entry / "tombstone.json").write_bytes(damaged)

    listed = {each.entry: each for each in in_the_trash(tmp_path)}
    assert set(listed) == {kept, entry}
    assert not listed[kept].damaged
    assert listed[entry].damaged
    assert (listed[entry].full_name, str(listed[entry].person_id)) == ("Zainab binti Yusof", bad)
    assert abs(listed[entry].deleted_at - listed[kept].deleted_at) < timedelta(minutes=1)

    (tmp_path / "trash" / entry / "files" / "person.json").unlink()  # nothing says who
    assert "Someone" in [each.full_name for each in in_the_trash(tmp_path)]
    (tmp_path / "trash" / entry / "tombstone.json").unlink()  # back since: what's left of it
    assert [each.entry for each in in_the_trash(tmp_path)] == [kept]


def test_a_move_finished_after_a_crash_never_writes_over_files_of_their_own(tmp_path: Path) -> None:
    story = person_dir(tmp_path, WHO) / "biography.md"
    atomic_write(story, b"A life.")
    entry = move_to_trash(tmp_path, WHO, {"person": {"id": WHO}, "links": []})
    atomic_write(story, b"Written since.")
    for in_tree in (True, False):
        files.finish_move(tmp_path, entry, WHO, in_tree=in_tree)
        assert story.read_bytes() == b"Written since."
        assert (tmp_path / "trash" / entry / "files" / story.name).read_bytes() == b"A life."


def test_only_what_a_crash_left_half_written_is_cleared(tmp_path: Path) -> None:
    """Never a file of the family's own, nor a photo that was changing places: the one before
    may be away already, and it couldn't be finished yet, as a file was open."""
    letter = person_dir(tmp_path, WHO) / "documents" / "letter.tmp"
    changing, half = (tmp_path / f"{files.COMING}{uuid7()}" for _ in range(2))
    for path in (
        letter,
        letter.with_name(".letter.txt.a1b2.tmp"),
        changing / "original.jpg",
        changing / ".changing",
        half / "original.jpg",
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"made up")
    files.clear_half_written(tmp_path)
    assert list(letter.parent.iterdir()) == [letter]
    assert (changing / "original.jpg").exists()
    assert not half.exists()


def test_trash_entries_names_are_checked(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        read_trash_item(tmp_path, "../people")


def test_entries_older_than_thirty_days_are_emptied(tmp_path: Path) -> None:
    fresh = move_to_trash(tmp_path, str(uuid7()), {"person": {}, "links": []})
    old = move_to_trash(tmp_path, str(uuid7()), {"person": {}, "links": []})
    tombstone = tmp_path / "trash" / old / "tombstone.json"

    def moved_there(ago: timedelta) -> None:
        stale = json.loads(tombstone.read_text(encoding="utf-8"))
        stale["deleted_at"] = (datetime.now().astimezone() - ago).isoformat()
        tombstone.write_text(json.dumps(stale), encoding="utf-8")

    moved_there(timedelta(days=30, hours=1))

    # One whose move was cut short, and not settled yet, may hold someone's who is in the tree.
    assert purge_trash(tmp_path) == 0
    end_move(tmp_path, old)
    moved_there(timedelta(days=29, hours=23))
    assert purge_trash(tmp_path) == 0
    moved_there(timedelta(days=30, hours=1))
    assert purge_trash(tmp_path) == 1
    assert [item.entry for item in list_trash(tmp_path)] == [fresh]


def _unpacked(folder: Path) -> None:
    with zipfile.ZipFile(folder / "java.zip", "w") as zipped:
        zipped.writestr("jdk/bin/java.exe", "a made-up program")
    unpack(folder / "java.zip", folder / "java")


def _locked(folder: Path) -> None:
    (folder / "backup.zip").write_bytes(b"a made-up archive")
    lock(folder / "backup.zip", folder / "backup.locked", Key(b"k" * 32, b"s" * 16, 100_000))


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps an open file where it is")
@pytest.mark.parametrize(
    "saves",
    [
        lambda folder: downloads.save(folder, "family.csv", b"a made-up family"),
        lambda folder: write_secret(folder / "a key.bin", b"a made-up key"),
        lambda folder: OwnNeo4j(folder / "neo4j", Runtime(folder), []).password(),
        _unpacked,
        _locked,
    ],
    ids=["a download", "a key", "the database's password", "the database", "a locked backup"],
)
def test_whats_saved_waits_for_a_program_looking_at_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, saves: Callable[[Path], object]
) -> None:
    """An antivirus opens each new file for a moment, which Windows then won't rename."""
    replace, looked = os.replace, set[str]()

    def looking(source: Any, target: Any) -> None:
        if str(target) not in looked:
            looked.add(str(target))
            raise PermissionError(13, "The process cannot access the file")
        replace(source, target)

    monkeypatch.setattr(files, "_WAITS", (0.0,))
    monkeypatch.setattr(os, "replace", looking)
    saves(tmp_path)
    assert looked
    assert not [path for path in tmp_path.rglob("*") if path.suffix in (".part", ".partial")]


def _a_story(folder: Path) -> Any:
    write_story(folder, WHO, "A made-up story.")
    return lambda: read_story(folder, WHO)


def _in_the_trash(folder: Path) -> Any:
    write_snapshot(folder, WHO, {"full_name": "Made Up"})
    move_to_trash(folder, WHO, {"person": {"id": WHO}, "links": []})
    return lambda: list_trash(folder)


def _an_import(folder: Path) -> Any:
    _, made = imports.new_import_folder(folder, datetime.now())
    imports.save_import(made, {"file": "family.csv"}, b"a made-up sheet", b"")
    return lambda: imports.read_imports(folder)


@pytest.mark.parametrize("kept", [_a_story, _in_the_trash, _an_import])
def test_whats_read_waits_for_a_program_that_has_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kept: Callable[[Path], Any]
) -> None:
    """In use for that moment, a story couldn't be shown, and someone in the Trash, or an import,
    wasn't in its list."""
    read = kept(tmp_path)
    before = read()
    assert before
    opened, asked = Path.open, set[str]()

    def in_use(self: Path, *how: Any, **more: Any) -> Any:
        if self.name not in asked:
            asked.add(self.name)
            raise PermissionError(13, "The process cannot access the file")
        return opened(self, *how, **more)

    monkeypatch.setattr(files, "_WAITS", (0.0,))
    monkeypatch.setattr(Path, "open", in_use)
    assert read() == before
    assert asked


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps an open file where it is")
def test_a_story_emptied_waits_for_a_program_looking_at_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_story(tmp_path, WHO, "A made-up story.")
    held = [(person_dir(tmp_path, WHO) / "biography.md").open("rb")]
    monkeypatch.setattr(files, "_WAITS", (0.0,))
    monkeypatch.setattr("time.sleep", lambda _: held.pop().close())
    write_story(tmp_path, WHO, "")
    assert read_story(tmp_path, WHO) is None
