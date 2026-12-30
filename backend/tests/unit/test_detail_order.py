"""A person's details, whatever order the database hands their relatives back in: a restore
changes it, and each of a family's computers has its own."""

from random import Random
from typing import Any

from ancestree.services.detail import build_detail
from tests.kinship_fixtures import KINDS


def person(pid: int, name: str, gender: str = "unknown") -> dict[str, Any]:
    """Everyone was added at once, as an import adds them, and nobody's birth is known."""
    return {"id": f"{pid:032x}", "full_name": name, "gender": gender, "created_at": "2026-01-01"}


def link(number: int, **props: Any) -> dict[str, Any]:
    return {"id": f"{number:032x}", **props}


def parents(*rows: tuple[dict[str, Any], str]) -> list[dict[str, Any]]:
    return [{"id": parent["id"], "kind": kind} for parent, kind in rows]


ALI, FATHER, MOTHER, SECOND = (
    person(1, "Ali", "male"),
    person(2, "Ahmad", "male"),
    person(3, "Aminah", "female"),
    person(4, "Aminah", "female"),
)
WIFE, NAMESAKE = person(5, "Siti", "female"), person(6, "Siti", "female")
BIRTH, ADOPTIVE, FOSTER = "biological", "adoptive", "foster"


def shuffled(rng: Random, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    inner = [
        {k: rng.sample(v, len(v)) if isinstance(v, list) else v for k, v in row.items()}
        for row in rows
    ]
    return rng.sample(inner, len(inner))


def test_relatives_come_in_one_order_whatever_order_the_database_gives() -> None:
    up = [
        {"person": FATHER, "link": link(21, kind=BIRTH)},
        {"person": MOTHER, "link": link(22, kind=BIRTH)},
    ]
    both = parents((FATHER, BIRTH), (MOTHER, BIRTH))
    half = parents((FATHER, BIRTH), (SECOND, BIRTH))
    mixed = parents((FATHER, ADOPTIVE), (MOTHER, FOSTER))
    siblings = [
        {
            "person": person(n, name),
            "parents": theirs,
            "shared": [
                {"id": row["id"], "mine": BIRTH, "theirs": row["kind"]}
                for row in theirs
                if row["id"] != SECOND["id"]
            ],
        }
        for n, name, theirs in (
            *((n, f"Full {n}", both) for n in (31, 32, 33)),
            *((n, "Half", half) for n in (34, 35)),
            *((n, "By law", mixed) for n in (36, 37)),
        )
    ]
    adoptive = parents((ALI, ADOPTIVE), (WIFE, ADOPTIVE), (NAMESAKE, ADOPTIVE))
    children = [
        {"person": person(n, f"Child {n}"), "link": link(n + 100, kind=kind), "parents": theirs}
        for n, kind, theirs in (
            (41, BIRTH, parents((ALI, BIRTH), (WIFE, BIRTH))),
            (42, BIRTH, parents((ALI, BIRTH), (NAMESAKE, BIRTH))),
            (43, BIRTH, parents((ALI, BIRTH))),
            (44, ADOPTIVE, adoptive),
            (45, ADOPTIVE, adoptive),
        )
    ]
    spouses = [
        {"person": WIFE, "link": link(51, status="married")},
        {"person": NAMESAKE, "link": link(52, status="married")},
    ]
    others = {row["id"]: row for row in (WIFE, NAMESAKE)}

    first = build_detail(ALI, KINDS, up, spouses, children, siblings, others)
    assert len(first.siblings) == 7
    assert len(first.child_groups) == 4
    rng = Random(1)  # noqa: S311 - an order to try, no secret
    for _ in range(50):
        again = build_detail(
            ALI,
            KINDS,
            shuffled(rng, up),
            shuffled(rng, spouses),
            shuffled(rng, children),
            shuffled(rng, siblings),
            others,
        )
        assert again == first
