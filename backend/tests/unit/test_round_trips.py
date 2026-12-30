"""Nothing of a family is lost on the way out and back in: any family at all, made up by
Hypothesis, through the spreadsheet and through a backup."""

import json
import string
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ancestree.domain.person import DateQualifier, Gender, PartialDate, Person, Place
from ancestree.domain.relationship import SpouseStatus
from ancestree.exchange.backup import write_archive
from ancestree.exchange.family import FamilyData, Member, ParentRow, SpouseRow
from ancestree.exchange.restore import _stage
from ancestree.exchange.spreadsheet import ENCODING, VERSIONED, shown, write_people_csv
from ancestree.importing.matching import Tree, plan_sheet
from ancestree.importing.sheet import read_sheet
from ancestree.repo.mapping import person_to_props
from ancestree.services.detail import is_living
from tests.unit.export_family import KINDS

# What people type, and what Excel, a CSV or a formula would trip over.
_ODD = (
    "=+-@'\"\t,;()&/\\|.:" + "éßñÅİı" + "حسن بنت" + "李小龍" + "👵🏽" + "e\u0301\u202e\u200d\ufeff"
)
_LETTERS = st.sampled_from(string.ascii_letters + string.digits + " " + _ODD)


def _kept(text: str) -> str:
    """As the form keeps what's typed: on one line, without spaces around it."""
    return " ".join(text.split())


text = st.text(_LETTERS, min_size=1, max_size=20).map(_kept).filter(bool)
# A name in "Parents" and the like ends at a ";" or a bracket, so those are kept to details.
names = st.lists(
    st.text(string.ascii_lowercase + "éñحسن李 '-", min_size=2, max_size=12).map(_kept).filter(bool),
    min_size=1,
    max_size=7,
)


@st.composite
def dates(draw: st.DrawFn) -> PartialDate:
    year = draw(st.integers(1000, 2026))
    if draw(st.integers(0, 4)) == 0:
        return PartialDate(
            year=year,
            year_to=year + draw(st.integers(0, 40)),
            qualifier=DateQualifier.BETWEEN,
        )
    month = draw(st.none() | st.integers(1, 12))
    day = draw(st.none() | st.integers(1, 28)) if month else None
    qualifier = draw(st.sampled_from([q for q in DateQualifier if q is not DateQualifier.BETWEEN]))
    return PartialDate(year=year, month=month, day=day, qualifier=qualifier)


places = st.sampled_from(
    [
        Place(town="Kota Bharu", state="Kelantan", country="Malaysia"),
        Place(town="Gemas", state="Negeri Sembilan", country="Malaysia"),
        Place(state="Perak", country="Malaysia"),
        Place(country="Indonesia"),
        Place(town="London", country="United Kingdom"),
    ]
)


@st.composite
def families(draw: st.DrawFn) -> FamilyData:
    people: dict[str, Member] = {}
    ids = []
    for number, name in enumerate(draw(names)):
        ids.append(str(UUID(int=(7 << 76) | (2 << 62) | (number + 1))))
        person = Person(
            id=UUID(ids[-1]),
            # Told apart by their number: two of one name are asked about, not guessed.
            full_name=f"{name} bin {string.ascii_uppercase[number] * 4}",
            nickname=draw(st.none() | text),
            title=draw(st.none() | text),
            name_jawi=draw(st.none() | text),
            gender=draw(st.sampled_from(Gender)),
            birth_date=draw(st.none() | dates()),
            birth_place=draw(st.none() | places),
            burial_place=draw(st.none() | text),
            residence=draw(st.none() | places),
            living=draw(st.none() | st.booleans()),
            occupation=draw(st.none() | text),
            notes=draw(st.none() | text),
        )
        people[ids[-1]] = Member(person=person, added=f"{number:03d}")
    parents, spouses, linked = [], [], set()
    for child in range(1, len(ids)):  # parents before their children, so never a loop
        for parent in draw(st.sets(st.integers(0, child - 1), max_size=2)):
            linked.add((parent, child))
            kind = draw(st.sampled_from(sorted(KINDS)))
            parents.append(ParentRow(ids[parent], ids[child], kind))
        if (child - 1, child) not in linked and draw(st.booleans()):
            status = draw(st.sampled_from([SpouseStatus.MARRIED, SpouseStatus.DIVORCED]))
            spouses.append(SpouseRow(ids[child - 1], ids[child], status, 1))
    return FamilyData(people, parents, spouses, dict(KINDS))


def _details(person: Any) -> dict[str, str]:
    living = person.living
    return {
        name: shown(living if name == "living" else getattr(person, name)) for _, name in VERSIONED
    }


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(families())
def test_a_familys_spreadsheet_brings_it_all_back_into_an_empty_tree(family: FamilyData) -> None:
    sheet = read_sheet(write_people_csv(family).encode(ENCODING))

    plan = plan_sheet(sheet, Tree([], [], KINDS), {})

    assert plan.left_out == []
    was = {
        member.person.full_name: _details(member.person)
        | {"living": shown(is_living(member.person))}
        for member in family.members.values()
    }
    assert {new.data.full_name: _details(new.data) for new in plan.people} == was
    name = {new.key: new.data.full_name for new in plan.people}
    links = {
        (link.type, *_pair(link.type, name[link.a[1]], name[link.b[1]]), _what(link))
        for link in plan.links
    }
    full = {pid: member.person.full_name for pid, member in family.members.items()}
    assert links == {("parent", full[r.parent], full[r.child], r.kind) for r in family.parents} | {
        ("spouse", *_pair("spouse", full[s.a], full[s.b]), s.status.value) for s in family.spouses
    }


def _pair(link: str, a: str, b: str) -> tuple[str, ...]:
    return tuple(sorted((a, b))) if link == "spouse" else (a, b)


def _what(link: Any) -> str:
    return str(link.kind if link.type == "parent" else link.status.value)


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(families())
def test_a_familys_own_spreadsheet_changes_nothing(family: FamilyData) -> None:
    people = [person_to_props(member.person) for member in family.members.values()]
    links = [{"type": "parent", "source": r.parent, "target": r.child} for r in family.parents]
    links += [{"type": "spouse", "source": s.a, "target": s.b} for s in family.spouses]
    sheet = read_sheet(write_people_csv(family).encode(ENCODING))

    plan = plan_sheet(sheet, Tree(people, links, KINDS), {})

    assert (plan.changes, plan.differences, plan.questions, plan.left_out) == ([], [], [], [])


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(families(), st.lists(st.binary(max_size=200), max_size=4))
def test_a_backup_holds_a_family_to_the_letter(family: FamilyData, files: list[bytes]) -> None:
    graph: dict[str, Any] = {
        "schema_version": 1,
        "people": [person_to_props(member.person) for member in family.members.values()],
        "links": [
            {
                "type": "PARENT_OF",
                "source": row.parent,
                "target": row.child,
                "properties": {"id": str(UUID(int=number + 1)), "kind": row.kind},
            }
            for number, row in enumerate(family.parents)
        ],
        "relationship_kinds": [{"key": key, "blood": kind.blood} for key, kind in KINDS.items()],
    }
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        data, staged = Path(folder) / "data", Path(folder) / "staged"
        for number, (pid, content) in enumerate(zip(family.members, files, strict=False)):
            path = data / "people" / pid / f"document-{number}.bin"
            path.parent.mkdir(parents=True)
            path.write_bytes(content)
        made = write_archive(graph, data, Path(folder) / "backups")

        back, _ = _stage(made.path, staged)

        assert back == json.loads(json.dumps(graph, default=str))
        assert _held(staged / "people") == _held(data / "people")


def _held(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }
