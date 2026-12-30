"""Undo and redo."""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from io import BytesIO
from typing import Any, LiteralString

import httpx
import pytest
from neo4j import AsyncDriver
from PIL import Image

from ancestree.config import Settings
from ancestree.domain.map import MapPins
from ancestree.domain.requests import RelationshipCreate
from ancestree.repo.export import export_graph
from ancestree.services import relationships
from ancestree.services.context import Context, RuleError
from ancestree.services.history import History
from ancestree.storage.settings import (
    read_pins,
    read_tree_settings,
    write_pins,
    write_tree_settings,
)
from tests.integration.conftest import create_person, get_person, link, load_generated_family
from tests.timing import at_best

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

State = tuple[dict[str, Any], dict[str, Any], Any]


async def state(driver: AsyncDriver, settings: Settings) -> State:
    """The tree as undo sees it: people, links and the tree's settings. The time of each
    change isn't part of it, nor when a link restored from the Trash was made again."""
    graph = await export_graph(driver, settings.neo4j_database)
    people = {p["id"]: {k: v for k, v in p.items() if k != "updated_at"} for p in graph["people"]}
    links = {
        link["properties"]["id"]: (
            link["type"],
            link["source"],
            link["target"],
            {k: v for k, v in link["properties"].items() if k != "created_at"},
        )
        for link in graph["links"]
    }
    return people, links, await asyncio.to_thread(read_tree_settings, settings.data_dir)


async def history(client: httpx.AsyncClient) -> dict[str, Any]:
    view: dict[str, Any] = (await client.get("/api/history")).json()
    return view


async def ok(response: httpx.Response) -> dict[str, Any]:
    assert response.is_success, response.text
    return response.json() if response.content else {}


async def test_everything_undoes_and_redoes_step_by_step(
    client: httpx.AsyncClient, driver: AsyncDriver, settings: Settings
) -> None:
    states = [await state(driver, settings)]
    labels: list[str] = []

    async def step(call: Awaitable[httpx.Response]) -> dict[str, Any]:
        """Make one change, then note the tree and the step's label."""
        body = await ok(await call)
        states.append(await state(driver, settings))
        labels.append((await history(client))["undo"]["label"])
        return body

    hassan = await step(client.post("/api/persons", json={"full_name": "Hassan"}))
    mariam = await step(client.post("/api/persons", json={"full_name": "Mariam"}))
    yusof = await step(client.post("/api/persons", json={"full_name": "Yusof"}))
    h, m, y = hassan["person"]["id"], mariam["person"]["id"], yusof["person"]["id"]
    parent = await step(link(client, h, y, "parent"))
    await step(link(client, h, m, "spouse"))
    await step(client.put(f"/api/persons/{y}", json={"full_name": "Yusof", "birth_date": "1965"}))
    first = await step(
        client.post(
            f"/api/persons/{h}/relatives",
            json={"relation": "child", "person": {"full_name": "Aminah"}, "other_parent": m},
        )
    )
    second = await step(
        client.post(
            f"/api/persons/{h}/relatives",
            json={"relation": "child", "person": {"full_name": "Nor"}, "other_parent": m},
        )
    )
    order = [second["person"]["id"], first["person"]["id"]]
    await step(client.put(f"/api/persons/{h}/children/order", json={"child_ids": order}))
    umar = await step(client.post("/api/persons", json={"full_name": "Umar"}))
    hana = await step(client.post("/api/persons", json={"full_name": "Hana"}))
    await step(link(client, umar["person"]["id"], hana["person"]["id"], "sibling"))
    graph = (await client.get("/api/graph")).json()
    unknown = next(p["id"] for p in graph["people"] if p["placeholder"])
    await step(
        client.post(f"/api/persons/{unknown}/fill-in", json={"person": {"full_name": "Latif"}})
    )
    moved = [{"id": h, "x": 10.5, "y": 20.0}, {"id": y, "x": -30.0, "y": 40.0}]
    await step(client.put("/api/layout/positions", json={"positions": moved}))
    await step(client.delete("/api/layout/positions"))
    await step(client.put("/api/settings", json={"centre": h, "colours": "generation"}))
    entry = await step(client.delete(f"/api/persons/{m}"))
    await step(client.post(f"/api/trash/{entry['entry']}/restore"))
    await step(client.patch(f"/api/relationships/{parent['links'][0]['id']}", json={"swap": True}))
    await step(client.delete(f"/api/relationships/{parent['links'][0]['id']}"))

    assert labels[:3] == ["Add Hassan", "Add Mariam", "Add Yusof"]
    assert labels[3] == "Link Hassan and Yusof"
    assert "Move Mariam to the Trash" in labels
    assert labels[-1] == "Remove the link between Yusof and Hassan"  # swapped just before

    for n in range(len(labels), 0, -1):
        done = await ok(await client.post("/api/history/undo"))
        assert done["done"]["label"] == labels[n - 1]
        assert await state(driver, settings) == states[n - 1], labels[n - 1]
    assert (await history(client))["undo"] is None
    assert list((settings.data_dir / "people").iterdir()) == []  # every folder went too

    for n in range(1, len(labels) + 1):
        done = await ok(await client.post("/api/history/redo"))
        assert done["done"]["label"] == labels[n - 1]
        assert await state(driver, settings) == states[n], labels[n - 1]
    assert (await history(client))["redo"] is None
    # People brought back are whole again: their folder is written anew.
    assert (settings.data_dir / "people" / y / "person.json").exists()


def snapshot(settings: Settings, person_id: str) -> dict[str, Any]:
    path = settings.data_dir / "people" / person_id / "person.json"
    found: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return found


async def test_each_persons_folder_follows_undo_and_redo(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    h = (await create_person(client, "Hassan"))["id"]
    y = (await create_person(client, "Yusof"))["id"]
    await ok(await link(client, h, y, "parent"))

    await ok(await client.post("/api/history/undo"))
    assert snapshot(settings, y)["parents"] == []
    assert snapshot(settings, h)["child_groups"] == []

    await ok(await client.post("/api/history/redo"))
    assert [parent["id"] for parent in snapshot(settings, y)["parents"]] == [h]

    # Where someone sits isn't in their folder: taking a move back leaves it be.
    moved = {"positions": [{"id": h, "x": 1.0, "y": 2.0}]}
    await ok(await client.put("/api/layout/positions", json=moved))
    before = snapshot(settings, h)
    await ok(await client.post("/api/history/undo"))
    assert snapshot(settings, h) == before
    assert (await get_person(client, h))["updated_at"] == before["updated_at"]


async def test_rearranging_two_thousand_people_undoes_within_a_second(
    client: httpx.AsyncClient, driver: AsyncDriver, settings: Settings
) -> None:
    ids = await load_generated_family(driver, settings.neo4j_database, 2000)  # D10
    everyone = [{"id": pid, "x": float(n), "y": 0.0} for n, pid in enumerate(ids)]
    calls: dict[str, Callable[[], Awaitable[httpx.Response]]] = {
        "Rearrange": lambda: client.delete("/api/layout/positions"),
        "Undo": lambda: client.post("/api/history/undo"),
        "Redo": lambda: client.post("/api/history/redo"),
    }

    async def one_round() -> dict[str, float]:
        """Everyone placed, then each call timed: every round does the same work."""
        await ok(await client.put("/api/layout/positions", json={"positions": everyone}))
        took: dict[str, float] = {}
        for name, call in calls.items():
            started = time.perf_counter()
            await ok(await call())
            took[name] = time.perf_counter() - started
        return took

    # A first round warms up the query plans, as the tests of loading and of relationships do:
    # Neo4j works out a query's plan the first time it's run, which made the first Undo take
    # 0.8 to 1.1 s, four times what each takes after: 0.2 to 0.3 s, as when this was written.
    await one_round()
    # Then each at its fastest over up to three rounds, stopping once each has been within the
    # second, as tests/timing.py does: a PC busy with other things, such as other runs of the
    # checks, only ever makes a round slower, and a real slowdown makes every round slow.
    timings: dict[str, list[float]] = {name: [] for name in calls}
    for _ in range(3):
        for name, took in (await one_round()).items():
            timings[name].append(took)
        if all(min(each) < 1.0 for each in timings.values()):
            break

    for name, each in timings.items():
        assert min(each) < 1.0, f"{name} took {at_best(each)}"
    assert (await history(client))["undo"]["label"] == "Rearrange"


async def test_undo_is_refused_if_what_it_changed_was_changed_another_way(
    client: httpx.AsyncClient, driver: AsyncDriver, settings: Settings
) -> None:
    siti = await create_person(client, "Siti")
    await ok(await client.put(f"/api/persons/{siti['id']}", json={"full_name": "Siti Aminah"}))
    # Changed outside the app, e.g. from the command line.
    await driver.execute_query(
        "MATCH (p:Person {id: $id}) SET p.full_name = 'Siti Hajar'",
        id=siti["id"],
        database_=settings.neo4j_database,
    )

    refused = await client.post("/api/history/undo")

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "cant_undo"
    assert "Siti Aminah has changed since" in refused.json()["detail"]["message"]
    assert (await get_person(client, siti["id"]))["full_name"] == "Siti Hajar"
    assert await history(client) == {"undo": None, "redo": None}  # nothing older either


@pytest.mark.parametrize(
    ("last", "since", "why"),
    [
        ("add", "MATCH (p:Person {id: $zul}) DETACH DELETE p", "Zul has changed since"),
        (
            "add",
            "MATCH (z:Person {id: $zul}), (h:Person {id: $hassan})"
            " CREATE (h)-[:PARENT_OF {id: 'made-since', kind: 'biological'}]->(z)",
            "linked to others since",
        ),
        ("link", "MATCH ()-[r:PARENT_OF {id: $link}]->() DELETE r", "a link it changed"),
        ("kind", "MATCH ()-[r:PARENT_OF {id: $link}]->() SET r.kind = 'step'", "a link it changed"),
        (
            "kind",
            "MATCH (a)-[r:PARENT_OF {id: $link}]->(b) CREATE (b)-[s:PARENT_OF]->(a)"
            " SET s = properties(r) DELETE r",
            "a link it changed",
        ),
        (
            "unlink",
            "MATCH (k:RelationshipKind {key: 'adoptive'}) DELETE k",
            "'adoptive' has been deleted",
        ),
        (
            "unlink",
            "MATCH (z:Person {id: $zul}), (h:Person {id: $hassan})"
            " CREATE (z)-[:PARENT_OF {id: 'made-since', kind: 'biological'}]->(h)",
            "breaks a rule",
        ),
    ],
    ids=["person gone", "linked since", "link gone", "kind", "turned round", "kind gone", "loop"],
)
async def test_undo_changes_nothing_once_the_tree_changed_another_way(
    client: httpx.AsyncClient,
    driver: AsyncDriver,
    settings: Settings,
    last: str,
    since: LiteralString,
    why: str,
) -> None:
    """Each step undone where what it touched isn't as it left it: refused whole, the reason
    said, and the tree left as that other change made it."""
    hassan = await create_person(client, "Hassan", gender="male")
    zul = await create_person(client, "Zul", gender="male")
    found = {"hassan": hassan["id"], "zul": zul["id"], "link": ""}
    if last != "add":
        kind = "adoptive" if last == "unlink" else "biological"
        made = await ok(await link(client, hassan["id"], zul["id"], "parent", kind=kind))
        found["link"] = made["links"][0]["id"]
    path = f"/api/relationships/{found['link']}"
    if last == "kind":
        await ok(await client.patch(path, json={"kind": "adoptive"}))
    elif last == "unlink":
        await ok(await client.delete(path))
    await driver.execute_query(since, found, database_=settings.neo4j_database)
    before = await state(driver, settings)

    refused = await client.post("/api/history/undo")

    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "cant_undo")
    assert why in refused.json()["detail"]["message"]
    assert await state(driver, settings) == before
    assert await history(client) == {"undo": None, "redo": None}


async def test_undo_is_refused_if_the_colours_or_the_map_were_changed_another_way(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    """As by a program of its own, or a backup's settings put back by hand: they stay."""
    await ok(await client.put("/api/settings", json={"colours": "generation"}))
    now = await asyncio.to_thread(read_tree_settings, settings.data_dir)
    changed = now.model_copy(update={"colours": "off"})
    await asyncio.to_thread(write_tree_settings, settings.data_dir, changed)

    refused = await client.post("/api/history/undo")

    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "cant_undo")
    assert await asyncio.to_thread(read_tree_settings, settings.data_dir) == changed

    pin = {"town": "Kampung Contoh", "state": "Kelantan", "lat": 5.9, "lon": 102.1}
    await ok(await client.put("/api/places/pins", json=pin))
    moved = MapPins.model_validate({"pins": [{**pin, "lat": 5.8}]})
    await asyncio.to_thread(write_pins, settings.data_dir, moved)

    refused = await client.post("/api/history/undo")

    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "cant_undo")
    assert await asyncio.to_thread(read_pins, settings.data_dir) == moved


async def test_adding_someone_who_now_has_a_photo_cant_be_undone(
    client: httpx.AsyncClient,
) -> None:
    zul = await create_person(client, "Zul")
    picture = BytesIO()
    Image.new("RGB", (300, 300), (10, 90, 160)).save(picture, "PNG")
    files = {"file": ("z.png", picture.getvalue(), "image/png")}
    await ok(await client.put(f"/api/persons/{zul['id']}/photo", files=files))

    refused = await client.post("/api/history/undo")

    assert refused.status_code == 409
    assert (await get_person(client, zul["id"]))["photo_version"]  # still there, photo too


async def test_a_new_change_ends_what_could_be_redone(client: httpx.AsyncClient) -> None:
    await create_person(client, "Rahman")
    await ok(await client.post("/api/history/undo"))
    assert (await history(client))["redo"]["label"] == "Add Rahman"

    await create_person(client, "Latif")

    assert await history(client) == {
        "undo": {**(await history(client))["undo"], "label": "Add Latif"},
        "redo": None,
    }


async def test_undo_says_when_theres_nothing_or_something_newer(client: httpx.AsyncClient) -> None:
    nothing = await client.post("/api/history/undo")
    assert (nothing.status_code, nothing.json()["detail"]["code"]) == (409, "nothing")

    await create_person(client, "Hana")
    newer = await client.post("/api/history/undo", params={"step": "an-older-one"})

    assert (newer.status_code, newer.json()["detail"]["code"]) == (409, "not_latest")
    step = (await history(client))["undo"]["id"]
    assert (await client.post("/api/history/undo", params={"step": step})).is_success


async def test_restoring_a_backup_ends_the_history(client: httpx.AsyncClient) -> None:
    await create_person(client, "Umar")
    made = await ok(await client.post("/api/exports", json={"format": "archive"}))
    await create_person(client, "Aishah")
    await create_person(client, "Latif")
    await ok(await client.post("/api/history/undo"))  # Latif, to redo
    now = await history(client)
    assert (now["undo"]["label"], now["redo"]["label"]) == ("Add Aishah", "Add Latif")

    await ok(await client.post(f"/api/backups/{made['name']}/restore"))

    assert await history(client) == {"undo": None, "redo": None}


async def test_what_changes_nothing_is_no_step_and_leaves_what_can_be_redone(
    client: httpx.AsyncClient,
) -> None:
    """Saved again as it is, a detail, a setting or a place on the map changes nothing: a step
    of nothing would be what Undo undoes, and the change just undone couldn't be redone."""
    latif = await create_person(client, "Latif", occupation="Teacher")
    pin = {"town": "Kampung Contoh", "state": "Kelantan", "lat": 5.9, "lon": 102.1}
    await ok(await client.put("/api/places/pins", json=pin))
    settings = (await client.get("/api/settings")).json()
    await create_person(client, "Rahman")
    await ok(await client.post("/api/history/undo"))
    before = await history(client)
    assert (before["undo"]["label"], before["redo"]["label"]) == (
        "Put Kampung Contoh on the map",
        "Add Rahman",
    )

    same = {"full_name": "Latif", "occupation": "Teacher"}
    await ok(await client.put(f"/api/persons/{latif['id']}", json=same))
    assert await history(client) == before
    await ok(await client.put("/api/settings", json=settings))
    assert await history(client) == before
    await ok(await client.put("/api/places/pins", json=pin))
    assert await history(client) == before


async def test_the_newest_steps_are_kept_and_the_oldest_go(
    driver: AsyncDriver, settings: Settings
) -> None:
    ctx = Context(driver, settings.neo4j_database, settings.data_dir)
    steps = History(limit=2)
    for colours in ("generation", "closeness", "off"):
        async with steps.settings_change(ctx) as step:
            now = await asyncio.to_thread(read_tree_settings, ctx.data_dir)
            changed = now.model_copy(update={"colours": colours})
            await asyncio.to_thread(write_tree_settings, ctx.data_dir, changed)
            step.label = colours

    assert [(await steps.undo(ctx)).label for _ in range(2)] == ["off", "closeness"]
    assert (await asyncio.to_thread(read_tree_settings, ctx.data_dir)).colours == "generation"
    with pytest.raises(RuleError, match="nothing to undo"):
        await steps.undo(ctx)


async def test_undo_never_takes_out_someone_who_was_there_before_the_step(
    client: httpx.AsyncClient, driver: AsyncDriver, settings: Settings
) -> None:
    """Linked by a change that didn't say it would touch them, they're first seen after it: by
    when they were added, they aren't someone it added, whom Undo takes out."""
    siti = await create_person(client, "Siti", gender="female")
    ali = await create_person(client, "Ali", gender="male")
    ctx = Context(driver, settings.neo4j_database, settings.data_dir)
    steps = History()
    async with steps.change(ctx, [siti["id"]]) as change:
        await relationships.create_relationship(
            ctx, RelationshipCreate(person_a=siti["id"], person_b=ali["id"], a_is="spouse")
        )
        change.label = "Link Siti and Ali"

    await steps.undo(ctx)

    assert (await get_person(client, siti["id"]))["spouses"] == []
    assert (await get_person(client, ali["id"]))["full_name"] == "Ali"
