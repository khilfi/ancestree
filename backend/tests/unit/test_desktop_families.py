"""Several families on one computer (0.4.0): the list of them, and each family's folders apart."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ancestree.desktop.families import FILE, Families, FamiliesError
from ancestree.storage import files


def made_before_0_4_0(root: Path) -> None:
    """AncesTree's own folder as an earlier version left it: one family, and Neo4j's program."""
    for folder in ("family/people/p1", "backups", "neo4j/store/data", "neo4j/conf", "logs"):
        (root / folder).mkdir(parents=True)
    (root / "neo4j" / "password").write_text("made-up", encoding="utf-8")
    (root / "neo4j" / "runtime" / "neo4j-community").mkdir(parents=True)
    (root / "family" / "people" / "p1" / "person.json").write_text("{}", encoding="utf-8")
    (root / "backups" / "ancestree-backup-2026-10-01T09-00-00.zip").write_bytes(b"zip")


def test_the_family_already_here_stays_where_it_is_as_the_first(tmp_path: Path) -> None:
    made_before_0_4_0(tmp_path)
    families = Families.load(tmp_path, "Keluarga Contoh")
    first = families.open
    assert (first.name, first.folder) == ("Keluarga Contoh", ".")
    places = families.places(first)
    assert (places.data, places.neo4j, places.backups) == (
        tmp_path / "family",
        tmp_path / "neo4j",
        tmp_path / "backups",
    )
    assert (tmp_path / "family" / "people" / "p1" / "person.json").is_file()  # nothing moved
    again = Families.load(tmp_path, "Another name")  # the list is kept: the same family
    assert (again.open.id, again.open.name) == (first.id, "Keluarga Contoh")
    assert json.loads((tmp_path / FILE).read_text(encoding="utf-8"))["format"] == 1


def test_each_family_added_has_folders_of_its_own(tmp_path: Path) -> None:
    families = Families.load(tmp_path)
    added = families.add("  Keluarga   Ibu ")
    assert added.name == "Keluarga Ibu"
    assert added.folder == f"families/{added.id}"
    places = families.places(added)
    assert places.data.is_dir()
    assert places.backups.is_dir()
    assert places.neo4j == tmp_path / "families" / added.id / "neo4j"
    assert families.places(families.open) != places
    assert families.open.name == "My family"  # adding opens nothing

    families.choose(added.id)
    assert Families.load(tmp_path).open.id == added.id
    families.rename(added.id, "Mother's side")
    assert Families.load(tmp_path).open.name == "Mother's side"
    with pytest.raises(FamiliesError) as nameless:
        families.add("   ")
    assert nameless.value.code == "no_name"


def test_a_family_from_a_backup_keeps_its_id_and_comes_once(tmp_path: Path) -> None:
    families = Families.load(tmp_path)
    added = families.add("From a backup", family_id="3f9c0a1b2c3d4e5f")
    assert added.id == "3f9c0a1b2c3d4e5f"
    with pytest.raises(FamiliesError) as twice:
        families.add("Again", family_id="3f9c0a1b2c3d4e5f")
    assert twice.value.code == "family_here"


def test_the_open_family_cant_be_removed(tmp_path: Path) -> None:
    families = Families.load(tmp_path)
    with pytest.raises(FamiliesError) as refused:
        families.remove(families.open.id)
    assert refused.value.code == "family_open"


def test_a_family_removed_waits_in_the_bin_and_can_be_put_back(tmp_path: Path) -> None:
    families = Families.load(tmp_path)
    added = families.add("Keluarga Ibu")
    story = families.places(added).data / "people" / "p2" / "biography.md"
    story.parent.mkdir(parents=True)
    story.write_text("# A made-up story\n", encoding="utf-8")

    removed = families.remove(added.id)
    assert removed.folder.startswith("removed/")
    assert not (tmp_path / "families" / added.id).exists()
    assert (tmp_path / removed.folder / "family" / "people" / "p2" / "biography.md").is_file()
    listed = Families.load(tmp_path).listed()
    assert [family["name"] for family in listed["families"]] == ["My family"]
    assert [family["name"] for family in listed["removed"]] == ["Keluarga Ibu"]

    back = families.put_back(added.id)
    assert back.folder == f"families/{added.id}"
    assert (families.places(back).data / "people" / "p2" / "biography.md").is_file()
    assert Families.load(tmp_path).listed()["removed"] == []


def test_the_first_family_removed_leaves_neo4j_s_program_behind(tmp_path: Path) -> None:
    made_before_0_4_0(tmp_path)
    families = Families.load(tmp_path, "Keluarga Contoh")
    first = families.open
    other = families.add("Keluarga Ibu")
    families.choose(other.id)

    removed = families.remove(first.id)
    aside = tmp_path / removed.folder
    assert (aside / "family" / "people" / "p1" / "person.json").is_file()
    assert (aside / "backups" / "ancestree-backup-2026-10-01T09-00-00.zip").is_file()
    assert (aside / "neo4j" / "password").is_file()
    assert (aside / "neo4j" / "store" / "data").is_dir()
    assert (tmp_path / "neo4j" / "runtime" / "neo4j-community").is_dir()  # for every family
    assert not (tmp_path / "family").exists()

    back = families.put_back(first.id)  # into a folder of its own, like any other
    assert back.folder == f"families/{first.id}"
    assert (families.places(back).neo4j / "password").is_file()


def test_families_removed_over_30_days_ago_are_deleted(tmp_path: Path) -> None:
    families = Families.load(tmp_path)
    old = families.add("Long gone")
    recent = families.add("Just removed")
    families.remove(old.id)
    families.remove(recent.id)
    removed = {family.id: family for family in families.removed}
    removed[old.id].removed = (datetime.now(UTC) - timedelta(days=31)).isoformat()
    families.save()
    gone_folder = tmp_path / removed[old.id].folder

    assert families.tidy() == ["Long gone"]
    assert not gone_folder.exists()
    assert [family.name for family in Families.load(tmp_path).removed] == ["Just removed"]


def test_what_a_family_says_of_itself_is_kept(tmp_path: Path) -> None:
    families = Families.load(tmp_path)
    first = families.open
    families.note(first.id, role="keeper", in_step="2026-10-03T14:02:00+00:00")
    [shown] = Families.load(tmp_path).listed()["families"]
    assert (shown["open"], shown["role"], shown["in_step"]) == (
        True,
        "keeper",
        "2026-10-03T14:02:00+00:00",
    )
    families.note("not-here", role="member")  # a family no longer here: nothing to note


@pytest.mark.parametrize("family_id", ["../../Documents", "..", "0123456789ABCDEF", "x" * 16, ""])
def test_a_backup_naming_its_family_otherwise_gets_a_new_id(tmp_path: Path, family_id: str) -> None:
    """A family's id names its folder: one from a backup that isn't 16 hex digits was tampered
    with, and never becomes a folder's name."""
    families = Families.load(tmp_path / "ancestree", "Keluarga Contoh")
    added = families.add("From a backup", family_id=family_id)
    assert added.id != family_id
    assert added.folder == f"families/{added.id}"
    assert families.places(added).data.resolve().is_relative_to((tmp_path / "ancestree").resolve())
    assert not (tmp_path / "Documents").exists()


def test_a_family_whose_folder_lies_outside_is_never_used_or_deleted(tmp_path: Path) -> None:
    root = tmp_path / "ancestree"
    families = Families.load(root, "Keluarga Contoh")
    outside = tmp_path / "Documents"
    (outside / "keep.txt").parent.mkdir(parents=True)
    (outside / "keep.txt").write_text("mine", encoding="utf-8")
    saved = json.loads((root / FILE).read_text(encoding="utf-8"))
    stray = {**saved["families"][0], "id": "0123456789abcdef", "folder": "../Documents"}
    saved["removed"] = [{**stray, "removed": "2020-01-01T00:00:00+00:00"}]
    saved["families"].append({**stray, "id": "fedcba9876543210"})
    (root / FILE).write_text(json.dumps(saved), encoding="utf-8")
    families = Families.load(root)
    with pytest.raises(FamiliesError):
        families.places(families.get("fedcba9876543210"))
    families.tidy()
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "mine"


def test_the_example_family_is_marked_and_filled_once(tmp_path: Path) -> None:
    """The example family: a family of its own, marked so, and filled as it first opens;
    what's said of it after it opened is that it's filled."""
    families = Families.load(tmp_path)
    example = families.add("Keluarga Contoh", example=True)
    assert (example.example, example.fill, example.folder) == (
        True,
        True,
        f"families/{example.id}",
    )
    families.note(example.id, fill=False)
    again = Families.load(tmp_path).get(example.id)
    assert (again.example, again.fill) == (True, False)
    shown = Families.load(tmp_path).listed()["families"]
    assert [family["example"] for family in shown] == [False, True]


def test_what_a_later_version_keeps_of_a_family_is_left_aside(tmp_path: Path) -> None:
    families = Families.load(tmp_path)
    saved = json.loads((tmp_path / FILE).read_text(encoding="utf-8"))
    saved["families"][0]["colour"] = "teal"  # as a later version might keep
    (tmp_path / FILE).write_text(json.dumps(saved), encoding="utf-8")
    assert Families.load(tmp_path).open.id == families.open.id


@pytest.mark.parametrize("first", [True, False])
def test_a_family_with_a_file_in_use_is_removed_whole_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: bool
) -> None:
    """Its photos had moved to removed/ and its database hadn't: opened again, it was empty,
    and what had moved was in no list, to be put back or deleted."""
    made_before_0_4_0(tmp_path)
    families = Families.load(tmp_path, "Keluarga Contoh")
    other = families.add("Keluarga Ibu")
    for folder in ("family", "neo4j", "backups"):
        (tmp_path / "families" / other.id / folder / "kept").mkdir(parents=True, exist_ok=True)
    going = families.open if first else other
    if first:
        families.choose(other.id)
    before = sorted(tmp_path.rglob("*"))
    listed = families.listed()
    in_use = "store" if first else "neo4j"
    for name in ("rename", "replace"):
        go = getattr(Path, name)

        def busy(self: Path, target: Path, go: Any = go) -> Path:
            if self.name == in_use:
                raise PermissionError(13, "The process cannot access the file")
            moved: Path = go(self, target)
            return moved

        monkeypatch.setattr(Path, name, busy)
    monkeypatch.setattr(files, "_WAITS", (), raising=False)

    with pytest.raises(FamiliesError, match="nothing was changed"):
        families.remove(going.id)

    assert [path for path in sorted(tmp_path.rglob("*")) if path != tmp_path / "removed"] == before
    assert families.listed() == Families.load(tmp_path).listed() == listed


def test_a_family_whose_removal_couldnt_be_noted_is_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The disk filled as the list was written: its folders went back, but it was still listed
    in removed/ while AncesTree ran, and opened empty."""
    families = Families.load(tmp_path, "Keluarga Contoh")
    other = families.add("Keluarga Ibu")
    (tmp_path / "families" / other.id / "family").mkdir(parents=True, exist_ok=True)
    listed = families.listed()
    save, full = families.save, [True]

    def on_a_full_disk() -> None:
        if full:
            full.pop()
            raise OSError(28, "No space left on device")
        save()

    monkeypatch.setattr(families, "save", on_a_full_disk)
    with pytest.raises(FamiliesError, match="nothing was changed"):
        families.remove(other.id)

    assert families.places(families.get(other.id)).data.is_dir()
    assert families.listed() == Families.load(tmp_path).listed() == listed


def test_the_list_of_families_is_on_the_disk_before_it_takes_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A power cut just after left it full of zeros, and AncesTree opened no more."""
    done: list[str] = []
    synced, replaced = os.fsync, Path.replace

    def sync(file: int) -> None:
        done.append("on the disk")
        synced(file)

    def replace(self: Path, target: Path) -> Path:
        done.append("renamed")
        return replaced(self, target)

    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(Path, "replace", replace)

    Families.load(tmp_path)

    assert done == ["on the disk", "renamed"]


@pytest.mark.parametrize(
    "change",
    [
        lambda families, other: families.add("Keluarga Baru"),
        lambda families, other: families.rename(other, "Another name"),
        lambda families, other: families.choose(other),
        lambda families, other: families.note(other, in_step="2026-12-01T09:00:00+00:00"),
    ],
    ids=["added", "renamed", "chosen", "noted"],
)
def test_a_change_that_couldnt_be_saved_isnt_made_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: Callable[[Families, str], object]
) -> None:
    """Said to have failed, it was made all the same by the next save: another family opened at
    the next start, or one that was tried again was there twice."""
    families = Families.load(tmp_path, "Keluarga Contoh")
    other = families.add("Keluarga Ibu").id
    before, folders = families.listed(), sorted(tmp_path.rglob("*"))
    save = families.save

    def on_a_full_disk() -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(families, "save", on_a_full_disk)
    with pytest.raises(OSError, match="No space"):
        change(families, other)
    assert families.listed() == before
    assert sorted(tmp_path.rglob("*")) == folders

    monkeypatch.setattr(families, "save", save)
    change(families, other)
    assert families.listed() == Families.load(tmp_path).listed() != before


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps an open file where it is")
def test_a_family_with_a_file_in_use_waits_whole_to_be_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its open file stayed on the disk for good, in no list, and it was said to be deleted."""
    monkeypatch.setattr(files, "_WAITS", (0.0,))
    families = Families.load(tmp_path)
    old = families.add("Long gone")
    photo = tmp_path / old.folder / "family" / "photo.jpg"
    photo.write_bytes(b"a made-up photo")
    families.remove(old.id)
    [removed] = families.removed
    removed.removed = (datetime.now(UTC) - timedelta(days=31)).isoformat()
    kept = sorted(tmp_path.rglob("*"))

    with (tmp_path / removed.folder / "family" / "photo.jpg").open("rb"):
        assert families.tidy() == []
    assert sorted(tmp_path.rglob("*")) == kept

    assert families.tidy() == ["Long gone"]
    assert not list((tmp_path / "removed").iterdir())
