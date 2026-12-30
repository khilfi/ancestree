"""A family read from a backup without restoring it: its graph.json alone, checked as
a restore checks it, and seated as the tree seats it; nothing written; a false, damaged or
oversized archive refused."""

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from ancestree.exchange import restore
from ancestree.exchange.backup import write_archive
from ancestree.exchange.restore import ArchiveError, read_graph
from ancestree.services.graph import graph_from_archive

HASSAN = "00000000-0000-4000-8000-000000000001"
MARIAM = "00000000-0000-4000-8000-000000000002"
YUSOF = "00000000-0000-4000-8000-000000000003"
ZUL = "00000000-0000-4000-8000-000000000005"


def archived() -> dict[str, Any]:
    """A family as a backup's graph.json holds it: each person's and link's own properties."""
    return {
        "schema_version": 1,
        "people": [
            {
                "id": HASSAN,
                "full_name": "Hassan bin Ismail",
                "gender": "male",
                "birth_year": 1938,
                "has_photo": True,
                "photo_version": 2,
                "layout_x": 10.5,
                "layout_y": -3.0,
            },
            {
                "id": MARIAM,
                "full_name": "Mariam binti Salleh",
                "gender": "female",
                "photo_version": 7,
            },
            {"id": YUSOF, "full_name": "Yusof bin Hassan", "gender": "male", "birth_year": 1965},
        ],
        "links": [
            {
                "type": "SPOUSE_OF",
                "source": HASSAN,
                "target": MARIAM,
                "properties": {"id": "00000000-0000-4000-8000-0000000000a1", "status": "married"},
            },
            *(
                {
                    "type": "PARENT_OF",
                    "source": parent,
                    "target": YUSOF,
                    "properties": {"id": link, "kind": "biological"},
                }
                for parent, link in (
                    (HASSAN, "00000000-0000-4000-8000-0000000000a2"),
                    (MARIAM, "00000000-0000-4000-8000-0000000000a3"),
                )
            ),
        ],
        "relationship_kinds": [
            {"key": "biological", "in_layout": True},
            {"key": "guardian", "in_layout": False},
        ],
    }


def files_in(folder: Path) -> set[Path]:
    return {path for path in folder.rglob("*") if path.is_file()}


def test_a_backups_family_is_read_and_seated_without_restoring_anything(tmp_path: Path) -> None:
    made = write_archive(archived(), tmp_path / "data", tmp_path / "backups")
    before = files_in(tmp_path)

    with made.path.open("rb") as file:
        family = read_graph(file, made.path.name)
    graph = graph_from_archive(family)

    assert family == archived()
    assert files_in(tmp_path) == before  # nothing unpacked, nothing kept
    people = {str(person.id): person for person in graph.people}
    assert people[HASSAN].full_name == "Hassan bin Ismail"
    assert (people[HASSAN].x, people[HASSAN].y) == (10.5, -3.0)  # where it was dragged to
    assert people[HASSAN].photo_version == 2
    assert people[MARIAM].photo_version is None  # a version, but no photo
    assert {link.type for link in graph.links} == {"spouse", "parent"}
    seats = {str(person): seat for person, seat in graph.layout.seats.items()}
    assert str(graph.layout.units[0].centre[0]) == HASSAN  # the oldest, at the centre
    assert str(seats[MARIAM].partner_of) == HASSAN
    assert seats[YUSOF].generation == 2


def zipped(entries: dict[str, bytes]) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    buffer.seek(0)
    return buffer


def test_photos_go_into_a_backup_as_they_are(tmp_path: Path) -> None:
    """They're packed already. Everything else is packed, and every version reads both."""
    folder = tmp_path / "data" / "people" / HASSAN
    (folder / "profile").mkdir(parents=True)
    for name in ("profile/original.JPG", "profile/photo.webp", "biography.md"):
        (folder / name).write_bytes(b"made up " * 500)
    made = write_archive(archived(), tmp_path / "data", tmp_path / "backups")

    with zipfile.ZipFile(made.path) as archive:
        kinds = {info.filename.rpartition("/")[2]: info.compress_type for info in archive.filelist}
    assert kinds["original.JPG"] == kinds["photo.webp"] == zipfile.ZIP_STORED
    assert kinds["biography.md"] == kinds["graph.json"] == zipfile.ZIP_DEFLATED


def test_a_false_or_damaged_archive_is_refused(tmp_path: Path) -> None:
    for false in (io.BytesIO(b"not a zip"), zipped({}), zipped({"graph.json": b"{}"})):
        with pytest.raises(ArchiveError, match=r"isn't an AncesTree backup|can't be read"):
            read_graph(false, "family.zip")

    made = write_archive(archived(), tmp_path / "data", tmp_path / "backups")
    with zipfile.ZipFile(made.path) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    changed = json.loads(entries["graph.json"])
    changed["people"][0]["full_name"] = "Someone else"
    entries["graph.json"] = json.dumps(changed).encode()
    with pytest.raises(ArchiveError, match="doesn't match its checksum"):
        read_graph(zipped(entries), made.path.name)


@pytest.mark.parametrize(
    "why",
    ["points to someone who isn't there", "kind that isn't there", "link .* there twice", "twice"],
)
def test_a_family_that_doesnt_hang_together_is_refused(tmp_path: Path, why: str) -> None:
    family = archived()
    people, links = family["people"], family["links"]
    match why:
        case "points to someone who isn't there":
            links[0]["target"] = "00000000-0000-4000-8000-0000000000ff"
        case "kind that isn't there":
            links[1]["properties"]["kind"] = "adoptive"
        case "link .* there twice":
            links[1]["properties"]["id"] = links[2]["properties"]["id"]
        case _:
            people.append(people[2] | {"full_name": "Yusof"})
    made = write_archive(family, tmp_path / "data", tmp_path / "backups")
    with made.path.open("rb") as file, pytest.raises(ArchiveError, match=f"hang together.*{why}"):
        read_graph(file, made.path.name)


def test_an_archive_too_big_to_be_a_familys_is_refused_before_its_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = write_archive(archived(), tmp_path / "data", tmp_path / "backups")
    monkeypatch.setattr(restore, "MOST_GRAPH", 100)  # far below this family's graph.json
    with made.path.open("rb") as file, pytest.raises(ArchiveError, match="larger than any"):
        read_graph(file, made.path.name)


def refusal(tmp_path: Path, family: dict[str, Any]) -> str:
    """Why a restore refuses this family: it checks what a save would (#4)."""
    backups = tmp_path / f"backups-{len(list(tmp_path.iterdir()))}"  # a new one each time
    made = write_archive(family, tmp_path / "data", backups)
    with made.path.open("rb") as file, pytest.raises(ArchiveError) as refused:
        read_graph(file, made.path.name)
    return str(refused.value)


def test_a_restore_checks_dates_places_loops_and_birth_parents(tmp_path: Path) -> None:
    date = archived()
    date["people"][0] |= {"birth_month": 2, "birth_day": 31}  # as #3 could leave one
    assert "Hassan bin Ismail's date of birth can't be read" in refusal(tmp_path, date)
    assert "February 1938 has no day 31" in refusal(tmp_path, date)

    between = archived()
    between["people"][2] |= {"death_qualifier": "between", "death_year": 1960}
    between["people"][2]["death_year_to"] = 1955
    assert "Yusof bin Hassan's date of death can't be read" in refusal(tmp_path, between)

    place = archived()
    place["people"][1] |= {"residence_town": "Kuantan", "residence_lat": 3.8}  # no longitude
    assert "where Mariam binti Salleh lives can't be read" in refusal(tmp_path, place)

    loop = archived()
    loop["people"].append({"id": ZUL, "full_name": "Azman bin Yusof"})
    loop["links"] += [
        {
            "type": "PARENT_OF",
            "source": parent,
            "target": child,
            "properties": {"id": f"00000000-0000-4000-8000-0000000000b{n}", "kind": "biological"},
        }
        for n, (parent, child) in enumerate(((YUSOF, ZUL), (ZUL, HASSAN)))
    ]
    assert (
        "a loop of parents: Hassan bin Ismail is Yusof bin Hassan's parent, Yusof bin Hassan is "
        "Azman bin Yusof's, and Azman bin Yusof is Hassan bin Ismail's"
    ) in refusal(tmp_path, loop)

    three = archived()
    three["relationship_kinds"][0]["blood"] = True
    three["people"].append({"id": "00000000-0000-4000-8000-000000000004", "full_name": "Daud"})
    three["links"].append({
        "type": "PARENT_OF",
        "source": "00000000-0000-4000-8000-000000000004",
        "target": YUSOF,
        "properties": {"id": "00000000-0000-4000-8000-0000000000a5", "kind": "biological"},
    })  # fmt: skip
    assert "Yusof bin Hassan has three birth parents" in refusal(tmp_path, three)

    fine = archived()
    fine["relationship_kinds"][0]["blood"] = True
    made = write_archive(fine, tmp_path / "data", tmp_path / "backups-fine")
    with made.path.open("rb") as file:
        assert len(read_graph(file, made.path.name)["people"]) == 3


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"id": "../../x"}, "Yusof bin Hassan"),
        ({"gender": "robot"}, "Yusof bin Hassan's record can't be read"),
        ({"birth_order": "first"}, "Yusof bin Hassan's record can't be read"),
        ({"living": "maybe"}, "Yusof bin Hassan's record can't be read"),
        ({"has_photo": True, "photo_version": "abc"}, "Yusof bin Hassan's record can't be read"),
        ({"notes": {"a": 1}}, "Yusof bin Hassan's record can't be read"),
        ({"full_name": ""}, "record can't be read"),
        ({"layout_x": "left", "layout_y": 0}, "where Yusof bin Hassan was put"),
        ({"layout_x": float("nan"), "layout_y": 0}, "where Yusof bin Hassan was put"),
    ],
)
def test_someone_the_app_couldnt_show_is_refused(changed: dict[str, Any], said: str) -> None:
    """Restored, one such person stops the whole tree from being shown."""
    family = archived()
    family["people"][2] |= changed
    if "id" in changed:
        for link in family["links"]:
            link["target"] = changed["id"] if link["target"] == YUSOF else link["target"]
    with pytest.raises(ArchiveError, match=said):
        restore._check_graph(family)


@pytest.mark.parametrize(
    "changed", [{"id": "not-an-id"}, {"status": "zzz"}, {"order": "z"}, {"order": 2**70}]
)
def test_a_link_the_app_couldnt_show_is_refused(changed: dict[str, Any]) -> None:
    family = archived()
    family["links"][0]["properties"] |= changed
    with pytest.raises(ArchiveError, match=r"link .* can't be read"):
        restore._check_graph(family)
