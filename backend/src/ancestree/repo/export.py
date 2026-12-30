"""Reading everything, as raw properties, for backups and exports."""

from datetime import datetime
from typing import Any, LiteralString

from neo4j import READ_ACCESS, AsyncDriver, RoutingControl

# How often to read again while the links change as they're read: each time only if a change was
# saved in that very moment.
_TRIES = 20


async def last_change(driver: AsyncDriver, database: str) -> frozenset[str]:
    """The mark of the last change saved in the database, whoever made it: the bookmark Neo4j
    gives a reader. The same mark again means nothing was saved between the two. Told in one
    small question, where reading everyone takes over a second in a family of 2,000."""
    async with driver.session(database=database, default_access_mode=READ_ACCESS) as session:
        await (await session.run("RETURN 1")).consume()
        return frozenset((await session.last_bookmarks()).raw_values)


async def made_at(driver: AsyncDriver, database: str) -> datetime | None:
    """When the database was made: when its first migration was applied. None once a backup was
    restored into it, as the family in it is then one someone chose."""
    records, _, _ = await driver.execute_query(
        """
        MATCH (m:Migration) WHERE NOT EXISTS { MATCH (:Restore) }
        RETURN min(m.applied_at) AS made
        """,
        database_=database,
        routing_=RoutingControl.READ,
    )
    made = records[0]["made"]
    return made.to_native() if made is not None else None


async def export_graph(driver: AsyncDriver, database: str) -> dict[str, Any]:
    """Everyone, every link and every kind, as they were together. Each query sees what's been
    saved by then, so with someone added between two of them, a link could be to someone who
    isn't among the people: a backup of that could never be restored. So it's read again."""

    async def rows(query: LiteralString) -> list[dict[str, Any]]:
        records, _, _ = await driver.execute_query(
            query, database_=database, routing_=RoutingControl.READ
        )
        return [record.data() for record in records]

    for _ in range(_TRIES):
        before = await rows(
            "MATCH (:Person)-[r:PARENT_OF|SPOUSE_OF]->(:Person) RETURN r.id AS id ORDER BY r.id"
        )
        people = await rows("MATCH (p:Person) RETURN properties(p) AS person ORDER BY p.id")
        links = await rows(
            """
            MATCH (a:Person)-[r:PARENT_OF|SPOUSE_OF]->(b:Person)
            RETURN type(r) AS type, a.id AS source, b.id AS target, properties(r) AS properties
            ORDER BY r.id
            """
        )
        # The same links before the people were read and after: so everyone in them was there.
        if [row["id"] for row in before] == [link["properties"].get("id") for link in links]:
            break
    kinds = await rows(
        "MATCH (k:RelationshipKind) RETURN properties(k) AS kind ORDER BY k.sort_order, k.key"
    )
    schema = await rows("MATCH (m:Migration) RETURN max(m.version) AS version")
    return {
        "schema_version": schema[0]["version"],
        "people": [row["person"] for row in people],
        "links": links,
        "relationship_kinds": [row["kind"] for row in kinds],
    }
