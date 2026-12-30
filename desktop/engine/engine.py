"""The desktop app's engine: AncesTree's pages and API, on the app's own Neo4j.

The desktop shell starts it with --managed, reads one JSON line per event from its output,
and writes "stop" to its input, or closes it, to stop it; it stops at once, even while
Neo4j is still starting. By hand, from backend/:

    uv run python ../desktop/engine/engine.py --data <folder>

The shell passes a secret made for each start in ANCESTREE_SESSION, and then only its window
gets in (ancestree/desktop/guard.py). A backup is made each day, into the family's backups/,
the last 30 kept.

The data folder can hold several families, each apart (0.4.0; ancestree/desktop/families.py).
The engine opens the one families.json names, with its folders alone. Opening another, from the
app, says "restart" to the shell, which starts the engine again on it.

With ANCESTREE_NEO4J_URI and ANCESTREE_NEO4J_PASSWORD set, it uses that Neo4j instead, yours
in Docker for example, and starts none of its own. With ANCESTREE_NEO4J_RUNTIME set, its own
Neo4j runs from the Neo4j and Java already fetched there, as in the tests.

Whatever it fetches, it checks the certificate as the computer itself does (0.8.6, D89).

Settings → About's Remove AncesTree from this computer… (D88) asks it to save the backups to a
folder, then tells the shell, which removes the app. On Windows, it keeps a note for the
uninstaller in the data folder (ancestree/desktop/removing.py). On the Mac and Linux, the shell
runs it again with --to-bin once it has stopped, to move the data folder to the Bin. An engine
run from the code is never an installed AncesTree's: it removes nothing, and says so.
"""

from __future__ import annotations

import argparse
import asyncio
import errno
import json
import mimetypes
import os
import platform
import socket
import ssl
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from http.client import HTTPException
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

import truststore
import uvicorn
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, SecretStr, StringConstraints

from ancestree import __version__
from ancestree.config import Settings
from ancestree.desktop import removing
from ancestree.desktop.downloads import documents_folder, downloads_folder
from ancestree.desktop.families import Families, FamiliesError, Family
from ancestree.desktop.guard import PageHeaders, SessionGuard
from ancestree.desktop.removing import RemovingError
from ancestree.domain.plain import plainly
from ancestree.exchange.copy_app import PREBUILT
from ancestree.exchange.locked import MAGIC, LockedError, key_for, unlock
from ancestree.exchange.restore import ArchiveError, read_info, safe_parts
from ancestree.main import create_app
from ancestree.ownneo4j.runtime import (
    NEO4J_VERSION,
    CutOffError,
    FetchError,
    Runtime,
    runtime_place,
)
from ancestree.ownneo4j.server import OwnNeo4j, StoppedError, send_ctrl_c
from ancestree.seed.example import NAME as EXAMPLE_NAME
from ancestree.services.familyfolder import FamilyFolder
from ancestree.storage.files import moved
from ancestree.storage.system_bin import bin_name, folder_to_bin

FROZEN = getattr(sys, "frozen", False)
# For development and tests alone (0.4.2): a packed engine, as every release is, takes none of
# these from its environment, so no other program can point it at another database, Neo4j,
# Google client, a copy's app of its own making for the copies a family sends, or another
# server to send an address looked up online to.
DEVELOPMENT_SETTINGS = (
    "ANCESTREE_NEO4J_URI",
    "ANCESTREE_NEO4J_PASSWORD",
    "ANCESTREE_NEO4J_USER",
    "ANCESTREE_NEO4J_DATABASE",
    "ANCESTREE_NEO4J_RUNTIME",
    "ANCESTREE_GOOGLE_CLIENT",
    PREBUILT,
    "PHOTON_URL",
    "ANCESTREE_DOWNLOADS",
)


def emit(**event: Any) -> None:
    """One line of JSON for the shell. Once the shell has gone, crashed or force-quit, there's
    no one to tell, and the engine carries on: stopping Neo4j matters more."""
    line = json.dumps({"at": datetime.now(UTC).isoformat(timespec="seconds"), **event})
    try:
        print(line, flush=True)
    except OSError:  # the pipe is broken: EPIPE, or EINVAL on Windows
        # Python flushes its output again as it exits: send it nowhere, so that can't fail.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def pages_folder() -> Path:
    """The built app: inside the engine when frozen, frontend/dist when run from the code."""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", "")) / "pages"
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


def helper_command() -> list[str]:
    """How to run the Ctrl+C helper: this engine again when frozen, Python otherwise."""
    if FROZEN:
        return [sys.executable, "--send-ctrl-c"]
    return [sys.executable, "-m", "ancestree.ownneo4j.server"]


def kept_by_the_keeper(app: FastAPI) -> bool:
    """Whether nothing of the family is changed on this computer, as the pages work it out from
    the family folder's state (`useKeptByTheKeeper`): a viewer's, one waiting, one removed or
    one the family is still to arrive on; or the keeper's while it's offered to another."""
    folder: FamilyFolder | None = getattr(app.state, "family_folder", None)
    if folder is None or folder.editing:
        return folder is not None and folder.offering
    return not folder.proposing or folder.still_to_arrive


def add_pages(app: FastAPI, pages: Path) -> None:
    """The app's pages at every address but /api, where the app's own router takes over. A
    file the pages fetch that isn't there is not found, never the page: the map's fonts and
    icons would be read as the page otherwise."""
    # Windows can map .js to text/plain in its registry; browsers refuse such a module.
    for kind, suffix in (
        ("text/javascript", ".js"),
        ("text/css", ".css"),
        ("image/svg+xml", ".svg"),
        ("font/woff2", ".woff2"),
        ("application/json", ".json"),
        ("image/webp", ".webp"),
        ("application/x-protobuf", ".pbf"),
    ):
        mimetypes.add_type(kind, suffix)
    root = pages.resolve()
    index = root / "index.html"
    not_found = JSONResponse(
        {"detail": {"code": "not_found", "message": "Nothing at this address"}},
        status_code=404,
    )

    def page_file(path: str) -> Path | None:
        """The pages' file at this address, or None. Only a plain address is looked for on the
        disk: joined to a folder, "\\\\server\\x" is that server's, and just asking whether it's
        there has Windows sign in to it."""
        parts = path.split("/")
        if not safe_parts(parts):
            return None
        file = root.joinpath(*parts).resolve()
        return file if file.is_file() and file.is_relative_to(root) else None

    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    async def page(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            return not_found
        if (file := page_file(path)) is not None:
            return FileResponse(file)
        if path.startswith(("assets/", "map/")):
            return not_found
        if not kept_by_the_keeper(app):
            return FileResponse(index)
        # Said with the page: until it had asked, Add person and Undo showed for a moment.
        text = await asyncio.to_thread(index.read_text, encoding="utf-8")
        return HTMLResponse(text.replace("<html", '<html data-kept="yes"', 1))


class Updates:
    """What the shell has found out about new versions of the app. Only the engine speaks
    to the app's pages, so the shell tells it, a line at a time on its input:

        update {"version": "0.2.0", "notes": "..."}   a new version, fetched and checked
        update-none                                   there's none
        update-failed <why>                           the check didn't get an answer; or, said
                                                      after a new version, it wasn't installed
    """

    GIVE_UP = 15 * 60  # seconds: a check the shell never answered no longer counts

    def __init__(self, current: str) -> None:
        self.current = current
        self.available: dict[str, str] | None = None
        self.checking_since: float | None = None
        self.checked_at: str | None = None
        self.problem: str | None = None

    def hear(self, line: str) -> None:
        command, _, rest = line.partition(" ")
        if command == "update":
            try:
                found = json.loads(rest)
                self.available = {
                    "version": str(found["version"]),
                    "notes": str(found.get("notes") or ""),
                }
            except ValueError, KeyError, TypeError:
                return  # not what the shell writes: nothing to show
            self.problem = None
        elif command == "update-none":
            self.problem = None
        elif command == "update-failed":
            self.problem = rest.strip()[:300] or "The check didn't get an answer"
        else:
            return
        self.checking_since = None
        self.checked_at = datetime.now(UTC).isoformat(timespec="seconds")

    def check(self) -> bool:
        """Ask the shell to look now; False if it's looking already."""
        if self.checking:
            return False
        self.checking_since = time.monotonic()
        emit(stage="check-updates")
        return True

    @property
    def checking(self) -> bool:
        since = self.checking_since
        return since is not None and time.monotonic() - since < self.GIVE_UP

    def state(self) -> dict[str, Any]:
        return {
            "current": self.current,
            "available": self.available,
            "checking": self.checking,
            "checked_at": self.checked_at,
            "problem": self.problem,
        }


def add_desktop_routes(app: FastAPI, root: Path, about: dict[str, Any], updates: Updates) -> None:
    @app.get("/api/desktop/about", include_in_schema=False)
    async def get_about() -> dict[str, Any]:
        return about

    @app.get("/api/desktop/update", include_in_schema=False)
    async def get_update() -> dict[str, Any]:
        return updates.state()

    @app.post("/api/desktop/update/check", include_in_schema=False)
    async def check_update() -> dict[str, Any]:
        updates.check()
        return updates.state()

    @app.post("/api/desktop/update/restart", include_in_schema=False, response_model=None)
    async def restart_to_update() -> dict[str, Any] | JSONResponse:
        if updates.available is None:
            return JSONResponse(
                {"detail": {"code": "no_update", "message": "There's no new version yet."}},
                status_code=409,
            )
        emit(stage="restart-to-update", version=updates.available["version"])
        return updates.state()

    @app.post("/api/desktop/bench", include_in_schema=False)
    async def save_bench(request: Request) -> dict[str, str]:
        result = await request.json()
        (root / "bench.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        emit(stage="bench", result=result)
        return {"saved": "bench.json"}


class FamilyName(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


def _refused(code: str, message: str, status: int = 409) -> JSONResponse:
    return JSONResponse({"detail": {"code": code, "message": message}}, status_code=status)


def _refused_for(error: FamiliesError) -> JSONResponse:
    return _refused(error.code, error.message, 404 if error.code == "no_such_family" else 409)


def add_family_routes(app: FastAPI, families: Families, family: Family, external: bool) -> None:
    """Several families on one computer (0.4.0): the list, adding, renaming, removing and
    putting back, and opening another, which the shell does by starting the engine again on
    its folders. With a database of the developer's own (ANCESTREE_NEO4J_URI), one family."""

    @app.get("/api/desktop/families", include_in_schema=False)
    async def list_families() -> dict[str, Any]:
        return {**families.listed(), "single": external}

    @app.post("/api/desktop/families", include_in_schema=False, response_model=None)
    async def add_family(body: FamilyName) -> dict[str, Any] | JSONResponse:
        if external:
            return _refused(
                "one_database",
                "This AncesTree uses a database of its own choosing, which holds one family.",
            )
        try:
            added = families.add(body.name)
        except FamiliesError as error:
            return _refused(error.code, error.message)
        return {**families.listed(), "added": added.id}

    @app.post("/api/desktop/families/example", include_in_schema=False, response_model=None)
    async def add_example() -> dict[str, Any] | JSONResponse:
        """The example family, a family of its own, filled as it first opens: the
        one here already, if there is one."""
        if external:
            return _refused(
                "one_database",
                "This AncesTree uses a database of its own choosing, which holds one family.",
            )
        example = next((each for each in families.families if each.example), None)
        if example is None:
            example = families.add(EXAMPLE_NAME, example=True)
        return {**families.listed(), "added": example.id}

    @app.post("/api/desktop/families/from-backup", include_in_schema=False, response_model=None)
    async def add_family_from_backup(
        file: Annotated[UploadFile, File()],
        password: Annotated[str | None, Form(max_length=200)] = None,
    ) -> dict[str, Any] | JSONResponse:
        """A family from a backup: added, with the backup kept in its backups, and restored
        when it first opens. It keeps the family's id, so its backups are its own. A copy
        locked with a password is opened with `password` first."""
        if external:
            return _refused(
                "one_database",
                "This AncesTree uses a database of its own choosing, which holds one family.",
            )
        staging = families.root / f".family-from-backup-{os.getpid()}.zip"
        opened = staging.with_suffix(".opened")
        try:
            with staging.open("wb") as out:
                while chunk := await file.read(1 << 20):
                    out.write(chunk)
            with staging.open("rb") as start:
                if start.read(len(MAGIC)) == MAGIC:
                    if not password:
                        return _refused(
                            "locked_backup",
                            "That backup is locked: type the password it was locked with.",
                        )
                    try:
                        unlock(staging, opened, key_for(staging, password))
                    except LockedError as error:
                        return _refused("not_unlocked", str(error))
            if opened.is_file():
                moved(opened, staging)
            info = read_info(staging, "That file")
            added = families.add(
                info.family_name or "A family from a backup",
                family_id=info.family_id,
                backup=(staging, f"ancestree-backup-{info.made_at:%Y-%m-%dT%H-%M-%S}.zip"),
            )
        except ArchiveError as error:
            return _refused("bad_archive", str(error), 422)
        except FamiliesError as error:
            return _refused(error.code, error.message)
        except OSError as error:
            print(f"A family's backup couldn't be put in place: {error!r}", file=sys.stderr)
            return _refused("not_added", f"That family couldn't be added: {plainly(error)}.")
        finally:
            staging.unlink(missing_ok=True)
            opened.unlink(missing_ok=True)
        return {**families.listed(), "added": added.id}

    @app.patch("/api/desktop/families/{family_id}", include_in_schema=False, response_model=None)
    async def rename_family(family_id: str, body: FamilyName) -> dict[str, Any] | JSONResponse:
        try:
            families.rename(family_id, body.name)
        except FamiliesError as error:
            return _refused_for(error)
        return families.listed()

    @app.delete("/api/desktop/families/{family_id}", include_in_schema=False, response_model=None)
    async def remove_family(family_id: str) -> dict[str, Any] | JSONResponse:
        try:
            await asyncio.to_thread(families.remove, family_id)
        except FamiliesError as error:
            return _refused_for(error)
        except OSError as error:
            return _refused(
                "cant_be_moved",
                f"That family's folders couldn't be moved to the Trash: {plainly(error)}.",
            )
        return families.listed()

    @app.post(
        "/api/desktop/families/removed/{family_id}/put-back",
        include_in_schema=False,
        response_model=None,
    )
    async def put_family_back(family_id: str) -> dict[str, Any] | JSONResponse:
        try:
            await asyncio.to_thread(families.put_back, family_id)
        except FamiliesError as error:
            return _refused_for(error)
        return families.listed()

    @app.post(
        "/api/desktop/families/{family_id}/open", include_in_schema=False, response_model=None
    )
    async def open_family(family_id: str, request: Request) -> dict[str, Any] | JSONResponse:
        """Another family, opened: the open one has a last round in step, so nothing that
        could go is left waiting; then the shell starts the engine again, on the other."""
        try:
            chosen = families.choose(family_id)
        except FamiliesError as error:
            return _refused(error.code, error.message, 404)
        if chosen.id == family.id:
            return {**families.listed(), "opening": None}
        folder: FamilyFolder | None = getattr(request.app.state, "family_folder", None)
        if folder is not None:
            await folder.last_round()
        emit(stage="restart", family=chosen.name)
        return {**families.listed(), "opening": chosen.name}


def system() -> str:
    return {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")


def installed_app() -> Path | None:
    """Where the app itself is, for removing it: on Windows its folder, with its
    uninstaller; on the Mac AncesTree.app, to drag to the Bin; on Linux its AppImage. None for an
    engine run from the code, which belongs to no installed app."""
    if not FROZEN:
        return None
    engine_program = Path(sys.executable)
    if sys.platform == "win32":
        return engine_program.parent.parent  # <the app's folder>\engine\ancestree-engine.exe
    if sys.platform == "darwin":
        return next((folder for folder in engine_program.parents if folder.suffix == ".app"), None)
    appimage = os.environ.get("APPIMAGE")
    return Path(appimage) if appimage else None


class SaveTo(BaseModel):
    folder: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Removal(BaseModel):
    families: Literal["delete", "keep"]  # whether this computer's families go too


def add_removing_routes(app: FastAPI, families: Families, root: Path, *, installed: bool) -> None:
    """Remove AncesTree from this computer… (D88), in Settings → About: what goes and what stays,
    the backups saved to a folder first, and then the shell asked to remove the app. Only an
    installed AncesTree's engine asks it: one run from the code says so, and does nothing."""

    def what_goes() -> dict[str, Any]:
        place = installed_app()
        return {
            "system": system(),
            "installed": installed,
            "app": str(place) if place else None,
            "folder": str(root),
            "documents": str(documents_folder()),
            "kept": removing.KEPT,
            "bin": bin_name(),
            "families": [
                {
                    "id": each.family.id,
                    "name": each.family.name,
                    "open": each.family.id == families.open_id,
                    "example": each.family.example,
                    "keeper": each.keeper,
                    "backups": each.count,
                    "removed": each.removed,  # in the Trash: its backups kept too
                }
                for each in removing.families_here(families)
            ],
        }

    def save_to(folder: str) -> removing.Saved:
        return removing.save_backups(families, Path(folder).expanduser())

    @app.get("/api/desktop/removing", include_in_schema=False)
    async def removing_here() -> dict[str, Any]:
        """What removing AncesTree takes from this computer, and how it's done on this system."""
        return await asyncio.to_thread(what_goes)

    @app.post("/api/desktop/removing/save-backups", include_in_schema=False, response_model=None)
    async def save_backups(body: SaveTo) -> dict[str, Any] | JSONResponse:
        """Every family's backups copied to a folder anywhere, a folder of each family's name in
        AncesTree backups there; each family's counted as copied elsewhere from now."""
        try:
            saved = await asyncio.to_thread(save_to, body.folder)
        except RemovingError as error:
            return _refused(error.code, error.message)
        except OSError as error:
            return _refused("not_saved", f"The backups couldn't be saved there: {plainly(error)}.")
        now = datetime.now(UTC).isoformat(timespec="seconds")
        for each in await asyncio.to_thread(removing.families_here, families):
            if each.count:
                families.note(each.family.id, saved=now)
        return {
            "folder": str(saved.folder),
            "families": saved.families,
            "backups": saved.backups,
            "copied": saved.copied,
        }

    @app.post("/api/desktop/removing/remove", include_in_schema=False, response_model=None)
    async def remove_ancestree(body: Removal, request: Request) -> dict[str, Any] | JSONResponse:
        """The shell asked to remove AncesTree, the families too or not, once the family folder
        has had a last round, so nothing that could go is left waiting."""
        if not installed:
            return _refused(
                "not_installed",
                "This AncesTree runs from its code, for trying things out: only an installed "
                "AncesTree can be removed this way, so nothing was done.",
            )
        folder: FamilyFolder | None = getattr(request.app.state, "family_folder", None)
        if folder is not None:
            await folder.last_round()
        emit(stage="remove", families=body.families)
        return {"removing": body.families}


def keep_note(families: Families) -> None:
    """The note Windows' uninstaller reads, kept in step with the families here: as the
    engine starts and stops, and whenever families.json is saved. Never on the Mac or Linux,
    which have no uninstaller; and nothing that goes wrong with it stops the engine."""
    if sys.platform != "win32":
        return
    try:
        removing.write_note(families)
    except OSError, ValueError, FamiliesError:
        print("The note for AncesTree's uninstaller couldn't be written", file=sys.stderr)


def move_to_bin(root: Path, binning: Callable[[Path], str | None] = folder_to_bin) -> bool:
    """Remove AncesTree from this computer… on the Mac and Linux, its last step: the shell
    has stopped the engine and runs it again, with --to-bin, to move AncesTree's own folder to
    the Bin, every family's with it. Said on the output, and nothing written in the folder after
    it's gone. Only a packed engine moves it: one run from the code, for development, never
    belongs to an installed AncesTree, and moves nothing. Whether it went."""
    if not FROZEN:
        emit(stage="not-binned", why="This engine runs from AncesTree's code: nothing was moved.")
        return False
    try:
        landed = removing.to_bin(root.resolve(), binning)
    except (RemovingError, OSError) as error:
        emit(stage="not-binned", why=str(error))
        return False
    emit(stage="binned", landed=landed)
    return True


# The shell ends the engine 45 seconds after it asks it to stop. Neo4j must have stopped by then:
# on the Mac and Linux it would run on without the engine, and hold the family's database, so the
# family couldn't open again until the computer restarted.
STOPPED_WITHIN = 43.0
REQUESTS_WITHIN = 20  # what the pages still ask is given up after this
NEO4J_NEEDS = 12.0  # and whatever else the engine is at, to leave Neo4j this long


class Stop:
    """A stop the shell asks for, at any time: while Neo4j starts, or once the app runs."""

    def __init__(self) -> None:
        self.asked = threading.Event()
        self.at: float | None = None  # when it was asked for
        self.leaving = threading.Event()  # the engine has done all else, and stops Neo4j
        self.server: uvicorn.Server | None = None
        self.app: FastAPI | None = None

    def watch(self, updates: Updates | None = None) -> None:
        """The shell writes "stop", or closes our input when it goes: either way, stop. Its
        other lines tell of new versions of the app, or ask the family folder to keep in step
        now, from the icon by the clock (0.4.0)."""
        for line in sys.stdin:
            text = line.strip()
            if text == "stop":
                break
            if text == "sync":
                folder = getattr(self.app.state, "family_folder", None) if self.app else None
                if folder is not None:
                    folder.sync_soon()
                continue
            if updates is not None:
                updates.hear(text)
        self.at = time.monotonic()
        self.asked.set()
        if self.server is not None:
            self.server.should_exit = True

    def left(self) -> float:
        """How long Neo4j may take to stop, from now."""
        if self.at is None:
            return 30.0
        return min(30.0, max(5.0, self.at + STOPPED_WITHIN - time.monotonic()))

    def in_time(self, own: OwnNeo4j) -> None:
        """Neo4j stopped before the shell ends the engine, even if the engine is stuck in
        something that never finishes: then this stops it, and the engine ends here."""
        self.asked.wait()
        if self.leaving.wait(STOPPED_WITHIN - NEO4J_NEEDS):
            return
        print("The engine was still busy: Neo4j is stopped without it", file=sys.stderr, flush=True)
        emit(stage="stopping-database")
        emit(stage="stopped", database=own.stop(self.left()))
        os._exit(1)


def not_the_internet(error: Exception) -> str | None:
    """Why Neo4j and Java couldn't be put in place, in words, where it isn't the internet."""
    if isinstance(error, HTTPError) and error.code in (404, 410):
        host = urlsplit(error.url).hostname
        return (
            f"The database this AncesTree fetches isn't at {host} any more. Install the newest "
            "AncesTree: it fetches its own."
        )
    if isinstance(error, CutOffError | URLError | HTTPException):
        return None
    if isinstance(error, FetchError):
        return f"{error}."
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return "This computer's disk is full: AncesTree's database needs about 1 GB to start with."
    if isinstance(error, OSError) and error.filename is not None:  # a file here, not the line
        return f"AncesTree's database couldn't be put in place: {error}."
    return None


def install(runtime: Runtime, stop: Stop) -> bool:
    """Fetch Neo4j and Java if need be; without the internet, or room for them, say so and try
    again."""

    def progress(what: str, done: int, total: int | None) -> None:
        if stop.asked.is_set():
            raise StoppedError  # what came is kept, and the next start carries on from there
        emit(stage="download", what=what, done=done, total=total)

    wait = 10
    while True:
        try:
            return runtime.install(progress)
        except (OSError, HTTPException, FetchError) as error:  # no internet, or cut off
            emit(
                stage="waiting-for-internet",
                message=str(error)[:300],
                why=not_the_internet(error),
                retry_in=wait,
            )
            if stop.asked.wait(wait):
                raise StoppedError from error
            wait = min(wait * 2, 60)


def part_in(folder: FamilyFolder) -> str:
    """This computer's part in the family folder, as the list of families says it: "keeper",
    "member" or none; or "waiting" to be let in, or "removed", whose rounds go through too, and
    which aren't in step for it."""
    if folder.setup is None:
        return ""
    role = folder.computer.role if folder.computer is not None else ""
    return role if role in ("waiting", "removed") else folder.setup.role


def in_step_line(folder: FamilyFolder, name: str) -> str:
    """The icon by the clock's tooltip: the family open, and how it stands with its family
    folder (0.4.0). Short: Windows shows 127 characters at most."""
    head = f"AncesTree · {name[:40]}"
    if folder.setup is None:
        return head
    if folder.computer is not None and folder.computer.role == "removed":
        return f"{head} · removed from the family: nothing new arrives"
    if folder.computer is not None and folder.computer.role == "waiting":
        return f"{head} · waiting to be let in"
    when = ""
    if folder.last_sync is not None:
        local, now = folder.last_sync.astimezone(), datetime.now().astimezone()
        day = "%d %b, " if local.year == now.year else "%d %b %Y, "
        when = local.strftime("%H:%M" if local.date() == now.date() else f"{day}%H:%M")
    if folder.syncing:
        return f"{head} · keeping in step…"
    if folder.went_through:
        # Through, and still not in step, as the top of the window says it.
        if folder.still_to_arrive or folder.setup.recovering:
            return f"{head} · on its way here"
        if folder.trouble == "files":
            return f"{head} · photos or stories missing here: see Settings"
        if folder.trouble == "behind":
            return f"{head} · not in step: see Settings"
        return f"{head} · in step at {when}"
    if folder.drive is None:
        return f"{head} · sign in to Google, in Settings"
    if when:
        return f"{head} · not in step since {when}: see Settings"
    return f"{head} · not in step yet: see Settings"


def first_name(root: Path) -> str:
    """The first family's name, before 0.4.0's families list: its family folder's, if it has
    one."""
    try:
        setup = json.loads((root / "family" / "familyfolder" / "setup.json").read_text("utf-8"))
        return str(setup.get("family") or "") or "My family"
    except OSError, ValueError, AttributeError:
        return "My family"


def _announce(server: uvicorn.Server, port: int, opened: Callable[[], None]) -> None:
    while not server.started:
        if server.should_exit:
            return
        time.sleep(0.05)
    try:
        opened()
    except OSError as error:
        print(f"That the family opened couldn't be noted: {error!r}", file=sys.stderr)
    emit(stage="ready", port=port)


def drop_development_settings() -> None:
    """Settings for development and tests, gone from the environment: a packed engine's. In
    capitals or not, as the app's settings read them either way, on the Mac and Linux too,
    where `photon_url` is another name than `PHOTON_URL` (0.8.0)."""
    for name in list(os.environ):
        if name.upper() in DEVELOPMENT_SETTINGS:
            os.environ.pop(name, None)


def trust_what_the_computer_trusts() -> None:
    """Certificates checked as the computer itself checks them (0.8.6, D89): through the Mac's
    keychain, Windows' certificate store, or Linux's own list. It covers every fetch: Google
    and Drive, Neo4j and Java, the map's packs and places, and the address lookup. OpenSSL alone
    looks where it was told to as it was built; on the Mac, a folder that only Homebrew on the
    machine that built it has, so a Mac without it reached nothing, and said "No internet"."""
    truststore.inject_into_ssl()


def more_open_files(most: int = 10_240) -> int:
    """As many files open at once as the system lets the engine have, up to `most`: a Mac starts
    a program with 256, and each map pack read holds one (0.8.0). How many it may have now;
    Windows has no such limit to raise."""
    if sys.platform == "win32":
        return most
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    wanted = most if hard == resource.RLIM_INFINITY else min(most, hard)
    if soft != resource.RLIM_INFINITY and soft < wanted:
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (wanted, hard))
        except OSError, ValueError:
            return soft  # kept as it was
        return wanted
    return soft


INSTALLED = "install-files.txt"  # every file of the engine, as built (engine.spec)


def tidy_install(folder: Path) -> int:
    """What earlier versions' updates left in the engine's folder, taken away (0.8.1, D76): every
    file not among this build's own, as listed as it was built, and the folders that leaves
    empty. How many files went; none without the list, as while developing. A file that can't
    go now is tried again at the next start."""
    try:
        own = set((folder / INSTALLED).read_text(encoding="utf-8").splitlines())
    except OSError:
        return 0
    own.add(INSTALLED)
    kept = {parent.as_posix() for name in own for parent in Path(name).parents}
    removed = 0
    for path in sorted(folder.rglob("*"), key=lambda found: len(found.parts), reverse=True):
        relative = path.relative_to(folder).as_posix()
        try:
            if path.is_file() and relative not in own:
                path.unlink()
                removed += 1
            elif path.is_dir() and relative not in kept and not any(path.iterdir()):
                path.rmdir()
        except OSError:
            continue  # in use, or not ours to change: left for the next start
    return removed


LOG_KEPT = 1_000_000  # bytes: about four days of a round a minute with the family folder


def trim_log(path: Path, kept: int = LOG_KEPT) -> bool:
    """The shell's log cut to its last `kept` bytes, from a whole line on, and whether it was.
    The shell only adds to it, a line a minute while the family keeps in step, so it grew
    for ever. One that can't be cut now is tried again at the next start."""
    try:
        size = path.stat().st_size
        if size <= kept:
            return False
        with path.open("rb") as log:
            log.seek(size - kept - 1)  # the byte before too: a line may start just there
            tail = log.read()
        shorter = path.with_name(path.name + ".part")
        shorter.write_bytes(tail.partition(b"\n")[2])
        shorter.replace(path)
    except OSError:
        return False
    return True


def versions_differ(app: str, engine: str) -> bool:
    """Whether the shell and its engine are of different versions (0.8.1, D76): never meant,
    and so said wherever it shows."""
    return bool(app) and app != engine


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="AncesTree's engine for the desktop app")
    parser.add_argument("--data", type=Path, help="the app's data folder")
    parser.add_argument("--port", type=int, default=0, help="the app's port (default: any free)")
    parser.add_argument("--browser", action="store_true", help="also serve Neo4j Browser")
    parser.add_argument("--managed", action="store_true", help="stop when the input closes")
    parser.add_argument("--send-ctrl-c", type=int, help=argparse.SUPPRESS)
    # Removing AncesTree on the Mac and Linux: the data folder to the Bin, and no more.
    parser.add_argument("--to-bin", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.send_ctrl_c:
        send_ctrl_c(args.send_ctrl_c)
        return
    if args.data is None:
        parser.error("--data is required")
    if args.to_bin:  # before anything is made in the folder, or read from it
        move_to_bin(args.data)
        return
    if FROZEN:
        drop_development_settings()
    trust_what_the_computer_trusts()  # before anything reaches the internet
    more_open_files()
    # An install on Windows, tidied of what earlier updates left beside it (0.8.1, D76): the
    # Mac's and Linux's are replaced whole, and changing them would break their signatures.
    left_behind = (
        tidy_install(Path(sys.executable).parent) if FROZEN and sys.platform == "win32" else 0
    )

    root: Path = args.data.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        # The family's photos, stories, backups and database are this user's alone: on the Mac
        # and Linux, everything made from here on is, and so is the folder that holds it all.
        # Windows keeps a user's own app data folder to them already.
        os.umask(0o077)
        root.chmod(0o700)
    trim_log(root / "logs" / "shell.log")
    families = Families.load(root, first_name(root))
    families.saved = keep_note  # the uninstaller's note, in step with the families
    external = os.environ.get("ANCESTREE_NEO4J_URI")
    if external:
        families.open_id = families.families[0].id  # one database: the first family alone
    family = families.open
    places = families.places(family)
    if gone := families.tidy():
        print(f"Families removed over 30 days ago, deleted: {', '.join(gone)}", file=sys.stderr)
    keep_note(families)
    stop = Stop()
    app_version = os.environ.get("ANCESTREE_APP_VERSION", "")
    updates = Updates(app_version or __version__)
    if args.managed:
        threading.Thread(target=stop.watch, args=(updates,), daemon=True).start()
    # Each start's version and family, in engine.log too (0.8.1): it held only failures before.
    # And the Python and OpenSSL it was built with (0.8.6, D89): the builds' own choice, once.
    python, openssl = platform.python_version(), ssl.OPENSSL_VERSION
    print(
        f"{datetime.now().astimezone().isoformat(timespec='seconds')} AncesTree's engine "
        f"{__version__} starting, for {family.name}, on Python {python} and {openssl}"
        + (f"; {left_behind} files left by earlier versions taken away" if left_behind else ""),
        file=sys.stderr,
        flush=True,
    )
    emit(
        stage="preparing",
        version=__version__,
        app=updates.current,
        neo4j=NEO4J_VERSION,
        family=family.name,
        tidied=left_behind,
        python=python,
        openssl=openssl,
    )
    if versions_differ(app_version, __version__):
        emit(stage="versions-differ", app=app_version, engine=__version__)
        print(f"The app is {app_version}, but its engine {__version__}", file=sys.stderr)
    own: OwnNeo4j | None = None
    about: dict[str, Any] = {"engine": __version__, "app": updates.current}
    try:
        if external:
            uri, password = external, os.environ.get("ANCESTREE_NEO4J_PASSWORD", "")
            about["neo4j"] = "external"
            emit(stage="database-ready", external=True)
        else:
            fetched_before = os.environ.get("ANCESTREE_NEO4J_RUNTIME")
            runtime = Runtime(Path(fetched_before) if fetched_before else runtime_place(root))
            began = time.monotonic()
            fetched = install(runtime, stop)
            own = OwnNeo4j(places.neo4j, runtime, helper_command())
            browser_port = free_port() if args.browser else None
            emit(
                stage="starting-database",
                fetched=fetched,
                install_seconds=round(time.monotonic() - began, 1),
            )
            own.configure(free_port(), browser_port, stopping=stop.asked)
            own.start()
            threading.Thread(target=stop.in_time, args=(own,), daemon=True).start()
            seconds = own.wait_ready(stopping=stop.asked)
            tidied = [] if fetched_before else runtime.tidy()  # a shared folder is left be
            emit(
                stage="database-ready",
                seconds=round(seconds, 1),
                browser_port=browser_port,
                tidied=tidied,
            )
            uri, password = own.uri, own.password()
            about.update(
                neo4j=NEO4J_VERSION, database_start_seconds=round(seconds, 1), fetched=fetched
            )
        restore, fill = families.first_filled(family.id)
        settings = Settings(
            _env_file=None,  # never the repository's .env
            neo4j_uri=uri,
            neo4j_user=os.environ.get("ANCESTREE_NEO4J_USER", "neo4j"),
            neo4j_password=SecretStr(password),
            neo4j_database=os.environ.get("ANCESTREE_NEO4J_DATABASE", "neo4j"),
            data_dir=places.data,
            backup_dir=places.backups,
            automatic_backups=True,
            family_id=family.id,
            family_name=family.name,
            restore_first=places.backups / restore if restore else None,
            # Filled only where it's the example family (0.8.0): never a family of one's own.
            example_first=fill and family.example,
            example=family.example,
            maps_dir=root / "maps",  # every family's, beside Neo4j
            # Downloads saved by the engine, which says where; a folder of the tests' own
            # while developing.
            downloads_dir=Path(os.environ.get("ANCESTREE_DOWNLOADS") or downloads_folder()),
        )
        if FROZEN:  # the copy's app came ready built, beside the app's pages
            os.environ.setdefault(
                PREBUILT, str(Path(getattr(sys, "_MEIPASS", "")) / "viewer" / "viewer.html")
            )

        def in_step(folder: FamilyFolder) -> None:
            """Each round: the families list notes it, and the icon by the clock shows it."""
            setup = folder.setup
            families.note(
                family.id,
                role=part_in(folder),
                in_step=setup.in_step if setup else "",
            )
            emit(stage="in-step", family=family.name, text=in_step_line(folder, family.name))

        # The test pages' made-up families only from the code, never in a release.
        app = create_app(settings, on_round=in_step, docs=False, samples=not FROZEN)
        stop.app = app
        add_desktop_routes(app, root, about, updates)
        add_family_routes(app, families, family, external=bool(external))
        add_removing_routes(app, families, root, installed=FROZEN and not external)
        add_pages(app, pages_folder())
        app.add_middleware(PageHeaders)
        port = args.port or free_port()
        if secret := os.environ.get("ANCESTREE_SESSION"):
            app.add_middleware(SessionGuard, secret=secret, port=port)
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                log_level="warning",
                timeout_graceful_shutdown=REQUESTS_WITHIN,
            )
        )
        stop.server = server
        opened = partial(families.filled, family.id)
        threading.Thread(target=_announce, args=(server, port, opened), daemon=True).start()
        if not stop.asked.is_set():
            server.run()
    except StoppedError:
        emit(stage="stopped-while-starting")
    finally:
        stop.leaving.set()
        keep_note(families)  # as it stands now: the uninstaller may come next
        if own is not None:
            emit(stage="stopping-database")
            emit(stage="stopped", database=own.stop(stop.left()))


if __name__ == "__main__":
    main()
