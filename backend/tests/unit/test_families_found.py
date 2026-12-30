"""A families' list that's damaged, or gone, is made again from the families' folders: it never
stops AncesTree opening, and leaves no family out."""

import json
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from ancestree.config import WhichFamily
from ancestree.desktop.families import FILE, Families, Family
from ancestree.desktop.removing import NOTE, write_note
from ancestree.exchange.backup import write_archive
from ancestree.seed.example import load_example_family

EMPTY: dict[str, Any] = {"schema_version": 1, "people": [], "links": []}
DAMAGE: dict[str, Callable[[bytes], bytes]] = {
    "empty": lambda _: b"",
    "zeroes": lambda data: bytes(len(data)),
    "cut in half": lambda data: data[: len(data) // 2],
    "a list": lambda _: b"[]",
    "no families": lambda _: b'{"format": 1, "open": "", "families": [], "removed": []}',
    "a number for a name": lambda data: data.replace(b'"name": "Keluarga Ibu"', b'"name": 5'),
    "words for families": lambda _: b'{"open": "x", "families": ["one", "two"]}',
}


def opened(root: Path, family: Family, at: float) -> None:
    """What the engine leaves in a family's folder as it opens it, at `at`."""
    places = Families(root).places(family)
    (places.neo4j / "store" / "data").mkdir(parents=True)
    (places.neo4j / "conf").mkdir(parents=True)
    settings = places.neo4j / "conf" / "neo4j.conf"
    settings.write_text("made up", encoding="utf-8")
    os.utime(settings, (at, at))
    (places.data / "people" / str(uuid4())).mkdir(parents=True)
    write_archive(EMPTY, places.data, places.backups, family=WhichFamily(family.id, family.name))


def several(root: Path) -> Families:
    """Three families, the second open, and one removed 10 days ago."""
    families = Families.load(root, "Keluarga Contoh")
    first = families.open
    mother, garden = families.add("Keluarga Ibu"), families.add("Kebun {Lama}")
    gone = families.add("Keluarga Jauh")
    for at, family in enumerate((garden, gone, first, mother)):
        opened(root, family, 1_700_000_000 + at)
    families.choose(mother.id)
    families.remove(gone.id)
    since = datetime.now().astimezone() - timedelta(days=10)
    aside = root / "removed" / f"{gone.id}-{since:%Y-%m-%dT%H-%M-%S}"
    (root / gone.folder).rename(aside)
    gone.folder, gone.removed = aside.relative_to(root).as_posix(), since.isoformat()
    families.save()
    return families


def as_listed(families: Families) -> tuple[str, dict[str, tuple[str, str]], dict[str, str]]:
    here = {family.id: (family.name, family.folder) for family in families.families}
    return families.open_id, here, {family.id: family.name for family in families.removed}


@pytest.mark.parametrize("noted", [True, False], ids=["noted", "not noted"])
@pytest.mark.parametrize("damage", [*DAMAGE, "gone"])
def test_a_damaged_list_is_made_again_from_the_folders(
    tmp_path: Path, damage: str, noted: bool
) -> None:
    """Every family, by its own name and id, the one that was open, and those removed, with the
    rest of their 30 days. `noted`: with the note Windows' uninstaller has."""
    families = several(tmp_path)
    if noted:
        write_note(families)
    path = tmp_path / FILE
    whole = path.read_bytes()
    if damage == "gone":
        path.unlink()
    else:
        path.write_bytes(DAMAGE[damage](whole))

    again = Families.load(tmp_path)

    assert as_listed(again) == as_listed(families)
    [removed] = again.removed
    since = datetime.fromisoformat(families.removed[0].removed)
    assert abs(datetime.fromisoformat(removed.removed) - since) < timedelta(seconds=1)
    assert again.tidy() == []
    assert again.tidy(datetime.now(UTC) + timedelta(days=21)) == ["Keluarga Jauh"]
    kept = tmp_path / "families.damaged.json"
    assert kept.is_file() == (damage != "gone")
    if damage != "gone":
        assert kept.read_bytes() == DAMAGE[damage](whole)
    assert as_listed(Families.load(tmp_path))[:2] == as_listed(families)[:2]


def test_a_mark_at_its_start_or_a_folder_in_its_place_is_no_trouble(tmp_path: Path) -> None:
    families = several(tmp_path)
    path = tmp_path / FILE
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())  # as Notepad can save it
    assert as_listed(Families.load(tmp_path)) == as_listed(families)
    assert not (tmp_path / "families.damaged.json").exists()
    path.unlink()
    path.mkdir()
    assert as_listed(Families.load(tmp_path)) == as_listed(families)


def test_a_name_written_nowhere_is_never_guessed(tmp_path: Path) -> None:
    """A family never backed up, on a Mac, whose list is gone: it's said to have no name."""
    families = Families.load(tmp_path, "Keluarga Contoh")
    added = [families.add("Keluarga Ibu"), families.add("Keluarga Bapa")]
    for family in (families.open, *added):
        (families.places(family).data / "people" / str(uuid4())).mkdir(parents=True)
    (tmp_path / FILE).write_bytes(b"")
    again = Families.load(tmp_path, "My family")
    assert {family.id for family in added} < {family.id for family in again.families}
    assert [family.name for family in again.families] == [
        "My family",
        "A family without its name",
        "A family without its name (2)",
    ]


def test_the_example_family_and_one_added_from_a_backup_stay_so(tmp_path: Path) -> None:
    """The example is still the example, and never filled twice; a family of one's own by its
    name isn't it; and one added from a backup, never opened yet, is restored as it opens."""
    families = Families.load(tmp_path, "Keluarga Contoh")
    example = families.add("Keluarga Contoh", example=True)
    somebody = load_example_family()
    person = str(somebody.person_id(somebody.people[0].key))
    opened(tmp_path, example, 1_700_000_000)
    (families.places(example).data / "people" / person).mkdir()
    families.note(example.id, fill=False)
    own = families.add("Keluarga Contoh")
    opened(tmp_path, own, 1_700_000_001)
    waiting = families.add("Keluarga Ibu")
    places = families.places(waiting)
    who = WhichFamily(waiting.id, waiting.name)
    archive = write_archive(EMPTY, places.data, places.backups, family=who).path
    write_note(families)
    (tmp_path / FILE).write_bytes(bytes(900))

    again = {family.id: family for family in Families.load(tmp_path).families}

    assert (again[example.id].example, again[example.id].fill) == (True, False)
    assert (again[own.id].example, again[own.id].restore) == (False, "")
    assert (again[waiting.id].name, again[waiting.id].restore) == ("Keluarga Ibu", archive.name)


def test_only_neo4js_program_is_no_family(tmp_path: Path) -> None:
    """The first family removed, its program stays for the rest: it isn't listed again."""
    families = several(tmp_path)
    first = families.get(next(each.id for each in families.families if each.folder == "."))
    (tmp_path / "neo4j" / "runtime" / "neo4j-community").mkdir(parents=True)
    families.remove(first.id)
    (tmp_path / FILE).unlink()
    again = Families.load(tmp_path)
    assert as_listed(again) == as_listed(families)


def test_a_family_with_nobody_in_it_is_never_the_example(tmp_path: Path) -> None:
    """One's own by the example's name, on a new computer or not opened yet: taken for the
    example, it was opened when the example was asked for, and the example never came."""
    [first] = Families.load(tmp_path / "new", "Keluarga Contoh").families
    assert (first.name, first.example, first.fill) == ("Keluarga Contoh", False, False)

    families = Families.load(tmp_path / "used", "My family")
    own = families.add("Keluarga Contoh")
    opened(tmp_path / "used", own, 1_700_000_000)
    write_note(families)
    (tmp_path / "used" / FILE).write_bytes(b"")
    again = {family.id: family for family in Families.load(tmp_path / "used").families}
    assert (again[own.id].name, again[own.id].example) == ("Keluarga Contoh", False)


def test_a_new_computer_has_one_family_as_before(tmp_path: Path) -> None:
    [family] = Families.load(tmp_path / "new", "My family").families
    assert (family.name, family.folder, family.restore, family.example) == (
        "My family",
        ".",
        "",
        False,
    )
    assert not (tmp_path / "new" / "families.damaged.json").exists()
    assert not (tmp_path / "new" / NOTE).exists()
    assert json.loads((tmp_path / "new" / FILE).read_text(encoding="utf-8"))["format"] == 1
