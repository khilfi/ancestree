"""Where everyone lives and was born, for the map; and, for someone
with no place of their own, what says where they live: whom they live with, whether
they've died, and their parents, birth parents first, with how each is their parent, so only
those they can live with are taken."""

from dataclasses import dataclass, field
from typing import Any

from neo4j import AsyncManagedTransaction as Tx

from ancestree.domain.person import LivesWith, PartialDate, Place
from ancestree.repo.mapping import date_from_props, place_from


@dataclass(frozen=True)
class Places:
    id: str
    lives: Place | None
    born: Place | None
    lives_with: LivesWith | None = None
    living: bool | None = None  # as set by hand
    born_on: PartialDate | None = None
    died_on: PartialDate | None = None
    # Each parent's places, dates and gender (unknown parents aside), with the kind of their
    # link.
    parents: tuple[tuple[dict[str, Any], str], ...] = field(default=())
    died: Place | None = None  # where they died


# What's read of each person: their places and dates as mapping.py names them. One list in one
# record, as graph.py reads them: a record each, with every property, took the driver longer
# than all the rest of the map's work.
_FIELDS = (
    "id",
    "gender",
    "living",
    "lives_with",
    "residence_town",
    "residence_state",
    "residence_country",
    "residence_address",
    "residence_district",
    "residence_postcode",
    "residence_lat",
    "residence_lon",
    "residence_exact",
    "birth_town",
    "birth_state",
    "birth_country",
    "birth_address",
    "birth_district",
    "birth_postcode",
    "birth_lat",
    "birth_lon",
    "birth_exact",
    "death_town",
    "death_state",
    "death_country",
    "death_address",
    "death_district",
    "death_postcode",
    "death_lat",
    "death_lon",
    "death_exact",
    "birth_year",
    "birth_month",
    "birth_day",
    "birth_qualifier",
    "birth_year_to",
    "birth_original_text",
    "death_year",
    "death_month",
    "death_day",
    "death_qualifier",
    "death_year_to",
    "death_original_text",
)


async def read_places(tx: Tx) -> list[Places]:
    """Everyone but unknown parents, in no particular order."""
    result = await tx.run(
        """
        MATCH (p:Person) WHERE NOT coalesce(p.placeholder, false)
        OPTIONAL MATCH (parent:Person)-[link:PARENT_OF]->(p)
        WHERE NOT coalesce(parent.placeholder, false)
        WITH p, parent, link
        ORDER BY coalesce(link.kind, 'biological') <> 'biological', link.id
        WITH p, collect([parent.id, coalesce(link.kind, 'biological')]) AS parents
        RETURN collect([[field IN $fields | p[field]], parents]) AS rows
        """,
        fields=list(_FIELDS),
    )
    answer = await result.single(strict=True)
    read = [
        (dict(zip(_FIELDS, values, strict=True)), parents) for values, parents in answer["rows"]
    ]
    people = {props["id"]: props for props, _ in read}
    return [
        Places(
            props["id"],
            place_from("residence", props),
            place_from("birth", props),
            props["lives_with"],
            props["living"],
            date_from_props("birth", props),
            date_from_props("death", props),
            tuple((people[parent], str(kind)) for parent, kind in parents if parent),
            died=place_from("death", props),
        )
        for props, parents in read
    ]


async def read_addresses(tx: Tx) -> list[tuple[str, dict[str, Place]]]:
    """Everyone's places with an address or a postcode, by id, each by its prefix
    ("residence", "birth", "death"): those a pin can be placed for from the address."""
    result = await tx.run(
        """
        MATCH (p:Person) WHERE NOT coalesce(p.placeholder, false)
          AND (p.residence_address IS NOT NULL OR p.residence_postcode IS NOT NULL
               OR p.birth_address IS NOT NULL OR p.birth_postcode IS NOT NULL
               OR p.death_address IS NOT NULL OR p.death_postcode IS NOT NULL)
        RETURN properties(p) AS props
        """
    )
    rows = []
    for row in await result.data():
        props = row["props"]
        owned = {
            prefix: place
            for prefix in ("residence", "birth", "death")
            if (place := place_from(prefix, props)) is not None
            and (place.address or place.postcode)
        }
        rows.append((str(props["id"]), owned))
    return rows
