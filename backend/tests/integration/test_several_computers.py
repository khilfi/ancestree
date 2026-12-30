"""Several computers' lives at once: a keeper's, a trusted relative's, a contributor's and a
viewer's, each changing the family as it may, at random, offline for some rounds, and keeping in
step through one family folder in a pretend Google Drive; the keeper brings in what they send,
some of it, or none.

Throughout: a step refused changes nothing, a round never fails, a computer that says it's in
step has the family as the keeper last published it, what someone wrote on theirs is never gone
from it without the keeper having it or a word said, and what the keeper didn't take never comes
back. And once everyone has been in step again, every computer holds the same family.

One test database for all: each computer's family is put in it as that computer is used.

Each life is the same every time, of made-up people. Here, one short one; for more, by hand:
`ANCESTREE_LIVES=100:40` lives the forty from the 100th, `ANCESTREE_LIFE_STEPS=200` says how long
each is, and `ANCESTREE_LIFE_SAY=1` prints each step as it's taken (with pytest's `-s`)."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path
from random import Random
from typing import Any

import httpx
import pytest
from neo4j import AsyncDriver

from ancestree import main
from ancestree.config import Settings
from ancestree.exchange.restore import _replace_graph
from ancestree.familyfolder.google import Client, OfflineError, Tokens
from ancestree.main import create_app
from ancestree.repo.export import export_graph
from ancestree.services.context import Context, write
from tests.fake_drive import Cloud, FakeDrive
from tests.integration.test_long_life import GIVEN, PLACES, BrokenError, Done, Life, State

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

ROLES = {"keeper": "keeper", "ros": "trusted", "din": "contributor", "wan": "viewer"}
OFTEN = {
    **{"add_relative": 10, "link": 5, "unlink": 4, "change_link": 4, "order": 3, "edit": 14},
    **{"to_trash": 4, "from_trash": 3, "same_as": 3, "fill_in": 2, "photo": 4, "no_photo": 1},
    **{"story": 6, "said": 5, "back": 5, "kinds": 2, "drag": 1},
}
WORD = re.compile(r"word \d+ by [a-z]+")
HERE = {"layout_x", "layout_y", "updated_at"}  # each computer's own


def travels(state: State) -> State:
    """Of all a computer holds, what's the same on every one."""
    return {
        key: value
        for key, value in state.items()
        if key[0] != "trash"
        and key[:2] != ("settings", "tree")
        and key[-1] not in HERE
        # Nothing shows a photo's version once there's none.
        and (key[-1] != "photo_version" or state.get((*key[:2], "has_photo")) == "true")
    }


@dataclass
class Home(Life):
    """One computer: its app, its data folder, and its family while it's another's turn."""

    who: str = ""
    world: Any = None
    kept: dict[str, Any] = field(default_factory=dict)

    async def here(self) -> None:
        """This computer's family in the test database, and the last one's kept."""
        world = self.world
        if world.inside is self:
            return
        if world.inside is not None:
            whole = await export_graph(self.ctx.driver, self.ctx.database)
            world.inside.kept = json.loads(json.dumps(whole, default=lambda at: at.iso_format()))
        world.inside = self
        if self.kept:
            await write(self.ctx, lambda tx: _replace_graph(tx, self.kept))

    async def look(self) -> State:
        await self.here()
        return await super().look()

    def words(self) -> dict[str, str]:
        """Every word written by hand it holds, and whom it's about."""
        found = {
            word: str(person["id"])
            for person in self.graph["people"]
            for word in WORD.findall(json.dumps(person, default=str))
        }
        for path in (self.ctx.data_dir / "people").glob("*/biography.md"):
            text = path.read_text(encoding="utf-8")
            found |= dict.fromkeys(WORD.findall(text), path.parent.name)
        return found

    # --- What's done, beside a long life's own steps -------------------------------------------

    def word(self) -> str:
        self.world.count += 1
        return f"word {self.world.count} by {self.who}"

    async def edit(self) -> Done:
        address = f"/api/persons/{self.anyone()['id']}"
        detail = (await self.client.get(address)).json()
        body = {name: detail[name] for name in GIVEN}
        for day in ("birth_date", "death_date"):
            body[day] = detail[day]["value"] if detail[day] else None
        for _ in range(self.random.randint(1, 3)):
            what = self.random.choice(("nickname", "occupation", "notes", "birth", "residence"))
            if what == "birth":
                body["birth_date"] = self.date()
            else:
                body[what] = self.random.choice(PLACES) if what == "residence" else self.word()
        return await self.client.put(address, json=body)

    async def story(self) -> Done:
        address = f"/api/persons/{self.anyone()['id']}/biography"
        now = (await self.client.get(address)).json()
        given = {"story": self.word(), "sources": [], "base_version": now["version"]}
        return await self.client.put(address, json=given)

    async def said(self) -> Done:
        address = f"/api/persons/{self.anyone()['id']}/said"
        return await self.client.post(address, json={"text": self.word()})

    async def back(self) -> Done:
        return await self.client.post("/api/history/undo")


class Swapping(httpx.ASGITransport):
    """Each request to a computer's app finds that computer's family in the database."""

    home: Home

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await self.home.here()
        return await super().handle_async_request(request)


class World:
    """The computers, their family folder, and what was written where."""

    def __init__(self, number: int) -> None:
        self.number, self.count, self.random = number, 0, Random(number)  # noqa: S311 - an order, no secret
        self.homes: dict[str, Home] = {}
        self.inside: Home | None = None
        self.offline: set[str] = set()
        self.told: list[str] = []
        self.published: State = {}
        # Of each relative's words: those the keeper hasn't had yet, and whom each is about.
        self.waiting: dict[str, dict[str, str]] = {who: {} for who in ROLES}
        self.sent: dict[str, set[str]] = {who: set() for who in ROLES}  # with its last round
        self.names: dict[str, str] = {}
        self.had: set[str] = set()  # the keeper's, ever
        self.refused: set[str] = set()  # what the keeper didn't take

    async def start(self, driver: AsyncDriver, base: Settings, root: Path) -> AsyncExitStack[Any]:
        stack, cloud, world = AsyncExitStack[Any](), Cloud(), self

        class Drive(FakeDrive):
            def _touch(self, call: str) -> None:
                if self.email.partition("@")[0] in world.offline:
                    raise OfflineError("no internet")
                super()._touch(call)

        for who in ROLES:
            settings = base.model_copy(update={"data_dir": root / who})
            app = create_app(settings)
            await stack.enter_async_context(app.router.lifespan_context(app))
            folder, client = app.state.family_folder, Client("made-up-client", "made-up-secret")
            folder.client = client
            folder._make_drive = lambda session: Drive(cloud, session.email)
            folder._signed_in(client, Tokens("r", f"{who}@example.com"))
            folder._make_mirror()
            transport = Swapping(app=app)
            http = httpx.AsyncClient(transport=transport, base_url="http://test")
            await stack.enter_async_context(http)
            ctx = Context(driver, settings.neo4j_database, settings.data_dir)
            home = Home(http, app, ctx, self.number, self.random, who=who, world=self)
            transport.home = self.homes[who] = home
        return stack

    async def together(self) -> None:
        """A small family, and everyone let in."""
        keeper = self.homes["keeper"]
        for step in ("add_person", *["add_relative"] * 5):
            await self.act("keeper", step)
        started = {"family": "Keluarga Contoh", "computer": "keeper"}
        await self.ask("keeper", "start", started)
        for who, role in ROLES.items():
            if who == "keeper":
                continue
            await self.ask("keeper", "invite", {"email": f"{who}@example.com"})
            shared = (await self.homes[who].client.get("/api/family-folder/shared")).json()
            await self.ask(who, "join", {"folder": shared[0]["id"], "computer": who})
            [asking] = (await self.ask("keeper", "sync"))["asking"]
            await self.ask("keeper", "admit", {"device": asking["device"], "role": role})
        for who in ROLES:
            await self.sync(who)
        self.had = set(keeper.words())

    async def ask(self, who: str, what: str, body: Any = None) -> Any:
        answer = await self.homes[who].client.post(f"/api/family-folder/{what}", json=body)
        if answer.status_code != 200:
            raise BrokenError(f"{who} {what}: {answer.status_code} {answer.text}")
        return answer.json()

    def tell(self, words: str) -> None:
        self.told.append(words)
        if os.environ.get("ANCESTREE_LIFE_SAY"):
            print(words, flush=True)

    # --- A step --------------------------------------------------------------------------------

    async def act(self, who: str, what: str) -> None:
        home = self.homes[who]
        before = home.now
        if what != "add_person" and not home.people():
            return
        answer = await getattr(home, what)()
        home.now = await home.look()
        said = answer if isinstance(answer, str) else ""
        if isinstance(answer, httpx.Response):
            said = f"{answer.status_code} {answer.text if answer.is_error else ''}"
            if answer.is_server_error:
                raise BrokenError(f"{who} {what}: {said}")
            if answer.is_error and home.now != before:
                raise BrokenError(f"{who} {what} was refused, and changed something: {said}")
        self.tell(f"{who} {what}: {said}")
        self.written(who, [])

    def written(self, who: str, heard: list[str]) -> None:
        """What's written on a computer now: nothing of its own gone from it by a round without
        a word, unless the keeper has had it."""
        words = self.homes[who].words()
        if who == "keeper":
            if back := self.refused & (words.keys() - self.had):
                raise BrokenError(f"not taken, and back at the keeper's by itself: {back}")
            self.had |= words.keys()
            return
        self.names |= {p["id"]: p["full_name"] for p in self.homes[who].graph["people"]}
        for word, about in self.waiting[who].items():
            told = any(self.names[about] in each for each in heard)
            if heard and word not in words and word not in self.had and not told:
                raise BrokenError(f"{who} lost {word!r}, of {self.names[about]}, unsaid: {heard}")
        self.waiting[who] = {
            word: about
            for word, about in words.items()
            if word.endswith(who) and word not in self.had
        }

    async def sync(self, who: str) -> dict[str, Any]:
        home = self.homes[who]
        before = home.now
        status: dict[str, Any] = await self.ask(who, "sync")
        home.now = await home.look()
        problem = status["problem"]
        self.tell(f"{who} syncs: {problem or 'in step'}, {status['pending']} pending")
        if "went wrong" in problem or status["broken"]:
            raise BrokenError(f"{who}'s round: {problem}")
        if who in self.offline:
            if home.now != before:
                raise BrokenError(f"{who} is offline, and its family changed")
            return status
        heard = [each for answer in status["answers"] for each in answer["left_out"]]
        self.written(who, ["", problem, *heard])
        self.sent[who] = set(self.waiting[who])
        if status["answers"]:
            await self.ask(who, "answers-seen")
        if who == "keeper":
            self.published = travels(home.now)
        elif not status["pending"] and not problem and travels(home.now) != self.published:
            raise BrokenError(f"{who} says it's in step: {self.apart(who, self.published)}")
        return status

    async def review(self, *, settling: bool = False) -> None:
        """The keeper goes through what waits: as it's ticked, all of it, some or none."""
        if "keeper" in self.offline:
            return
        for each in (await self.sync("keeper"))["changes"]:
            address = f"changes/{each['device']}"
            shown = await self.ask(
                "keeper", f"{address}/{each['proposal']}/review", {"answers": {}}
            )
            how = "as ticked" if settling else self.random.choice(("as ticked", "all", "some", ""))
            chosen = [change["id"] for change in shown["changes"]]
            if not chosen:
                how = ""  # nothing that can be brought in: all of it left out
            if how == "some":
                chosen = [change for change in chosen if self.random.random() < 0.5]
            body = {"proposal": each["proposal"]}
            if how:
                body |= {"answers": {}, "chosen": None if how == "as ticked" else chosen}
                body |= {"sending": shown["sending"]}
            await self.ask("keeper", f"{address}/{'bring-in' if how else 'turn-down'}", body)
            keeper = self.homes["keeper"]
            keeper.now = await keeper.look()
            self.tell(f"keeper goes through {each['name']}'s: {how or 'none'}")
            self.written("keeper", [])
            self.refused |= self.sent[each["name"]] - self.had
            self.published = travels(keeper.now)

    def apart(self, who: str, wanted: State) -> list[str]:
        here = travels(self.homes[who].now)
        return [
            f"{key}: {here.get(key)} rather than {wanted.get(key)}"
            for key in sorted(here.keys() | wanted.keys())
            if here.get(key) != wanted.get(key)
        ][:12]

    async def step(self) -> None:
        who = self.random.choices(list(ROLES), [4, 3, 3, 1.5])[0]
        chance = self.random.random()
        if chance < 0.3:
            await self.sync(who)
        elif chance < 0.36:
            self.offline ^= {who}
            self.tell(f"{who} goes {'offline' if who in self.offline else 'online'}")
        elif chance < 0.44:
            await self.review()
        elif who == "wan":
            await self.act(who, self.random.choice(("said", "said", "said", "edit", "drag")))
        else:
            await self.act(who, self.random.choices(list(OFTEN), list(OFTEN.values()))[0])

    async def settle(self) -> None:
        """Everyone online, and in step until nothing waits: then all hold the same."""
        self.offline.clear()
        for _ in range(8):
            before = [travels(home.now) for home in self.homes.values()]
            pending = [(await self.sync(who))["pending"] for who in reversed(ROLES)]
            await self.review(settling=True)
            if not any(pending) and before == [travels(h.now) for h in self.homes.values()]:
                break
        else:
            raise BrokenError(f"never settles: {pending} pending")
        for who in ROLES:
            if there := self.apart(who, travels(self.homes["keeper"].now)):
                raise BrokenError(f"{who} hasn't the keeper's family: {there}")


def lives() -> list[int]:
    first, _, many = os.environ.get("ANCESTREE_LIVES", "8:1").partition(":")
    return list(range(int(first), int(first) + int(many or 1)))


@pytest.mark.parametrize("number", lives())
async def test_the_family_stays_the_same_on_every_computer(
    driver: AsyncDriver,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    number: int,
) -> None:
    async def never(*_: object, **__: object) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(main, "keep_in_step", never)  # each round is asked for, in its turn
    world = World(number)
    stack = await world.start(driver, settings, tmp_path)
    try:
        await world.together()
        for _ in range(int(os.environ.get("ANCESTREE_LIFE_STEPS", "40"))):
            await world.step()
        await world.settle()
    except BrokenError as error:
        pytest.fail(f"life {number}: {error}\n  " + "\n  ".join(world.told[-40:]))
    finally:
        await stack.aclose()
        shutil.rmtree(tmp_path, ignore_errors=True)
