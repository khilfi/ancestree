"""The engine's side of updates: what the shell tells it, and what the app's pages may
ask. From backend/:   uv run pytest ../desktop/engine
"""

# ruff: noqa: S101

import errno
import importlib.util
import io
import json
import os
import re
import sys
from email.message import Message
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError

import httpx
import pytest
from fastapi import FastAPI

_spec = importlib.util.spec_from_file_location("engine", Path(__file__).with_name("engine.py"))
assert _spec
assert _spec.loader
engine = importlib.util.module_from_spec(_spec)
sys.modules["engine"] = engine
_spec.loader.exec_module(engine)

pytestmark = pytest.mark.anyio


def said(capsys: pytest.CaptureFixture[str]) -> list[str]:
    """The stages the engine told the shell, one JSON line each."""
    return [json.loads(line)["stage"] for line in capsys.readouterr().out.splitlines()]


def test_the_shell_s_lines_about_new_versions() -> None:
    updates = engine.Updates("0.1.0")
    assert updates.state()["available"] is None

    updates.hear('update {"version": "0.2.0", "notes": "The map shows towns."}')
    assert updates.state()["available"] == {"version": "0.2.0", "notes": "The map shows towns."}
    assert updates.state()["checked_at"]

    updates.hear("update-failed no answer from the repository")
    assert updates.state()["problem"] == "no answer from the repository"
    updates.hear("update-none")
    assert updates.state()["problem"] is None


def test_what_the_shell_never_writes_is_ignored() -> None:
    updates = engine.Updates("0.1.0")
    for line in ("update {not json", 'update {"notes": "no version"}', "hello", ""):
        updates.hear(line)
    assert updates.state() == engine.Updates("0.1.0").state()


async def test_the_pages_files_are_served_and_one_not_there_is_not_found(tmp_path: Path) -> None:
    """The map's fonts are files the pages fetch: one that isn't there is not found,
    never the page, which MapLibre would read as a font. Any other address is the page."""
    (tmp_path / "index.html").write_text("<!doctype html>the page", encoding="utf-8")
    glyphs = tmp_path / "map" / "fonts" / "Noto Sans Regular"
    glyphs.mkdir(parents=True)
    (glyphs / "0-255.pbf").write_bytes(b"\x0a\x03abc")
    app = FastAPI()
    engine.add_pages(app, tmp_path)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        font = await client.get("/map/fonts/Noto%20Sans%20Regular/0-255.pbf")
        assert (font.status_code, font.content) == (200, b"\x0a\x03abc")
        assert font.headers["content-type"] == "application/x-protobuf"
        for missing in (
            "/map/fonts/Noto%20Sans%20Regular/65280-65535.pbf",
            "/assets/index-gone.js",
            "/map/sprites/dark.json",
            "/api/nothing",
        ):
            assert (await client.get(missing)).status_code == 404, missing
        assert (await client.get("/map")).text == "<!doctype html>the page"  # the map's page
        assert (await client.get("/tree?person=1")).text == "<!doctype html>the page"


@pytest.mark.parametrize(
    ("part", "kept"),
    [
        ({}, False),  # no family folder, or the keeper's own computer
        ({"offering": True}, True),
        ({"editing": False, "proposing": True}, False),  # one that sends its changes
        ({"editing": False, "proposing": True, "still_to_arrive": True}, True),
        ({"editing": False}, True),  # a viewer's, one waiting, one removed
    ],
)
async def test_the_page_says_at_once_that_nothing_is_changed_here(
    tmp_path: Path, part: dict[str, bool], kept: bool
) -> None:
    """At each start on a viewer's computer, Add person and Undo showed until it had asked."""
    from types import SimpleNamespace

    (tmp_path / "index.html").write_bytes(b'<!doctype html>\n<html lang="en">the page')
    app = FastAPI()
    plain = {"editing": True, "offering": False, "proposing": False, "still_to_arrive": False}
    app.state.family_folder = SimpleNamespace(**plain | part)
    engine.add_pages(app, tmp_path)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        page = (await client.get("/tree")).text
    said = ' data-kept="yes"' if kept else ""
    assert page == f'<!doctype html>\n<html{said} lang="en">the page'


@pytest.mark.parametrize(
    "address",
    [
        "/%5C%5Cserver%5Cshare%5Cx.png",
        "//server/share/x.png",
        "/map/%5C%5Cserver%5Cshare%5Cx.png",
        "/C:%5CWindows%5Cwin.ini",
        "/assets/..%5C..%5Csecret.txt",
        "/assets/NUL",
        "/%00",
    ],
)
async def test_an_address_outside_the_pages_is_never_looked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    r"""Windows signs in to \\server when a program only asks whether a file is there: so a link
    in a life story could have it sign in to a computer of the writer's choosing."""
    (tmp_path / "index.html").write_text("<!doctype html>the page", encoding="utf-8")
    app = FastAPI()
    engine.add_pages(app, tmp_path)
    looked_for: list[str] = []

    def resolve(self: Path, strict: bool = False) -> Path:
        looked_for.append(str(self))
        return self

    monkeypatch.setattr(Path, "resolve", resolve)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        answer = await client.get(httpx.URL("http://test", raw_path=address.encode()))
    assert answer.status_code == 404 or answer.text == "<!doctype html>the page"
    assert looked_for == []


def app_with(updates: object) -> httpx.AsyncClient:
    app = FastAPI()
    engine.add_desktop_routes(app, Path("."), {"app": "0.1.0"}, updates)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_the_pages_ask_the_shell_to_look_once_at_a_time(
    capsys: pytest.CaptureFixture[str],
) -> None:
    updates = engine.Updates("0.1.0")
    async with app_with(updates) as pages:
        first = await pages.post("/api/desktop/update/check")
        again = await pages.post("/api/desktop/update/check")
        assert first.json()["checking"] is True
        assert again.json()["checking"] is True
        assert said(capsys) == ["check-updates"]  # asked once, not twice

        updates.hear("update-none")
        state = (await pages.get("/api/desktop/update")).json()
        assert state == {
            "current": "0.1.0",
            "available": None,
            "checking": False,
            "checked_at": state["checked_at"],
            "problem": None,
        }


async def test_restarting_needs_a_new_version(capsys: pytest.CaptureFixture[str]) -> None:
    updates = engine.Updates("0.1.0")
    async with app_with(updates) as pages:
        refused = await pages.post("/api/desktop/update/restart")
        assert refused.status_code == 409
        assert refused.json()["detail"]["code"] == "no_update"
        assert said(capsys) == []

        updates.hear('update {"version": "0.2.0", "notes": ""}')
        started = await pages.post("/api/desktop/update/restart")
        assert started.status_code == 200
        assert said(capsys) == ["restart-to-update"]


def test_stop_still_stops_among_the_shell_s_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    updates = engine.Updates("0.1.0")
    stop = engine.Stop()
    monkeypatch.setattr(
        sys, "stdin", io.StringIO('update {"version": "0.2.0"}\nstop\nupdate-failed later\n')
    )
    stop.watch(updates)
    assert stop.asked.is_set()
    assert updates.state()["available"] == {"version": "0.2.0", "notes": ""}
    assert updates.state()["problem"] is None  # nothing after "stop" is read


def test_neo4j_stops_before_the_shell_ends_a_busy_engine(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The shell ends the engine 45 seconds after asking. Ended so, on the Mac and Linux, it left
    Neo4j running with the family's database: the family couldn't open until a restart."""
    waits: list[float] = []

    class Own:
        def stop(self, timeout: float) -> str:
            waits.append(timeout)
            return "stopped cleanly"

    def ended(code: int) -> None:
        raise SystemExit(code)

    monkeypatch.setattr(engine.os, "_exit", ended)
    monkeypatch.setattr(engine, "STOPPED_WITHIN", 12.05)  # as if 31 seconds had gone by
    monkeypatch.setattr(sys, "stdin", io.StringIO("stop\n"))
    stop = engine.Stop()
    stop.watch()
    with pytest.raises(SystemExit):
        stop.in_time(Own())
    assert said(capsys) == ["stopping-database", "stopped"]
    assert 5 <= waits[0] <= 12.05

    # Not when the engine is at that itself.
    stop.leaving.set()
    stop.in_time(Own())
    assert said(capsys) == []

    # And in all, with time to spare: requests, then Neo4j, within the shell's 45 seconds.
    monkeypatch.undo()
    assert engine.REQUESTS_WITHIN < engine.STOPPED_WITHIN - engine.NEO4J_NEEDS
    assert engine.STOPPED_WITHIN < 45


def test_a_stop_breaks_off_the_first_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It went on until the shell ended the engine, 45 seconds later: a slow way out for who
    opened AncesTree on a poor connection. What came stays, and the next start carries on."""
    came: list[int] = []

    class Fetching:
        def install(self, progress: Any) -> bool:
            for done in (1, 2, 3):
                came.append(done)
                if done == 2:
                    stop.asked.set()
                progress("neo4j", done, 3)
            return True

    stop = engine.Stop()
    with pytest.raises(engine.StoppedError):
        engine.install(Fetching(), stop)
    assert came == [1, 2]


@pytest.mark.parametrize(
    ("trouble", "why"),
    [
        (URLError("no internet"), None),
        (HTTPError("https://dist.neo4j.org", 503, "Busy", Message(), None), None),
        (
            HTTPError("https://dist.neo4j.org/a.zip", 404, "Not Found", Message(), None),
            "isn't at dist.neo4j.org any more",
        ),
        (ConnectionResetError(10054, "reset"), None),
        (engine.CutOffError("jre.zip was cut off"), None),
        (OSError(errno.ENOSPC, "No space left on device"), "disk is full"),
        (PermissionError(errno.EACCES, "Access is denied", "C:/lib"), "Access is denied"),
        (engine.FetchError("jre.zip didn't match its fingerprint"), "match its fingerprint"),
    ],
)
def test_the_internet_is_blamed_only_for_what_it_did(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    trouble: Exception,
    why: str | None,
) -> None:
    """A full disk read "AncesTree needs the internet this once", for ever, on a computer whose
    internet was fine; so would an old AncesTree installed years on, once what it fetches is gone
    from where it was."""

    class Fetching:
        def install(self, progress: Any) -> bool:
            raise trouble

    stop = engine.Stop()
    monkeypatch.setattr(stop.asked, "wait", lambda _: True)
    with pytest.raises(engine.StoppedError):
        engine.install(Fetching(), stop)
    [told] = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert told["stage"] == "waiting-for-internet"
    if why is None:
        assert told["why"] is None
    else:
        assert why in told["why"]
    page = (Path(__file__).parents[1] / "loading" / "index.html").read_text(encoding="utf-8")
    assert "event.why" in page


# Several families on one computer (0.4.0)


def families_app(root: Path, external: bool = False) -> tuple[httpx.AsyncClient, object]:
    families = engine.Families.load(root, "Keluarga Contoh")
    app = FastAPI()
    engine.add_family_routes(app, families, families.open, external=external)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return client, families


async def test_families_are_added_renamed_removed_and_put_back(tmp_path: Path) -> None:
    pages, _ = families_app(tmp_path)
    async with pages:
        listed = (await pages.get("/api/desktop/families")).json()
        assert [family["name"] for family in listed["families"]] == ["Keluarga Contoh"]
        assert listed["single"] is False

        added = (await pages.post("/api/desktop/families", json={"name": "Keluarga Ibu"})).json()
        mothers = added["added"]
        assert [family["name"] for family in added["families"]] == [
            "Keluarga Contoh",
            "Keluarga Ibu",
        ]
        renamed = await pages.patch(f"/api/desktop/families/{mothers}", json={"name": "Ibu"})
        assert [family["name"] for family in renamed.json()["families"]][1] == "Ibu"

        open_one = listed["open"]
        refused = await pages.delete(f"/api/desktop/families/{open_one}")
        assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "family_open")
        removed = (await pages.delete(f"/api/desktop/families/{mothers}")).json()
        assert [family["name"] for family in removed["removed"]] == ["Ibu"]
        back = await pages.post(f"/api/desktop/families/removed/{mothers}/put-back")
        assert [family["name"] for family in back.json()["families"]][1] == "Ibu"

        missing = await pages.patch("/api/desktop/families/0000000000000000", json={"name": "X"})
        assert missing.status_code == 404


async def test_the_example_family_is_added_as_a_family_of_its_own_once(tmp_path: Path) -> None:
    """The example family: added once, filled as it first opens, and the same one again
    after that; never with a database of the developer's own."""
    pages, _ = families_app(tmp_path)
    async with pages:
        added = (await pages.post("/api/desktop/families/example")).json()
        example = added["added"]
        shown = {family["id"]: family for family in added["families"]}
        assert (shown[example]["name"], shown[example]["example"]) == ("Keluarga Contoh", True)
        assert engine.Families.load(tmp_path).get(example).fill is True
        again = (await pages.post("/api/desktop/families/example")).json()
        assert again["added"] == example
        assert len(again["families"]) == 2
    single, _ = families_app(tmp_path / "single", external=True)
    async with single:
        refused = await single.post("/api/desktop/families/example")
        assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "one_database")


async def test_opening_another_family_asks_the_shell_to_start_again_on_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pages, _ = families_app(tmp_path)
    async with pages:
        added = (await pages.post("/api/desktop/families", json={"name": "Keluarga Ibu"})).json()
        said(capsys)
        opening = (await pages.post(f"/api/desktop/families/{added['added']}/open")).json()
        assert opening["opening"] == "Keluarga Ibu"
        lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        assert [(line["stage"], line["family"]) for line in lines] == [("restart", "Keluarga Ibu")]
        assert engine.Families.load(tmp_path).open.id == added["added"]  # opened at the start


async def test_a_family_from_a_backup_keeps_its_id_and_is_restored_as_it_opens(
    tmp_path: Path,
) -> None:
    from ancestree.config import WhichFamily
    from ancestree.exchange.backup import write_archive

    graph = {"schema_version": 9, "people": [], "links": [], "relationship_kinds": []}
    family = WhichFamily("3f9c0a1b2c3d4e5f", "Keluarga Ibu")
    archive = write_archive(graph, tmp_path / "elsewhere", tmp_path / "made", family=family).path
    pages, _ = families_app(tmp_path / "app")
    async with pages:
        with archive.open("rb") as file:
            added = await pages.post(
                "/api/desktop/families/from-backup", files={"file": (archive.name, file)}
            )
        assert added.json()["added"] == "3f9c0a1b2c3d4e5f"
        again = engine.Families.load(tmp_path / "app")
        restored = again.get("3f9c0a1b2c3d4e5f")
        assert restored.name == "Keluarga Ibu"
        assert (again.places(restored).backups / restored.restore).is_file()

        with archive.open("rb") as file:
            twice = await pages.post(
                "/api/desktop/families/from-backup", files={"file": (archive.name, file)}
            )
        assert twice.json()["detail"]["code"] == "family_here"
        junk = await pages.post(
            "/api/desktop/families/from-backup", files={"file": ("x.zip", b"not a zip")}
        )
        assert (junk.status_code, junk.json()["detail"]["code"]) == (422, "bad_archive")


async def test_a_family_whose_backup_couldnt_be_put_in_place_can_be_added_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It was listed before its backup was there: it opened empty, and adding it again was
    refused, as it was on this computer already."""
    from ancestree.config import WhichFamily
    from ancestree.exchange.backup import write_archive
    from ancestree.storage import files

    graph = {"schema_version": 9, "people": [], "links": [], "relationship_kinds": []}
    family = WhichFamily("3f9c0a1b2c3d4e5f", "Keluarga Ibu")
    archive = write_archive(graph, tmp_path / "elsewhere", tmp_path / "made", family=family).path
    pages, _ = families_app(tmp_path / "app")
    replace = os.replace

    def in_use(source: Any, target: Any) -> None:
        if Path(target).parent.name == "backups":
            raise PermissionError(13, "The process cannot access the file")
        replace(source, target)

    async with pages:
        before = (await pages.get("/api/desktop/families")).json()
        with monkeypatch.context() as patched, archive.open("rb") as file:
            patched.setattr(files, "_WAITS", (0.0,))
            patched.setattr(os, "replace", in_use)
            failed = await pages.post(
                "/api/desktop/families/from-backup", files={"file": (archive.name, file)}
            )
        assert "a file it needs" in failed.json()["detail"]["message"]
        assert (await pages.get("/api/desktop/families")).json() == before
        with archive.open("rb") as file:
            added = await pages.post(
                "/api/desktop/families/from-backup", files={"file": (archive.name, file)}
            )
        assert added.json()["added"] == "3f9c0a1b2c3d4e5f"


def test_a_family_closed_as_it_first_opens_is_restored_the_next_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Noted as done before it began: closed as its backup was put in place, it was empty from
    then on. Tried once more, and no more after that: it may be the backup that stops it."""
    families = engine.Families.load(tmp_path, "Keluarga Contoh")
    families.note(families.open_id, restore="ancestree-backup-2026-12-01T09-00-00.zip")
    asked: list[bool] = []

    def closed(settings: Any, **_: Any) -> None:
        asked.append(settings.restore_first is not None)
        raise engine.StoppedError

    monkeypatch.setenv("ANCESTREE_NEO4J_URI", "bolt://127.0.0.1:9")
    monkeypatch.setattr(engine, "create_app", closed)
    monkeypatch.setattr(engine, "trust_what_the_computer_trusts", lambda: None)
    monkeypatch.setattr(os, "umask", lambda mask: 0)
    for _ in range(3):
        engine.main(["--data", str(tmp_path)])
    assert asked == [True, True, False]


def test_a_family_restored_as_it_opened_isnt_the_next_time(tmp_path: Path) -> None:
    families = engine.Families.load(tmp_path, "Keluarga Contoh")
    families.note(families.open_id, restore="ancestree-backup-2026-12-01T09-00-00.zip")
    assert families.first_filled(families.open_id)[0]
    families.filled(families.open_id)
    assert engine.Families.load(tmp_path).first_filled(families.open_id) == ("", False)


async def test_a_database_of_ones_own_keeps_one_family(tmp_path: Path) -> None:
    pages, _ = families_app(tmp_path, external=True)
    async with pages:
        assert (await pages.get("/api/desktop/families")).json()["single"] is True
        refused = await pages.post("/api/desktop/families", json={"name": "Keluarga Ibu"})
        assert refused.json()["detail"]["code"] == "one_database"


# Removing AncesTree, with the backups safe. Made-up folders, and a stand-in for the bin:
# nothing here starts an uninstaller, or sends anything to this computer's own bin.


def removing_app(root: Path, installed: bool) -> tuple[httpx.AsyncClient, Any]:
    families = engine.Families.load(root, "Keluarga Contoh")
    app = FastAPI()
    engine.add_removing_routes(app, families, root, installed=installed)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return client, families


async def test_removing_says_what_goes_and_saves_every_familys_backups_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    pages, families = removing_app(tmp_path / "app", installed=True)
    added = families.add("Keluarga Ibu")
    backups = families.places(added).backups
    (backups / "ancestree-backup-2026-11-02T09-00-00.zip").write_bytes(b"made up")
    setup = families.places(added).data / "familyfolder" / "setup.json"
    setup.parent.mkdir(parents=True)
    setup.write_text(json.dumps({"role": "keeper"}), encoding="utf-8")
    # One in the Trash, whose backups are kept too (the user's answer of 19 Nov 2026).
    binned = families.add("Keluarga Ayah")
    (families.places(binned).backups / "ancestree-backup-2026-11-03T09-00-00.zip").write_bytes(
        b"made up too"
    )
    families.remove(binned.id)
    stick = tmp_path / "USB stick"
    stick.mkdir()
    async with pages:
        here = (await pages.get("/api/desktop/removing")).json()
        assert here["installed"] is True
        assert here["kept"] == "AncesTree backups"
        found = [
            (f["name"], f["keeper"], f["backups"], f["open"], f["removed"])
            for f in here["families"]
        ]
        assert found == [
            ("Keluarga Contoh", False, 0, True, False),
            ("Keluarga Ibu", True, 1, False, False),
            ("Keluarga Ayah", False, 1, False, True),
        ]
        saved = (
            await pages.post("/api/desktop/removing/save-backups", json={"folder": str(stick)})
        ).json()
        assert saved == {
            "folder": str(stick / "AncesTree backups"),
            "families": 2,
            "backups": 2,
            "copied": 2,
        }
        assert (stick / "AncesTree backups" / "Keluarga Ayah (removed)").is_dir()
        copy = (
            stick
            / "AncesTree backups"
            / "Keluarga Ibu"
            / "ancestree-backup-2026-11-02T09-00-00.zip"
        )
        assert copy.read_bytes() == b"made up"
        # Counted as copied elsewhere from now, for the uninstaller's warning.
        assert engine.Families.load(tmp_path / "app").get(added.id).saved
        nowhere = await pages.post(
            "/api/desktop/removing/save-backups", json={"folder": str(tmp_path / "unplugged")}
        )
        assert (nowhere.status_code, nowhere.json()["detail"]["code"]) == (409, "no_such_folder")

        def full(*_: object) -> None:
            raise OSError(errno.ENOSPC, "No space left on device")

        with monkeypatch.context() as patched:
            patched.setattr(engine.removing, "save_backups", full)
            spoilt = await pages.post(
                "/api/desktop/removing/save-backups", json={"folder": str(stick)}
            )
        assert spoilt.json()["detail"]["message"] == (
            "The backups couldn't be saved there: the disk is full."
        )

        said(capsys)
        removed = await pages.post("/api/desktop/removing/remove", json={"families": "delete"})
        assert removed.json() == {"removing": "delete"}
        lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        assert [(line["stage"], line["families"]) for line in lines] == [("remove", "delete")]
        wrong = await pages.post("/api/desktop/removing/remove", json={"families": "all"})
        assert wrong.status_code == 422


async def test_an_engine_run_from_the_code_removes_nothing_and_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A practice engine, as while developing: never an installed AncesTree's, so the shell is
    never asked, and the page says why."""
    pages, _ = removing_app(tmp_path, installed=False)
    async with pages:
        assert (await pages.get("/api/desktop/removing")).json()["installed"] is False
        refused = await pages.post("/api/desktop/removing/remove", json={"families": "delete"})
        assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "not_installed")
        assert "nothing was done" in refused.json()["detail"]["message"]
    assert said(capsys) == []
    assert engine.installed_app() is None  # not packed: no app of its own


PAGES = Path(__file__).parents[2] / "frontend" / "src" / "api" / "desktop.ts"


def as_the_pages_have_it(name: str) -> dict[str, dict[str, bool]]:
    """An interface of the pages' `api/desktop.ts`, written by hand: its fields by where they are
    ("" for its own, "families" for each of those), and whether each may be left out."""
    text = re.sub(r"//.*", "", PAGES.read_text(encoding="utf-8"))
    found: dict[str, dict[str, bool]] = {"": {}}
    inside, last = [""], ""
    for field, may, brace in re.findall(
        r"(\w+)(\??):|([{}])", text.split(f"export interface {name} {{", 1)[1]
    ):
        if field:
            found[inside[-1]][field] = may == "?"
            last = field
        elif brace == "{":
            inside.append(last)
            found[last] = {}
        else:
            inside.pop()
            if not inside:
                break
    return found


def held_together(answer: dict[str, Any], fields: dict[str, bool]) -> None:
    """All the pages count on is in the engine's answer, and all of the answer is in theirs."""
    needed = {field for field, may in fields.items() if not may}
    assert needed <= answer.keys() <= fields.keys()


async def test_the_pages_have_the_desktop_routes_answers_as_the_engine_gives_them(
    tmp_path: Path,
) -> None:
    """These routes aren't in the API's schema, so the pages' types for them are written by hand,
    and nothing else would notice a field renamed on one side."""
    updates = engine.Updates("0.2.0")
    updates.hear('update {"version": "0.3.0", "notes": "New."}')
    update = as_the_pages_have_it("DesktopUpdate")
    held_together(updates.state(), update[""])
    held_together(updates.state()["available"], update["available"])

    app = tmp_path / "app"
    pages, _ = families_app(app)
    listed, one = as_the_pages_have_it("DesktopFamilies"), as_the_pages_have_it("DesktopFamily")
    async with pages:
        added = (await pages.post("/api/desktop/families", json={"name": "Keluarga Ibu"})).json()
        held_together(added, listed[""])
        for family in added["families"]:
            held_together(family, one[""])
        await pages.delete(f"/api/desktop/families/{added['added']}")
        gone = (await pages.get("/api/desktop/families")).json()
        held_together(gone["removed"][0], listed["removed"])
        opened = await pages.post(f"/api/desktop/families/{gone['open']}/open")
        held_together(opened.json(), listed[""])

    pages, _ = removing_app(app, installed=True)
    removing, saved = as_the_pages_have_it("Removing"), as_the_pages_have_it("BackupsSaved")
    async with pages:
        here = (await pages.get("/api/desktop/removing")).json()
        held_together(here, removing[""])
        held_together(here["families"][0], removing["families"])
        folder = {"folder": str(tmp_path)}
        copied = await pages.post("/api/desktop/removing/save-backups", json=folder)
        held_together(copied.json(), saved[""])


def test_what_the_shell_and_the_loading_page_wait_for_is_what_the_engine_says() -> None:
    """A stage is a word in three languages: renamed in one, AncesTree would open on "Starting…"
    and stay there, or never be asked to update."""
    desktop = Path(__file__).parents[1]
    said = set(
        re.findall(r'stage="([\w-]+)"', Path(__file__).with_name("engine.py").read_text("utf-8"))
    )
    shell = (desktop / "src-tauri" / "src" / "main.rs").read_text("utf-8")
    waits = set(re.findall(r'^ {16}Some\("([\w-]+)"\)', shell, re.M))
    assert {"ready", "restart", "remove", "in-step", "restart-to-update"} <= waits <= said
    own = set(re.findall(r'"stage": "([\w-]+)"', shell))  # the shell's own, to the page
    page = (desktop / "loading" / "index.html").read_text("utf-8")
    lines = page.split("const lines = {", 1)[1].split("\n      };", 1)[0]
    shown = set(re.findall(r'^ {8}"?([\w-]+)"?: ', lines, re.M))
    assert "preparing" in shown
    assert shown <= said | own


def test_the_data_folder_goes_to_the_bin_only_from_an_installed_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    engine.Families.load(tmp_path, "Keluarga Contoh")
    sent: list[Path] = []

    def binning(path: Path) -> str:
        sent.append(path)
        return "/the bin/app.ancestree.desktop"

    assert engine.move_to_bin(tmp_path, binning) is False  # run from the code: never
    assert said(capsys) == ["not-binned"]
    monkeypatch.setattr(engine, "FROZEN", True)
    monkeypatch.setattr(sys, "platform", "linux")
    assert engine.move_to_bin(tmp_path, binning) is True
    [line] = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert line == {"at": line["at"], "stage": "binned", "landed": "/the bin/app.ancestree.desktop"}
    assert sent == [tmp_path.resolve()]
    monkeypatch.setattr(sys, "platform", "win32")  # Windows' uninstaller does it there
    assert engine.move_to_bin(tmp_path, binning) is False
    assert sent == [tmp_path.resolve()]


def test_to_bin_moves_the_folder_before_anything_is_made_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The shell's last call on the Mac and Linux: nothing else of the engine runs, so nothing is
    written in the folder, and no families' list made where there was none."""
    moved: list[Path] = []

    def move(root: Path) -> bool:
        moved.append(root)
        return True

    monkeypatch.setattr(engine, "move_to_bin", move)
    engine.main(["--data", str(tmp_path / "gone"), "--to-bin"])
    assert moved == [tmp_path / "gone"]
    assert not (tmp_path / "gone").exists()


def test_the_note_is_kept_on_windows_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    families = engine.Families.load(tmp_path, "Keluarga Contoh")
    monkeypatch.setattr(sys, "platform", "darwin")
    engine.keep_note(families)
    assert not (tmp_path / "uninstall.ini").exists()
    monkeypatch.setattr(sys, "platform", "win32")
    engine.keep_note(families)
    assert (tmp_path / "uninstall.ini").read_bytes().startswith(b"\xff\xfe")


def test_the_first_family_is_named_after_its_family_folder(tmp_path: Path) -> None:
    assert engine.first_name(tmp_path) == "My family"
    setup = tmp_path / "family" / "familyfolder" / "setup.json"
    setup.parent.mkdir(parents=True)
    setup.write_text(json.dumps({"family": "Keluarga Contoh"}), encoding="utf-8")
    assert engine.first_name(tmp_path) == "Keluarga Contoh"


def test_the_shell_s_sync_now_reaches_the_family_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    class Folder:
        def sync_soon(self) -> None:
            asked.append("sync")

    stop = engine.Stop()
    stop.app = FastAPI()
    stop.app.state.family_folder = Folder()
    monkeypatch.setattr(sys, "stdin", io.StringIO("sync\nstop\n"))
    stop.watch(engine.Updates("0.1.0"))
    assert asked == ["sync"]


def test_the_icon_by_the_clock_says_how_the_family_stands() -> None:
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    now = datetime.now(UTC)
    folder = SimpleNamespace(
        setup=SimpleNamespace(recovering=False),
        last_sync=now,
        syncing=False,
        went_through=True,
        trouble="",
        still_to_arrive=False,
        drive=object(),
        computer=SimpleNamespace(role="viewer"),
    )
    line = engine.in_step_line(folder, "Keluarga Contoh")
    assert line.startswith("AncesTree · Keluarga Contoh · in step at ")
    assert len(line) <= 127  # Windows shows no more
    # One removed hears so each minute, its rounds going through: never "in step" with a family
    # that no longer reaches it.
    folder.computer.role = "removed"
    line = engine.in_step_line(folder, "A" * 200)
    assert line.endswith(" · removed from the family: nothing new arrives")
    assert len(line) <= 127
    folder.computer.role = "waiting"  # nor one that isn't in the family yet
    line = engine.in_step_line(folder, "Keluarga Contoh")
    assert line == "AncesTree · Keluarga Contoh · waiting to be let in"
    folder.computer.role = "viewer"
    # Nor one the family is still on its way to, or that has lost some of it, or that its record
    # went on without: as the top of the window says it.
    stands: list[tuple[dict[str, object], str]] = [
        ({"still_to_arrive": True}, "on its way here"),
        ({"setup": SimpleNamespace(recovering=True)}, "on its way here"),
        ({"trouble": "files"}, "photos or stories missing here: see Settings"),
        ({"trouble": "behind"}, "not in step: see Settings"),
    ]
    for told, words in stands:
        line = engine.in_step_line(SimpleNamespace(**{**vars(folder), **told}), "A" * 200)
        assert line.endswith(f" · {words}")
        assert len(line) <= 127
    folder.syncing = True
    assert engine.in_step_line(folder, "Keluarga Contoh").endswith("keeping in step…")
    folder.syncing, folder.went_through = False, False
    assert "not in step since" in engine.in_step_line(folder, "Keluarga Contoh")
    # A day in another year says which: over a year ago read as a few weeks.
    folder.last_sync = now - timedelta(days=400)
    line = engine.in_step_line(folder, "A" * 200)
    assert f" {folder.last_sync.astimezone().year}, " in line
    assert len(line) <= 127
    folder.drive = None
    assert engine.in_step_line(folder, "Keluarga Contoh").endswith("sign in to Google, in Settings")
    folder.setup = None
    assert engine.in_step_line(folder, "A" * 200) == "AncesTree · " + "A" * 40


def test_the_families_list_says_a_computer_was_removed_or_waits_to_be_let_in() -> None:
    from types import SimpleNamespace

    folder = SimpleNamespace(setup=None, computer=None)
    assert engine.part_in(folder) == ""
    folder.setup = SimpleNamespace(role="member")
    assert engine.part_in(folder) == "member"  # its keys not read: what's known of it
    for role, part in [
        ("viewer", "member"),
        ("trusted", "member"),
        ("waiting", "waiting"),
        ("removed", "removed"),
    ]:
        folder.computer = SimpleNamespace(role=role)
        assert engine.part_in(folder) == part
    folder.setup.role = folder.computer.role = "keeper"
    assert engine.part_in(folder) == "keeper"


def test_a_packed_engine_takes_no_development_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    """Another program setting them can't point a release at another database, Neo4j, Google
    client, or a copy's app of its own for the copies a family sends (0.4.2); nor at another
    server to send an address looked up online to."""
    for name in engine.DEVELOPMENT_SETTINGS:
        monkeypatch.setenv(name, "planted")
    monkeypatch.setenv("ANCESTREE_SESSION", "f" * 64)  # the shell's own word to the engine
    engine.drop_development_settings()
    import os

    assert [name for name in engine.DEVELOPMENT_SETTINGS if name in os.environ] == []
    assert os.environ["ANCESTREE_SESSION"] == "f" * 64
    assert "ANCESTREE_COPY_APP" in engine.DEVELOPMENT_SETTINGS
    assert "ANCESTREE_NEO4J_URI" in engine.DEVELOPMENT_SETTINGS
    assert "PHOTON_URL" in engine.DEVELOPMENT_SETTINGS  # the Settings field photon_url's


def test_a_packed_engine_takes_no_development_setting_in_small_letters_either(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The app's settings read the environment in capitals or not: on the Mac and Linux,
    `photon_url` is a name of its own, which another program could set (0.8.0)."""
    import os

    from pydantic import SecretStr

    from ancestree.config import Settings

    monkeypatch.setenv("photon_url", "http://planted.example/api/")
    monkeypatch.setenv("Ancestree_Neo4j_Uri", "bolt://planted.example:7687")
    engine.drop_development_settings()
    assert [name for name in os.environ if name.upper() in engine.DEVELOPMENT_SETTINGS] == []
    settings = Settings(_env_file=None, neo4j_password=SecretStr("x"), data_dir=tmp_path)
    assert settings.photon_url == "https://photon.komoot.io/api/"


def test_the_engine_may_open_as_many_files_as_the_map_packs_need() -> None:
    """A Mac starts a program with 256 files open at most, and each map pack read holds one: the
    engine asks for as many as the system lets it have, up to 10,240 (0.8.0)."""
    assert engine.more_open_files() >= 256
    if sys.platform != "win32":
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        assert soft == resource.RLIM_INFINITY or soft >= min(10_240, hard)


def test_the_engine_trusts_what_the_computer_trusts() -> None:
    """Every Mac build before 0.8.6 looked for the certificates it trusts in a folder Homebrew
    keeps on the machine that built it, so a Mac without it reached nothing, and said "No
    internet". The engine hands the checking to the computer, as it starts, before the
    families are read and anything reaches the internet."""
    import inspect
    import ssl

    import truststore

    try:
        engine.trust_what_the_computer_trusts()
        assert isinstance(ssl.create_default_context(), truststore.SSLContext)
    finally:
        truststore.extract_from_ssl()
    assert not isinstance(ssl.create_default_context(), truststore.SSLContext)
    main = inspect.getsource(engine.main)
    assert main.index("trust_what_the_computer_trusts()") < main.index("Families.load(")


def test_a_packed_engine_has_no_test_pages() -> None:
    """The test pages' made-up families (/api/sample/…) only from the code: a packed engine,
    as every release is, builds the app without them."""
    import inspect

    main = inspect.getsource(engine.main)
    assert "create_app(settings, on_round=in_step, docs=False, samples=not FROZEN)" in main


def test_an_install_is_tidied_of_what_earlier_updates_left(tmp_path: Path) -> None:
    """Every Windows update before 0.8.1 left the earlier version's files beside the new ones,
    so the engine called itself 0.3.1 since 0.4.0. At its start, an install takes away
    every file not among its own, as listed as it was built, and the folders that leaves empty;
    never a file of its own, and nothing without the list."""
    own = [
        "ancestree-engine.exe",
        "_internal/ancestree-0.8.1.dist-info/METADATA",
        "_internal/ancestree/VERSION",
        "_internal/pages/index.html",
        "_internal/pages/assets/index-new.js",
    ]
    left = [
        "_internal/ancestree-0.3.1.dist-info/METADATA",
        "_internal/ancestree-0.8.0.dist-info/METADATA",
        "_internal/pages/assets/index-old.js",
    ]
    for name in [*own, *left]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(name, encoding="utf-8")
    assert engine.tidy_install(tmp_path) == 0  # no list: as while developing, nothing goes
    (tmp_path / engine.INSTALLED).write_text("\n".join(own) + "\n", encoding="utf-8")

    assert engine.tidy_install(tmp_path) == 3
    found = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert found == sorted([*own, engine.INSTALLED])
    assert not (tmp_path / "_internal" / "ancestree-0.3.1.dist-info").exists()
    assert (tmp_path / "_internal" / "pages" / "assets").is_dir()
    assert engine.tidy_install(tmp_path) == 0  # tidy already


def test_the_shells_log_keeps_only_its_newest_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The shell only adds to its log, a line a minute while a family keeps in step: each start
    cuts it to its last lines, each whole, and leaves a short one as it is."""

    class ReachedError(Exception):
        pass

    def stop_here(*_: object) -> None:
        raise ReachedError

    monkeypatch.setattr(engine.Families, "load", stop_here)
    log = tmp_path / "logs" / "shell.log"
    log.parent.mkdir()
    lines = [f"{1_791_000_000 + n * 60} engine: in step {n:06}\n".encode() for n in range(60_000)]
    log.write_bytes(b"".join(lines))
    with pytest.raises(ReachedError):
        engine.main(["--data", str(tmp_path)])

    left = log.read_bytes().splitlines(keepends=True)
    assert 900_000 < log.stat().st_size <= 1_000_000
    assert left == lines[-len(left) :]
    assert [path.name for path in log.parent.iterdir()] == ["shell.log"]
    with pytest.raises(ReachedError):
        engine.main(["--data", str(tmp_path)])
    assert log.read_bytes().splitlines(keepends=True) == left  # short enough: as it was


def test_the_shell_and_its_engine_say_when_their_versions_differ() -> None:
    assert engine.versions_differ("0.8.1", "0.8.0")
    assert not engine.versions_differ("0.8.1", "0.8.1")
    assert not engine.versions_differ("", "0.8.1")  # started by hand, with no shell


def test_the_engines_version_is_its_builds_own(tmp_path: Path) -> None:
    """Written beside the package as the engine is built, so no earlier version's record speaks
    for it; while developing, as installed."""
    from ancestree import built_version

    (tmp_path / "VERSION").write_text("0.8.1\n", encoding="utf-8")
    assert built_version(tmp_path) == "0.8.1"
    from importlib.metadata import version

    assert built_version(tmp_path / "nowhere") == version("ancestree")


def test_the_windows_installer_replaces_the_engines_folder_whole() -> None:
    """Tauri's installer writes the new version's files over the old and leaves the rest: the
    hook takes the engine's folder away first, but only a folder that's the engine's."""
    hooks = (Path(__file__).parents[1] / "src-tauri" / "windows" / "hooks.nsh").read_text(
        encoding="utf-8"
    )
    before = hooks.split("!macro NSIS_HOOK_PREINSTALL", 1)[1].split("!macroend", 1)[0]
    assert r'${FileExists} "$INSTDIR\engine\ancestree-engine.exe"' in before
    assert r'RMDir /r "$INSTDIR\engine"' in before


def test_every_package_in_the_engine_comes_with_its_licence() -> None:
    """Nearly every licence asks that it goes wherever the code does. Among them are the ones
    pillow-heif's libraries are under, the GPL's, with where their source is."""
    import licences

    needed = licences.needed("ancestree")
    assert {"neo4j", "pillow-heif", "starlette", "websockets"} <= set(needed)  # an extra's too
    assert not {"pytest", "mypy", "pyinstaller"} & set(needed)
    for name, package in needed.items():
        found = licences.texts(name, package)
        assert found, name
        assert all(text.stat().st_size for text in found), name
    names = {f"{folder}/{Path(text).name}" for text, folder in licences.gathered()}
    assert "licences/pillow-heif/LICENSES_bundled.txt" in names
    assert "licences/neo4j/NOTICE.txt" in names
    if sys.platform == "win32":
        assert "licences/python/LICENSE.txt" in names
    spec = Path(__file__).with_name("engine.spec").read_text(encoding="utf-8")
    assert "*gathered()," in spec
    # And the pages' own packages', which Vite writes as it builds them: never packed without.
    assert '("index.html", "licences.md")' in spec


def test_the_engine_leaves_out_what_checks_and_tests_the_code() -> None:
    """pydantic's plug-in for mypy brought mypy into every install, and its compiled parts."""
    spec = Path(__file__).with_name("engine.spec").read_text(encoding="utf-8")
    left_out = spec.split("excludes=[", 1)[1].split("\n    ],", 1)[0]
    for name in ("pytest", "_pytest", "mypy", "pydantic.mypy", "pydantic.v1.mypy", "setuptools"):
        assert f'"{name}"' in left_out, name
