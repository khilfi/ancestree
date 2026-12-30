"""A long random life of a family: hundreds of small changes in any order, some that can't be
done, with Undo and Redo among them, and a look after each at what must always hold.

After each step: a change refused changed nothing; Undo gives back exactly what was there before
the step it takes back, and Redo exactly what was there after; the family keeps its own rules;
nobody is both in the tree and in the Trash; and every folder on disk is someone's, with a
person.json that says who they are and whom they're linked to as the tree has it. Now and then the
family is backed up and restored, into an emptied database, and every answer the app gives must be
the same as before.

Each life is the same every time, of made-up people. Here, one short one; for more, by hand:
`ANCESTREE_LIVES=100:40` lives the forty from the 100th, `ANCESTREE_LIFE_STEPS=700` says how long
each is, and `ANCESTREE_LIFE_SAY=1` prints each step as it's taken (with pytest's `-s`)."""

from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import os
import random
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from neo4j import AsyncDriver
from PIL import Image

from ancestree.config import Settings
from ancestree.domain import exports
from ancestree.exchange.records import in_link_order, person_record
from ancestree.main import create_app
from ancestree.repo.export import export_graph
from ancestree.repo.graph import read_family
from ancestree.repo.imports import read_tree
from ancestree.services import returns
from ancestree.services.biography import biography_from
from ancestree.services.context import Context, RuleError, read
from ancestree.services.detail import Everyone
from ancestree.storage import biography as stories
from ancestree.storage.files import read_trash_item
from ancestree.storage.settings import read_pins, read_tree_settings
from tests.integration.test_changes_brought_in import Relative, webp

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

# The 154th does most of what can be done in its sixty steps: a relative's changes in and taken
# back, a spreadsheet, the Trash and back, an unknown parent filled in, a backup restored.
FIRST, LIVES = (int(part) for part in os.environ.get("ANCESTREE_LIVES", "154:1").split(":"))
STEPS = int(os.environ.get("ANCESTREE_LIFE_STEPS", "60"))
SAY = os.environ.get("ANCESTREE_LIFE_SAY") == "1"

MEN = ("Ahmad", "Hassan", "Ismail", "Yusof", "Rosli", "Daud", "Omar", "Latif", "Karim", "Zaid")
WOMEN = ("Siti", "Aminah", "Halimah", "Nor", "Mariam", "Fatimah", "Zainab", "Rokiah", "Aina")
PLACES: tuple[dict[str, Any] | None, ...] = (
    {"town": "Kota Bharu", "state": "Kelantan"},
    {"town": "Ipoh", "state": "Perak"},
    {"town": "Muar", "state": "Johor"},
    {"town": "Klang", "state": "Selangor", "address": "12 Jalan Contoh", "postcode": "41000"},
    {"town": "Klang", "state": "Selangor", "address": "12 Jalan Contoh"},
    {"town": "Kampung Contoh Hilir", "state": "Perak"},  # nowhere: for a pin
    {"town": "Singapore", "country": "Singapore"},
    {"state": "Pahang"},
    None,
)
GIVEN = (
    "full_name",
    "nickname",
    "title",
    "name_jawi",
    "gender",
    "birth_place",
    "burial_place",
    "residence",
    "lives_with",
    "living",
    "occupation",
    "notes",
)

# What person.json says that follows from others' details: as it was at their own last change.
OTHERS = ("updated_at", "siblings", "sibling_position", "residence_at_parents", "parents_apart")

State = dict[tuple[str, ...], str]
Done = httpx.Response | str | None


class BrokenError(AssertionError):
    """Something that must hold doesn't."""


@dataclass
class Taken:
    """A step Undo knows, and all there was before and after it."""

    label: str
    before: State
    after: State


@dataclass
class Life:
    client: httpx.AsyncClient
    app: Any
    ctx: Context
    number: int
    random: random.Random = field(default_factory=random.Random)
    undo: list[Taken] = field(default_factory=list)
    redo: list[Taken] = field(default_factory=list)
    told: list[str] = field(default_factory=list)
    counted: Counter[str] = field(default_factory=Counter)
    sendings: list[Relative] = field(default_factory=list)
    gone_links: list[str] = field(default_factory=list)
    graph: dict[str, Any] = field(default_factory=dict)
    odd: list[str] = field(default_factory=list)  # Undo or Redo refused with nothing in its way
    now: State = field(default_factory=dict)
    view: str | None = None  # the step Undo offered, last

    # --- What there is ------------------------------------------------------------------------

    async def look(self) -> State:
        """All of it, flat: each detail of everyone, every link, their files, the Trash, the
        settings and the kinds. When something was last changed isn't anyone's to undo."""
        graph = json.loads(
            json.dumps(await export_graph(self.ctx.driver, self.ctx.database), default=str)
        )
        self.graph = graph
        state: State = {}
        for person in graph["people"]:
            for name, value in person.items():
                if name != "updated_at" and value is not None:
                    state["person", person["id"], name] = json.dumps(value)
        for link in graph["links"]:
            props = link["properties"]
            state["link", props["id"], "ends"] = " ".join(
                (link["type"], link["source"], link["target"])
            )
            for name, value in props.items():
                if name != "updated_at" and value is not None:
                    state["link", props["id"], name] = json.dumps(value)
        for kind in graph["relationship_kinds"]:
            state["kind", kind["key"], ""] = json.dumps(kind, sort_keys=True)
        root = self.ctx.data_dir / "people"
        for path in root.rglob("*"):
            if path.is_file() and path.name not in ("person.json", "journal.json"):
                place = path.relative_to(root).as_posix()
                state["file", place.split("/")[0], place] = _sum(path.read_bytes())
        for entry in sorted((self.ctx.data_dir / "trash").iterdir()):
            tombstone = read_trash_item(self.ctx.data_dir, entry.name).tombstone
            pid = tombstone["person"]["id"]
            if ("trash", pid, "") in state:
                raise BrokenError(f"{tombstone['person']['full_name']} is in the Trash twice")
            kept = {
                "person": {k: v for k, v in tombstone["person"].items() if k != "updated_at"},
                "links": sorted(link["props"]["id"] for link in tombstone["links"]),
                "unknown": sorted(parent["id"] for parent in tombstone.get("unknown_parents", ())),
                "files": sorted(
                    (path.relative_to(entry).as_posix(), _sum(path.read_bytes()))
                    for path in (entry / "files").rglob("*")
                    if path.is_file() and path.name not in ("person.json", "journal.json")
                ),
            }
            state["trash", pid, ""] = json.dumps(kept, sort_keys=True)
        tree, pins = read_tree_settings(self.ctx.data_dir), read_pins(self.ctx.data_dir)
        state["settings", "tree", ""] = tree.model_dump_json()
        state["settings", "pins", ""] = pins.model_dump_json()
        return state

    def people(self, *, unknown: bool = False) -> list[dict[str, Any]]:
        return [p for p in self.graph["people"] if bool(p.get("placeholder")) == unknown]

    def links(self, kind: str | None = None) -> list[dict[str, Any]]:
        return [link for link in self.graph["links"] if kind is None or link["type"] == kind]

    def anyone(self) -> dict[str, Any]:
        found: dict[str, Any] = self.random.choice(self.people())
        return found

    def name(self) -> tuple[str, str]:
        woman = self.random.random() < 0.5
        first = self.random.choice(WOMEN if woman else MEN)
        father = self.random.choice(MEN)
        return f"{first} {'binti' if woman else 'bin'} {father}", "female" if woman else "male"

    def date(self) -> dict[str, Any] | str | None:
        year = self.random.randint(1900, 2024)
        return self.random.choice(
            [
                None,
                {"year": year},
                {"year": year, "month": self.random.randint(1, 12)},
                {"year": year, "month": self.random.randint(1, 12), "day": 9},
                f"c. {year}",
                f"{year}-{year + 5}",
            ]
        )

    def someone_new(self) -> dict[str, Any]:
        name, gender = self.name()
        if self.random.random() < 0.15:
            gender = "unknown"
        given: dict[str, Any] = {"full_name": name, "gender": gender}
        if self.random.random() < 0.6:
            given["birth_date"] = self.date()
        if self.random.random() < 0.3:
            given["birth_place"] = self.random.choice(PLACES)
        if self.random.random() < 0.3:
            given["residence"] = self.random.choice(PLACES)
        if self.random.random() < 0.2:
            given["death_date"] = self.date()
        return given

    def kind(self) -> str:
        keys = [k["key"] for k in self.graph["relationship_kinds"]]
        found: str = "biological" if self.random.random() < 0.75 else self.random.choice(keys)
        return found

    # --- What's done --------------------------------------------------------------------------

    async def add_person(self) -> Done:
        return await self.client.post("/api/persons", json=self.someone_new())

    async def add_relative(self) -> Done:
        person = self.anyone()
        body: dict[str, Any] = {
            "relation": self.random.choice(("parent", "child", "child", "spouse", "sibling")),
            "person": self.someone_new(),
            "kind": self.kind(),
        }
        if body["relation"] == "child" and self.random.random() < 0.6:
            spouses = [
                link["target"] if link["source"] == person["id"] else link["source"]
                for link in self.links("SPOUSE_OF")
                if person["id"] in (link["source"], link["target"])
            ]
            body["other_parent"] = self.random.choice(spouses) if spouses else self.anyone()["id"]
        return await self.client.post(f"/api/persons/{person['id']}/relatives", json=body)

    async def link(self) -> Done:
        a, b = self.anyone(), self.anyone()
        body: dict[str, Any] = {
            "person_a": a["id"],
            "person_b": b["id"],
            "a_is": self.random.choice(("parent", "child", "spouse", "spouse", "sibling")),
            "kind": self.kind(),
            "status": self.random.choice(("married", "married", "divorced", "widowed")),
        }
        answer = await self.client.post("/api/relationships", json=body)
        detail = answer.json().get("detail") if answer.status_code == 409 else None
        if detail and detail["code"] == "choose_shared_parents":
            wanted = [c["id"] for c in detail["candidates"]]
            self.random.shuffle(wanted)
            body["shared_parents"] = wanted[: self.random.randint(1, len(wanted))]
            answer = await self.client.post("/api/relationships", json=body)
        return answer

    async def unlink(self) -> Done:
        if not self.links():
            return "no links"
        link = self.random.choice(self.links())["properties"]["id"]
        self.gone_links.append(link)
        return await self.client.delete(f"/api/relationships/{link}")

    async def change_link(self) -> Done:
        if not self.links():
            return "no links"
        link = self.random.choice(self.links())
        if link["type"] == "SPOUSE_OF":
            body: dict[str, Any] = {
                "status": self.random.choice(("married", "divorced", "widowed"))
            }
        elif self.random.random() < 0.3:
            body = {"swap": True}
        else:
            body = {"kind": self.random.choice(self.graph["relationship_kinds"])["key"]}
        return await self.client.patch(f"/api/relationships/{link['properties']['id']}", json=body)

    async def order(self) -> Done:
        parents = [p for p in self.people() if len(self.children(p["id"])) > 1]
        if not parents:
            return "nobody with children"
        parent = self.random.choice(parents)
        detail = (await self.client.get(f"/api/persons/{parent['id']}")).json()
        ids = [c["id"] for c in self.random.choice(detail["child_groups"])["children"]]
        self.random.shuffle(ids)
        if self.random.random() < 0.1:
            ids = ids[1:]
        return await self.client.put(
            f"/api/persons/{parent['id']}/children/order", json={"child_ids": ids}
        )

    def children(self, pid: str) -> list[str]:
        return [link["target"] for link in self.links("PARENT_OF") if link["source"] == pid]

    async def edit(self) -> Done:
        person = self.anyone()
        detail = (await self.client.get(f"/api/persons/{person['id']}")).json()
        body = {name: detail[name] for name in GIVEN}
        for day in ("birth_date", "death_date"):
            body[day] = detail[day]["value"] if detail[day] else None
        for _ in range(self.random.randint(0, 3)):
            what = self.random.choice([*body, "full_name", "full_name"])
            body[what] = {
                "full_name": self.name()[0],
                "gender": self.random.choice(("male", "female", "unknown")),
                "birth_date": self.date(),
                "death_date": self.date(),
                "birth_place": self.random.choice(PLACES),
                "residence": self.random.choice(PLACES),
                "lives_with": self.random.choice((None, "mother", "father", "elsewhere")),
                "living": self.random.choice((None, True, False)),
            }.get(what, self.random.choice((None, "", f"{what} {self.random.randint(1, 9)}")))
        return await self.client.put(f"/api/persons/{person['id']}", json=body)

    async def patch(self) -> Done:
        what = self.random.choice(("gender", "birth_date", "residence", "birth_place"))
        value: Any = self.random.choice(PLACES)
        if what == "gender":
            value = self.random.choice(("male", "female"))
        elif what == "birth_date":
            value = self.date()
        return await self.client.patch(f"/api/persons/{self.anyone()['id']}", json={what: value})

    async def to_trash(self) -> Done:
        if len(self.people()) < 5:
            return "too few"
        return await self.client.delete(f"/api/persons/{self.anyone()['id']}")

    async def from_trash(self) -> Done:
        entries = (await self.client.get("/api/trash")).json()
        if not entries:
            return "an empty Trash"
        entry = self.random.choice(sorted(entries, key=lambda e: str(e["person_id"])))
        return await self.client.post(f"/api/trash/{entry['entry']}/restore")

    async def same_as(self) -> Done:
        keep, other = self.anyone(), self.anyone()
        named = [
            p for p in self.people() if p["full_name"].split()[0] == keep["full_name"].split()[0]
        ]
        if self.random.random() < 0.6:
            other = self.random.choice(named)
        shown = await self.client.get(f"/api/persons/{keep['id']}/merge/{other['id']}")
        if shown.status_code >= 400:
            return shown
        return await self.client.post(
            f"/api/persons/{keep['id']}/merge", json={"other": other["id"]}
        )

    async def fill_in(self) -> Done:
        unknown = self.people(unknown=True)
        if not unknown:
            return "no unknown parent"
        body: dict[str, Any] = {"person": self.someone_new()}
        if self.random.random() < 0.4:
            body = {"existing": self.anyone()["id"]}
        pid = self.random.choice(unknown)["id"]
        return await self.client.post(f"/api/persons/{pid}/fill-in", json=body)

    async def photo(self) -> Done:
        return await self.client.put(
            f"/api/persons/{self.anyone()['id']}/photo",
            files={"file": ("a.png", self.picture(), "image/png")},
        )

    def picture(self) -> bytes:
        buffer = io.BytesIO()
        colour = tuple(self.random.randint(0, 255) for _ in range(3))
        Image.new("RGB", (40, 30), colour).save(buffer, "PNG")
        return buffer.getvalue()

    async def crop(self) -> Done:
        some = [p for p in self.people() if p.get("has_photo")] or self.people()
        side = self.random.randint(20, 90)
        return await self.client.put(
            f"/api/persons/{self.random.choice(some)['id']}/photo/crop",
            json={"x": 0, "y": 0, "width": side, "height": side},
        )

    async def no_photo(self) -> Done:
        some = [p for p in self.people() if p.get("has_photo")] or self.people()
        return await self.client.delete(f"/api/persons/{self.random.choice(some)['id']}/photo")

    async def story(self) -> Done:
        pid = self.anyone()["id"]
        now = (await self.client.get(f"/api/persons/{pid}/biography")).json()
        words = self.random.choice(("", f"Words {self.random.randint(1, 99)}."))
        if words and self.random.random() < 0.3:
            made = await self.client.post(
                f"/api/persons/{pid}/media",
                files={"file": ("a.png", self.picture(), "image/png")},
            )
            words += f"\n\n![A picture]({made.json()['src']})"
        return await self.client.put(
            f"/api/persons/{pid}/biography",
            json={
                "story": words,
                "parts": {"early": "Early."} if self.random.random() < 0.3 else {},
                "sources": ["A talk"] if self.random.random() < 0.3 else [],
                "base_version": now["version"],
            },
        )

    async def said(self) -> Done:
        return await self.client.post(
            f"/api/persons/{self.anyone()['id']}/said",
            json={"text": f"I remember {self.random.randint(1, 99)}."},
        )

    async def settings(self) -> Done:
        now = (await self.client.get("/api/settings")).json()
        what = self.random.choice(("centre", "colours", "married_in"))
        now[what] = {
            "centre": self.random.choice((None, self.anyone()["id"])),
            "colours": self.random.choice(("branch", "generation", "closeness", "off")),
            "married_in": self.random.choice(("fans", "discs", "tucked")),
        }[what]
        return await self.client.put("/api/settings", json=now)

    async def me(self) -> Done:
        return await self.client.put("/api/family/me", json={"person": self.anyone()["id"]})

    async def language(self) -> Done:
        return await self.client.put(
            "/api/kinship/settings", json={"language": self.random.choice(("en", "ms", "jv"))}
        )

    async def drag(self) -> Done:
        some = self.random.sample(self.people(), min(len(self.people()), self.random.randint(1, 3)))
        return await self.client.put(
            "/api/layout/positions",
            json={
                "positions": [
                    {"id": p["id"], "x": self.random.choice((None, 5.5)), "y": None}
                    if self.random.random() < 0.3
                    else {"id": p["id"], "x": self.random.randint(-99, 99) + 0.25, "y": 3.5}
                    for p in some
                ]
            },
        )

    async def rearrange(self) -> Done:
        return await self.client.delete("/api/layout/positions")

    async def pin(self) -> Done:
        place = {"town": "Kampung Contoh Hilir", "state": self.random.choice(("Perak", "Kedah"))}
        if self.random.random() < 0.3:
            return await self.client.delete("/api/places/pins", params=place)
        spot = {"lat": 4.5 + self.random.randint(0, 9) / 100, "lon": 101.0}
        return await self.client.put("/api/places/pins", json=place | spot)

    async def kinds(self) -> Done:
        mine = [k for k in self.graph["relationship_kinds"] if not k["builtin"]]
        what = self.random.random()
        if what < 0.4 or not mine:
            word = f"Milk {self.random.randint(1, 5)}"
            sides = {"parent_label": {"neutral": "milk parent"}, "child_label": {"neutral": "x"}}
            return await self.client.post("/api/relationship-kinds", json={"label": word} | sides)
        key = self.random.choice(mine)["key"]
        if what < 0.8:
            change = self.random.choice(({"active": False}, {"active": True}, {"in_layout": False}))
            return await self.client.patch(f"/api/relationship-kinds/{key}", json=change)
        return await self.client.delete(f"/api/relationship-kinds/{key}")

    async def spreadsheet(self) -> Done:
        """The tree's own spreadsheet, changed as in Excel; or a small one of someone new."""
        if self.random.random() < 0.6:
            rows = await self.exported()
            for _ in range(self.random.randint(1, 3)):
                row = self.random.choice(rows)
                what = self.random.choice(("Occupation", "Born", "Nickname", "Spouses", "Remove"))
                row[what] = {
                    "Born": str(self.random.randint(1900, 2020)),
                    "Spouses": self.anyone()["full_name"],
                    "Remove": "yes",
                }.get(what, f"{what} {self.random.randint(1, 9)}")
            rows.append(dict.fromkeys(rows[0], "") | {"Full name": self.name()[0]})
        else:
            rows = [
                {
                    "Full name": self.name()[0],
                    "Born": str(self.random.randint(1900, 2020)),
                    "Parents": self.anyone()["full_name"],
                    "Spouses": self.name()[0] if self.random.random() < 0.5 else "",
                }
                for _ in range(self.random.randint(1, 3))
            ]
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        file = {"file": ("cousins.csv", buffer.getvalue().encode("utf-8-sig"), "text/csv")}
        shown = await self.client.post("/api/imports/preview", files=file)
        if shown.status_code >= 400:
            return shown
        changes = [c["id"] for c in shown.json()["changes"]]
        form = {}
        if self.random.random() < 0.6:
            form["chosen"] = json.dumps([c for c in changes if self.random.random() < 0.8])
        return await self.client.post("/api/imports", files=file, data=form)

    async def exported(self) -> list[dict[str, str]]:
        made = await self.client.post("/api/exports", json={"format": "csv"})
        name = made.json()["name"]
        text = (await self.client.get(f"/api/exports/{name}")).content.decode("utf-8-sig")
        (self.ctx.data_dir / "exports" / name).unlink()
        return list(csv.DictReader(io.StringIO(text)))

    async def take_back(self) -> Done:
        imports = (await self.client.get("/api/imports")).json()
        if not imports:
            return "no imports"
        which = self.random.choice(imports[:3])
        return await self.client.post(f"/api/imports/{which['id']}/take-back")

    async def relative_starts(self) -> Done:
        """A relative's computer has the family as it is now, and changes it there."""
        people, _ = await read(self.ctx, read_tree)
        _, links, _ = await read_family(self.ctx.driver, self.ctx.database)
        told: dict[str, Any] = {}
        for props in people:
            text = stories.read_story(self.ctx.data_dir, str(props["id"]))
            if text and text.strip():
                told[str(props["id"])] = biography_from(text).model_dump(mode="json")
        family = {"people": [person_record(p) for p in people], "links": in_link_order(links)}
        them = Relative(self.ctx, json.loads(json.dumps({"family": family, "stories": told})))
        for _ in range(self.random.randint(1, 5)):
            self.elsewhere(them)
        self.sendings.append(them)
        return "started"

    def elsewhere(self, them: Relative) -> None:
        real = [p for p in them.people if not p.get("placeholder")]
        a, b = self.random.choice(real), self.random.choice(real)
        what = self.random.randint(0, 8)
        joined = {frozenset((link["source"], link["target"])) for link in them.links}
        if what == 0:
            a["occupation"] = f"Work {self.random.randint(1, 9)}"
        elif what == 1:
            a["full_name"] = self.name()[0]
        elif what == 2:
            new = them.add(self.name()[0], birth_year=self.random.randint(1900, 2020))
            them.link_up("parent", a["id"], new)
        elif what == 3 and a["id"] != b["id"] and frozenset((a["id"], b["id"])) not in joined:
            them.link_up("spouse", a["id"], b["id"])
        elif what == 4 and them.links:
            them.unlink(self.random.choice(them.links))
        elif what == 5 and len(real) > 4:
            pid = a["id"]
            them.family["family"]["people"] = [p for p in them.people if p["id"] != pid]
            them.family["family"]["links"] = [
                x for x in them.links if pid not in (x["source"], x["target"])
            ]
        elif what == 6 and them.links:
            link = self.random.choice(them.links)
            if link["type"] == "spouse":
                link["status"] = "divorced"
            else:
                link["kind"] = "adoptive"
        elif what == 7:
            them.family["stories"][a["id"]] = {
                "story": f"Theirs {self.random.randint(1, 9)}", "sources": []
            }  # fmt: skip
        elif what == 8:
            a["has_photo"], a["photo_version"] = True, (a.get("photo_version") or 0) + 1
            data = webp((self.random.randint(0, 255), 9, 9), 40)
            whole = {"x": 0, "y": 0, "width": 100, "height": 100}
            them.family["photos"][a["id"]] = {"display": data, "crop": whole}
            them.family["files"][f"/api/persons/{a['id']}/photo/avatar?size=128"] = data

    async def relative_sends(self) -> Done:
        """What a relative's computer sent, from a family some steps old, brought in."""
        if not self.sendings:
            return "nothing sent"
        them = self.sendings.pop(self.random.randrange(len(self.sendings)))
        try:
            shown = await returns.preview_sent(self.ctx, copy.deepcopy(them.sent()), {})
            chosen = None
            if self.random.random() < 0.5:
                chosen = [c.id for c in shown.changes if self.random.random() < 0.8]
            await returns.run_sent(self.ctx, self.app.state.history, them.sent(), {}, chosen)
        except RuleError as error:
            return f"refused: {error.code}"
        return None

    async def nonsense(self) -> Done:
        """What a window left open a while might still ask for."""
        gone = [json.loads(v)["person"]["id"] for (k, *_), v in self.now.items() if k == "trash"]
        pid = self.random.choice([*gone, str(uuid4())])
        link = self.random.choice([*self.gone_links, str(uuid4())])
        there = {x["properties"]["id"] for x in self.links()}
        asked = [
            self.client.put(f"/api/persons/{pid}", json={"full_name": "Nobody"}),
            self.client.delete(f"/api/persons/{pid}"),
            self.client.patch(f"/api/persons/{pid}", json={"gender": "male"}),
            self.client.delete(f"/api/persons/{pid}/photo"),
            self.client.put(f"/api/persons/{pid}/photo/crop", json={
                "x": 0, "y": 0, "width": 50, "height": 50}),
            self.client.put(f"/api/persons/{pid}/photo", files={"file": ("a.png", self.picture())}),
            self.client.post(f"/api/persons/{pid}/said", json={"text": "Words"}),
            self.client.put(f"/api/persons/{pid}/biography", json={
                "story": "Words", "base_version": "none"}),
            self.client.post(f"/api/persons/{pid}/media", files={"file": ("a", self.picture())}),
            self.client.put("/api/layout/positions", json={
                "positions": [{"id": pid, "x": 1, "y": 1}]}),
            self.client.post("/api/history/undo", params={"step": uuid4().hex}),
            self.client.post(f"/api/persons/{self.anyone()['id']}/merge", json={"other": pid}),
            self.client.post(f"/api/persons/{self.anyone()['id']}/relatives", json={
                "relation": "child", "person": {"full_name": "New"}, "other_parent": pid}),
        ]  # fmt: skip
        if link not in there:
            asked.append(self.client.delete(f"/api/relationships/{link}"))
            asked.append(self.client.patch(f"/api/relationships/{link}", json={"swap": True}))
        which = self.random.randrange(len(asked))
        answer = await asked.pop(which)
        for other in asked:
            other.close()
        return answer

    # --- Undo and Redo ------------------------------------------------------------------------

    async def back(self) -> Done:
        return await self.move("undo")

    async def forward(self) -> Done:
        return await self.move("redo")

    async def back_and_forward(self) -> Done:
        times = self.random.randint(2, 6)
        done: Done = None
        for way in ("undo", "redo"):
            for _ in range(times):
                done = await self.move(way)
                self.now = await self.look()
        return done

    async def move(self, way: str) -> Done:
        steps, others = (self.undo, self.redo) if way == "undo" else (self.redo, self.undo)
        now = self.now
        answer = await self.client.post(f"/api/history/{way}")
        after = await self.look()
        if not steps:
            self.must(answer.status_code == 409, f"{way} of nothing: {answer.text}")
            return answer
        step = steps[-1]
        start, end = (step.after, step.before) if way == "undo" else (step.before, step.after)
        changed = {key for key in start.keys() | end.keys() if start.get(key) != end.get(key)}
        if answer.status_code == 200:
            steps.pop()
            others.append(step)
            wanted = dict(now)
            for key in changed:
                if key in end:
                    wanted[key] = end[key]
                else:
                    wanted.pop(key, None)
            self.as_they_went(now, wanted, made_one=step.label.startswith("Merge "))
            self.same(after, wanted, f"{way} of {step.label!r}")
            self.now = after
            return answer
        self.must(answer.status_code == 409, f"{way}: {answer.status_code} {answer.text}")
        self.same(after, now, f"{way} of {step.label!r}, refused")
        detail = answer.json()["detail"]
        said = detail["message"]
        if all(now.get(key) == start.get(key) for key in changed) and "or a story now" not in said:
            self.odd.append(f"{way} of {step.label!r}: {detail['message']}")
        if detail["code"] == "cant_undo":
            self.undo.clear()
            self.redo.clear()
        return answer

    def as_they_went(self, now: State, wanted: State, *, made_one: bool) -> None:
        """Someone going to the Trash, or coming back, does so as they are by then: with the
        photo or story given to them since the step, too."""
        for key in {k for k in now.keys() | wanted.keys() if k[0] == "trash"}:
            if (key in now) == (key in wanted):
                continue
            pid = key[1]
            if key in now:
                kept = json.loads(now[key])
                for place, data in kept["files"]:
                    wanted["file", pid, f"{pid}/{place.removeprefix('files/')}"] = data
                for name, value in kept["person"].items():
                    wanted["person", pid, name] = json.dumps(value)
                continue
            kept = json.loads(wanted[key])
            own = {k[2]: v for k, v in now.items() if k[:2] == ("person", pid)}
            kept["person"] = {name: json.loads(value) for name, value in own.items()}
            theirs = {k: v for k, v in now.items() if k[:2] == ("file", pid)}
            kept["files"] = sorted((f"files/{k[2].split('/', 1)[1]}", theirs[k]) for k in theirs)
            ends = [(k[1], v) for k, v in now.items() if k[0] == "link" and k[2] == "ends"]
            unknown = {k[1] for k, v in now.items() if k[2:] == ("placeholder",) and v == "true"}
            parents = {v.split()[1] for _, v in ends if v.startswith("PARENT") and v.endswith(pid)}
            if not made_one:  # who has their links by then
                kept["links"] = sorted(link for link, whom in ends if pid in whom)
                kept["unknown"] = sorted(parents & unknown)
            wanted[key] = json.dumps(kept, sort_keys=True)
            for file in theirs:
                wanted.pop(file, None)

    # --- What must hold -----------------------------------------------------------------------

    def must(self, holds: bool, what: str) -> None:
        if not holds:
            raise BrokenError(what)

    def same(self, found: State, wanted: State, what: str) -> None:
        if found == wanted:
            return
        apart = [
            f"{key}: {found.get(key)} rather than {wanted.get(key)}"
            for key in sorted(found.keys() | wanted.keys())
            if found.get(key) != wanted.get(key)
        ]
        raise BrokenError(f"{what}:\n    " + "\n    ".join(apart[:12]))

    def rules(self) -> None:
        """The family's own rules, looked at afresh, by no code of the app's."""
        people = {p["id"]: p for p in self.graph["people"]}
        blood = {k["key"] for k in self.graph["relationship_kinds"] if k["blood"]}
        kinds = {k["key"] for k in self.graph["relationship_kinds"]}
        up: dict[str, list[str]] = {pid: [] for pid in people}
        by_birth: Counter[str] = Counter()
        pairs: Counter[frozenset[str]] = Counter()
        for link in self.graph["links"]:
            a, b = link["source"], link["target"]
            self.must(a != b, f"{people[a]['full_name']} is linked to themself")
            pairs[frozenset((a, b))] += 1
            if link["type"] == "PARENT_OF":
                kind = link["properties"].get("kind")
                self.must(kind in kinds, f"a link of a kind that isn't there: {kind}")
                up[b].append(a)
                by_birth[b] += kind in blood
        self.must(max(pairs.values(), default=0) <= 1, "two links between two people")
        self.must(max(by_birth.values(), default=0) <= 2, "three birth parents")
        left = dict(up)
        while free := [pid for pid, parents in left.items() if not set(parents) & left.keys()]:
            for pid in free:
                del left[pid]
        self.must(not left, "someone is their own ancestor")
        for pid, person in people.items():
            if person.get("placeholder"):
                self.must(bool(self.children(pid)), "an unknown parent of nobody")
                self.must(not up[pid], "an unknown parent has a parent")

    async def on_disk(self, now: State) -> None:
        """Every folder is someone's, their photo is there, and person.json is as the tree."""
        everyone, under = await read(self.ctx, Everyone.read)
        root = self.ctx.data_dir / "people"
        there = {path.name for path in root.iterdir()}
        real = {p["id"]: p for p in self.people()}
        self.must(there <= real.keys(), f"a folder of nobody's: {sorted(there - real.keys())}")
        for pid, person in real.items():
            who = person["full_name"]
            self.must(("trash", pid, "") not in now, f"{who} is in the tree and in the Trash")
            photo = (root / pid / "profile" / "avatar-128.webp").is_file()
            self.must(photo == bool(person.get("has_photo")), f"{who}'s photo: {photo} on disk")
            kept = json.loads((root / pid / "person.json").read_text(encoding="utf-8"))
            detail = everyone.detail(pid, under, kept=True)
            assert detail is not None
            wanted = detail.model_dump(mode="json", exclude={"residence_district"})
            for part in OTHERS:
                kept.pop(part)
                wanted.pop(part)
            self.must(_linked(kept) == _linked(wanted), f"{who}'s person.json has other links")
            for part in ("parents", "spouses", "child_groups"):
                if _names(kept[part]) != _names(wanted[part]):
                    self.counted["person.json: a relative's old name"] += 1
                kept.pop(part)
                wanted.pop(part)
            apart = {k: (kept.get(k), v) for k, v in wanted.items() if kept.get(k) != v}
            self.must(not apart, f"{who}'s person.json: {apart}")

    async def answers(self) -> dict[str, Any]:
        """All the app says about the family."""
        said: dict[str, Any] = {}
        graph = (await self.client.get("/api/graph")).json()
        said["the graph's people"] = {p["id"]: p for p in graph["people"]}
        said["the graph's links"] = {link["id"]: link for link in graph["links"]}
        for name, value in graph["layout"].items():
            said[f"the layout's {name}"] = value
        for person in self.graph["people"]:
            detail = (await self.client.get(f"/api/persons/{person['id']}")).json()
            detail.pop("updated_at")
            for name, value in detail.items():
                said[f"{person['full_name']} {person['id'][-6:]}: {name}"] = value
        for text in ("a", "bin", "si", "h", "ahmad"):
            said[f"search {text!r}"] = (await self.client.get(f"/api/persons?q={text}")).json()
        said["facts"] = (await self.client.get("/api/family/facts")).json()
        family_map = (await self.client.get("/api/map")).json()
        said["map"] = {p["id"]: p for p in family_map["people"]}
        said["towns"], said["pins"] = family_map["towns"], family_map["pins"]
        said["kinds"] = (await self.client.get("/api/relationship-kinds")).json()
        said["settings"] = (await self.client.get("/api/settings")).json()
        said["spreadsheet"] = await self.exported()
        for _ in range(12):
            a, b = self.anyone(), self.anyone()
            asked = await self.client.get("/api/kinship", params={"from": a["id"], "to": b["id"]})
            said[f"kinship {a['full_name']} {a['id'][-6:]} {b['full_name']} {b['id'][-6:]}"] = (
                asked.json()
            )
        return said

    async def fresh(self) -> Done:
        """Backed up, and restored: the whole family put into an emptied database. It answers
        everything as it did."""
        again = self.random.getstate()
        before = await self.answers()
        made = await self.client.post("/api/exports", json={"format": "archive"})
        name = made.json()["name"]
        restored = await self.client.post(f"/api/backups/{name}/restore")
        self.must(restored.status_code == 200, f"restore: {restored.text}")
        self.same(await self.look(), self.now, "after a backup and a restore")
        self.random.setstate(again)
        after = await self.answers()
        apart = [
            f"{key}:\n      {before.get(key)}\n      {after.get(key)}"
            for key in before.keys() | after.keys()
            if before.get(key) != after.get(key)
        ]
        self.must(not apart, "it answers otherwise once restored:\n    " + "\n    ".join(apart[:4]))
        for file in (self.ctx.backups).glob("*.zip"):
            file.unlink()
        return restored

    # --- Living -------------------------------------------------------------------------------

    async def step(self, what: str, seed: int) -> None:
        self.random.seed(seed)
        act: Callable[[], Awaitable[Done]] = getattr(self, what)
        before = self.now
        answer = await act()
        said = answer if isinstance(answer, str) else ""
        if isinstance(answer, httpx.Response):
            said = str(answer.status_code)
            self.must(answer.status_code < 500, f"{what}: {answer.status_code} {answer.text}")
            if answer.status_code >= 400:
                detail = answer.json()["detail"]
                said += f" {detail['message'] if isinstance(detail, dict) else detail}"
        self.counted[f"{what} {said[:3] if said[:1].isdigit() else said}"] += 1
        moved = what in ("back", "forward", "back_and_forward")
        after = self.now if moved else await self.look()
        view = (await self.client.get("/api/history")).json()
        latest = view["undo"]["label"] if view["undo"] else None
        self.told.append(f"{what} ({seed}): {said} [{latest}]")
        if SAY:
            print(self.told[-1], flush=True)
        if not moved:
            if said and not said.startswith("2"):
                self.same(after, before, f"{what}, refused ({said})")
            before_view = self.view
            if view["undo"] is None:
                self.undo.clear()
            elif view["undo"]["id"] != before_view:
                self.must(after != before, f"{what}: {latest!r} can be undone, of nothing")
                # Stories and photos a relative sent come in beside the step, for Take back.
                stayed = {key[1] for key in before.keys() & after.keys() if key[2:] == ("id",)}
                photo = (("has_photo",), ("photo_version",))
                aside = {
                    key
                    for key in before.keys() | after.keys()
                    if what == "relative_sends"
                    and key[1] in stayed
                    and (key[0] == "file" or key[2:] in photo)
                }
                was = {k: v for k, v in before.items() if k not in aside}
                was |= {k: v for k, v in after.items() if k in aside}
                self.undo.append(Taken(str(latest), was, after))
                self.undo = self.undo[-100:]
                self.redo.clear()
            if view["redo"] is None:
                self.redo.clear()
        for name, steps in (("undo", self.undo), ("redo", self.redo)):
            expected = steps[-1].label if steps else None
            shown = view[name]["label"] if view[name] else None
            self.must(shown == expected, f"{name} says {shown!r}, not {expected!r}")
        self.view = view["undo"]["id"] if view["undo"] else None
        self.now = after
        self.rules()
        await self.on_disk(after)


def _sum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def _linked(detail: dict[str, Any]) -> tuple[object, ...]:
    return (
        sorted((p["id"], p["kind"]) for p in detail["parents"]),
        sorted((p["id"], p["status"]) for p in detail["spouses"]),
        sorted((c["id"], str(c["kind"])) for g in detail["child_groups"] for c in g["children"]),
    )


def _names(people: list[dict[str, Any]]) -> list[str]:
    return sorted(
        str(each["full_name"])
        for person in people
        for each in ([person] if "full_name" in person else person["children"])
    )


OFTEN = {
    "add_person": 5, "add_relative": 14, "link": 10, "unlink": 5, "change_link": 6, "order": 5,
    "edit": 10, "patch": 5, "to_trash": 8, "from_trash": 7, "same_as": 5, "fill_in": 5,
    "photo": 4, "crop": 2, "no_photo": 2, "story": 3, "said": 2, "settings": 4, "me": 1,
    "language": 1, "drag": 4, "rearrange": 1, "pin": 3, "kinds": 4, "spreadsheet": 4,
    "take_back": 3, "relative_starts": 5, "relative_sends": 4, "nonsense": 4, "back": 20,
    "forward": 13, "back_and_forward": 4, "fresh": 2,
}  # fmt: skip


def a_life(number: int, steps: int) -> list[tuple[str, int]]:
    order = random.Random(number)  # noqa: S311 - an order of doing things, no secret
    start = [("add_person", 1), ("add_relative", 2), ("add_relative", 3), ("add_relative", 4)]
    return start + [
        (what, order.randrange(10**6))
        for what in order.choices(list(OFTEN), list(OFTEN.values()), k=steps)
    ]


async def live(
    driver: AsyncDriver, settings: Settings, steps: list[tuple[str, int]]
) -> tuple[Life, str | None]:
    """These steps, on an empty family; and what broke at the last of them, if anything."""
    await driver.execute_query("MATCH (n) DETACH DELETE n", database_=settings.neo4j_database)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            context = Context(driver, settings.neo4j_database, settings.data_dir)
            life = Life(client, app, context, 0)
            life.now = await life.look()
            for what, seed in steps:
                if what != "add_person" and not life.people():
                    continue
                try:
                    await life.step(what, seed)
                except BrokenError as error:
                    life.told.append(f"{what} ({seed})")
                    if SAY:
                        print(f"BROKEN at {what} ({seed}): {error}", flush=True)
                    return life, str(error)
            return life, None


@pytest.mark.parametrize("number", range(FIRST, FIRST + LIVES))
async def test_a_long_life_keeps_everything_true(
    driver: AsyncDriver,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    number: int,
) -> None:
    monkeypatch.setattr(exports, "MORE_EXPORTS", True)
    life, broken = await live(driver, settings, a_life(number, STEPS))
    if SAY:
        print("COUNTED", dict(life.counted), "\nODD", life.odd, flush=True)
    assert broken is None, "\n".join([*life.told, broken or ""])
    assert life.odd == []
