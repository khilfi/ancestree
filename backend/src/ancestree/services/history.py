"""Undo and redo.

Each change to the tree is kept as a step: the people and links it touched, as they were
before and after. Undo writes the before back, and redo the after, in one transaction.
Moving someone to the Trash and bringing them back are steps too, done through the Trash,
so their photos and stories go and come with them. A change that also writes someone's own
files, as a merge copies a photo and a story, keeps those files as they were before and
after too.

Only the latest step can be undone, and only while what it touched is still as it left it.
Anything else is refused and the history is cleared: a change made some other way is never
overwritten. Undo and redo are all or nothing: everything is checked before anything is
done, people coming back from the Trash included, and each link put back keeps the rules a new
one does. Work in the background, such as a country's places arriving, is no step: the
steps are brought up to date with it instead, so it never clears Redo.

Each step, and each undoing or redoing of one, is also told to `journal`, when there is one:
who changed whom, kept beside each person.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from neo4j import AsyncManagedTransaction as Tx

from ancestree.domain.graph import TreeSettings
from ancestree.domain.map import MapPins
from ancestree.domain.views import HistoryStep, HistoryView
from ancestree.repo import history as repo
from ancestree.services import people as people_service
from ancestree.services import relationships
from ancestree.services.context import (
    Context,
    NotFoundError,
    RuleError,
    folder_lock,
    read,
    write,
)
from ancestree.services.snapshots import refresh_snapshots
from ancestree.storage.files import (
    TrashItem,
    all_free,
    atomic_write,
    bare,
    bytes_when_free,
    files_under,
    not_the_familys,
    person_dir,
    read_trash_item,
    remove_bare_folders,
)
from ancestree.storage.settings import (
    read_pins,
    read_tree_settings,
    write_pins,
    write_tree_settings,
)

Props = dict[str, Any]
LIMIT = 100
_BOOKKEEPING = {"updated_at"}  # stamped afresh by every change; never undone
_ENDS = ("type", "source", "target")
# A person's own files that aren't theirs to undo: who they are, and who changed them.
_NOT_OWN = {"person.json", "journal.json"}
# What stops an undo for now, and not for good: a file open in another program, say.
_LATER = {"folder_in_use", "folder_there"}


@dataclass
class PersonImage:
    before: Props | None
    after: Props | None

    def get(self, forward: bool) -> tuple[Props | None, Props | None]:
        """(as the step leaves it now, as it should become)."""
        return (self.before, self.after) if forward else (self.after, self.before)

    def changed_keys(self) -> set[str]:
        """What the step changed on this person."""
        if self.before is None or self.after is None:
            return set((self.before or self.after or {}).keys()) - _BOOKKEEPING
        return {
            k
            for k in self.before.keys() | self.after.keys()
            if self.before.get(k) != self.after.get(k)
        } - _BOOKKEEPING

    def changed(self) -> bool:
        return (self.before is None) != (self.after is None) or bool(self.changed_keys())

    @property
    def name(self) -> str:
        """As the step left them, or as they were if it took them out."""
        return str((self.after or self.before or {}).get("full_name") or "someone")


@dataclass
class LinkImage:
    before: repo.Link | None
    after: repo.Link | None

    def get(self, forward: bool) -> tuple[repo.Link | None, repo.Link | None]:
        return (self.before, self.after) if forward else (self.after, self.before)

    def moved(self) -> bool:
        """Its ends or type changed: it's taken out and put back rather than updated."""
        return (
            self.before is not None
            and self.after is not None
            and any(self.before[part] != self.after[part] for part in _ENDS)
        )

    def changed_keys(self) -> set[str]:
        if self.before is None or self.after is None:
            return set()
        old, new = self.before["props"], self.after["props"]
        return {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)} - _BOOKKEEPING

    def changed(self) -> bool:
        created_or_removed = (self.before is None) != (self.after is None)
        return created_or_removed or self.moved() or bool(self.changed_keys())


@dataclass
class FileImage:
    """One of a person's own files, such as a photo or their story, as the step found it and
    left it: None where there was none."""

    before: bytes | None
    after: bytes | None

    def get(self, forward: bool) -> tuple[bytes | None, bytes | None]:
        return (self.before, self.after) if forward else (self.after, self.before)


@dataclass
class Step:
    label: str = ""
    id: str = field(default_factory=lambda: uuid4().hex)
    at: datetime = field(default_factory=lambda: datetime.now().astimezone())
    people: dict[str, PersonImage] = field(default_factory=dict)
    links: dict[str, LinkImage] = field(default_factory=dict)
    settings: tuple[TreeSettings, TreeSettings] | None = None
    trash: tuple[Literal["out", "in"], str] | None = None  # moved to, or back from, the Trash
    pins: tuple[MapPins, MapPins] | None = None  # places put on the map by hand
    # People a change moved to the Trash after the rest of it, such as an import's removals
    # (M19): undone through the Trash, before the rest; redone after it.
    removed: list[str] = field(default_factory=list)
    arranging: bool = False  # only where people sit on the tree changed
    # The relative's computer that sent the changes: {computer, email, sent}.
    sent_by: dict[str, str] | None = None
    # People's own files it wrote, by their place under the data folder, such as the photo
    # and story a merge copies: taken back by Undo, written again by Redo.
    files: dict[str, FileImage] = field(default_factory=dict)
    unknown: set[str] = field(default_factory=set)  # the unknown parents among those around it

    def whom(self) -> set[str]:
        """Everyone the step changed: people, both ends of each link, and who went to the
        Trash or came back; never an unknown parent."""
        people = {
            pid
            for pid, image in self.people.items()
            if not ((image.after or image.before or {}).get("placeholder"))
        }
        for link in self.links.values():
            for end in (link.before, link.after):
                if end is not None:
                    people |= {str(end["source"]), str(end["target"])}
        if self.trash is not None:
            people.add(self.trash[1])
        return (people | set(self.removed)) - self.unknown

    def changes_anything(self) -> bool:
        return bool(
            self.people
            or self.links
            or self.settings
            or self.trash
            or self.pins
            or self.removed
            or self.files
        )

    def view(self) -> HistoryStep:
        return HistoryStep(id=self.id, label=self.label, at=self.at)


class CantUndoError(RuleError):
    def __init__(self, reason: str) -> None:
        super().__init__("cant_undo", f"This can't be undone any more: {reason}.")


class Recorder:
    """What a change touches, known before it runs; people it creates are added after."""

    def __init__(
        self,
        people: Iterable[object],
        links: Iterable[object] = (),
        *,
        everyone: bool = False,
        only: Iterable[str] | None = None,
        files_of: Iterable[object] = (),
    ) -> None:
        self.people = {str(p) for p in people}
        # People whose own files, such as a photo or story, the change may write.
        self.files_of = {str(p) for p in files_of}
        self.links = {str(link) for link in links}
        self.everyone = everyone  # with `only`: it can change those properties of anyone
        # The only properties it can change (their names too, for its label); None: any.
        self.only = None if only is None else frozenset(only) | {"full_name"}
        self.label = ""
        self.names: dict[str, str] = {}
        self.ends: dict[str, tuple[str, str]] = {}  # the links asked about: who they joined
        # People to move to the Trash once the rest is done, in the same step.
        self.removing: list[str] = []
        self.sent_by: dict[str, str] | None = None  # changes a relative's computer sent

    def name(self, person_id: object) -> str:
        """Their name as it was before the change (or as created by it)."""
        return self.names.get(str(person_id)) or "someone"

    def between(self, link_id: object) -> str:
        """ "Siti and Ali", for a link asked about when the change began."""
        a, b = self.ends.get(str(link_id), ("", ""))
        return f"{self.name(a)} and {self.name(b)}"


async def _snapshot(tx: Tx, recorder: Recorder) -> tuple[dict[str, Props], dict[str, repo.Link]]:
    if recorder.only is not None:  # nothing else can change, links included
        ids = None if recorder.everyone else recorder.people
        return await repo.properties(tx, ids, recorder.only), {}
    anchors = set(recorder.people)
    for link in (await repo.links_by_id(tx, recorder.links)).values():
        anchors |= {link["source"], link["target"]}
    return await repo.neighbourhood(tx, anchors)


class History:
    """The undo and redo steps since the app started."""

    def __init__(self, limit: int = LIMIT) -> None:
        self._undo: list[Step] = []
        self._redo: list[Step] = []
        self._limit = limit
        self.lock = asyncio.Lock()  # one change at a time, so steps never mix
        # Told of each step done ("done"), undone ("undone") or redone ("redone"), on a
        # thread of its own.
        self.journal: Callable[[Step, str], None] | None = None

    def view(self) -> HistoryView:
        return HistoryView(
            undo=self._undo[-1].view() if self._undo else None,
            redo=self._redo[-1].view() if self._redo else None,
        )

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()

    async def _push(self, step: Step) -> None:
        if step.changes_anything():
            self._undo.append(step)
            del self._undo[: -self._limit]
            self._redo.clear()
            await self._tell(step, "done")

    async def _tell(self, step: Step, how: str) -> None:
        if self.journal is not None and not step.arranging:
            await asyncio.to_thread(self.journal, step, how)  # it waits for a file in use

    def change(
        self,
        ctx: Context,
        people: Iterable[object] = (),
        links: Iterable[object] = (),
        *,
        files_of: Iterable[object] = (),
    ) -> AbstractAsyncContextManager[Recorder]:
        """Record a change to people and links, and to the own files of `files_of`, such as a
        photo or story. The body makes the change, adds anyone it created to
        `recorder.people`, and sets `recorder.label`."""
        return self._record(ctx, Recorder(people, links, files_of=files_of))

    def moves(
        self, ctx: Context, people: Iterable[object] = (), *, everyone: bool = False
    ) -> AbstractAsyncContextManager[Recorder]:
        """Record people being moved on the tree canvas, or put back (Rearrange). Only where
        they sit changes, so only that is read: at 2,000 people that takes a fraction of the
        time, and the step keeps a fraction of the memory."""
        return self._record(ctx, Recorder(people, everyone=everyone, only=repo.POSITION))

    @asynccontextmanager
    async def _record(self, ctx: Context, recorder: Recorder) -> AsyncIterator[Recorder]:
        async with self.lock:

            async def before(tx: Tx) -> tuple[Any, dict[str, Props], dict[str, repo.Link]]:
                started = await repo.clock(tx)
                people_before, links_before = await _snapshot(tx, recorder)
                return started, people_before, links_before

            started, people_before, links_before = await read(ctx, before)
            files_before = await asyncio.to_thread(_own_files, ctx, recorder.files_of)
            recorder.names = {
                pid: str(p.get("full_name") or "") for pid, p in people_before.items()
            }
            recorder.ends = {
                lid: (link["source"], link["target"])
                for lid, link in links_before.items()
                if lid in recorder.links
            }

            async def changed() -> Step:
                step = await read(
                    ctx, lambda tx: _compare(tx, recorder, started, people_before, links_before)
                )
                files_after = await asyncio.to_thread(_own_files, ctx, recorder.files_of)
                step.files = {
                    path: FileImage(files_before.get(path), files_after.get(path))
                    for path in files_before.keys() | files_after.keys()
                    if files_before.get(path) != files_after.get(path)
                }
                return step

            try:
                yield recorder
            except Exception:
                # Stopped half way, as by a full disk: what was done by then can be undone.
                with contextlib.suppress(Exception):  # why it stopped is what's said
                    step = await changed()
                    step.label = recorder.label
                    await self._push(step)
                raise
            step = await changed()
            try:
                # Through the Trash, with their photos and stories: undone by bringing them back.
                for pid in recorder.removing:
                    await people_service.delete_person(ctx, UUID(pid))
                    step.removed.append(pid)
            finally:
                step.label = recorder.label
                step.arranging = recorder.only is not None
                step.sent_by = recorder.sent_by
                await self._push(step)  # all that was done, even if a removal failed

    @asynccontextmanager
    async def settings_change(self, ctx: Context) -> AsyncIterator[Step]:
        """Record a change to the tree's settings; the body sets the step's label."""
        async with self.lock:
            before = await asyncio.to_thread(read_tree_settings, ctx.data_dir, surely=True)
            step = Step()
            yield step
            after = await asyncio.to_thread(read_tree_settings, ctx.data_dir, surely=True)
            if after != before:
                step.settings = (before, after)
                await self._push(step)

    @asynccontextmanager
    async def pins_change(self, ctx: Context) -> AsyncIterator[Step]:
        """Record a place put on the map by hand, or taken off; the body sets the label."""
        async with self.lock:
            before = await asyncio.to_thread(read_pins, ctx.data_dir, surely=True)
            step = Step()
            yield step
            after = await asyncio.to_thread(read_pins, ctx.data_dir, surely=True)
            if after != before:
                step.pins = (before, after)
                await self._push(step)

    @asynccontextmanager
    async def background(
        self, ctx: Context, people: Iterable[object], keys: Iterable[str]
    ) -> AsyncIterator[None]:
        """Work in the background that changes these properties of these people, such as a
        country's places arriving: never a step of its own, so it never clears Redo.
        Instead the steps that changed one of them are brought up to date with it, so Undo and
        Redo still find everything as they left it."""
        async with self.lock:
            ids, names = {str(p) for p in people}, frozenset(keys)
            before = await read(ctx, lambda tx: repo.properties(tx, ids, names))
            yield
            after = await read(ctx, lambda tx: repo.properties(tx, ids, names))
            for pid in before.keys() & after.keys():
                for key in names:
                    was, now = before[pid].get(key), after[pid].get(key)
                    if was != now:
                        self._brought_up_to_date(pid, key, was, now)

    def _brought_up_to_date(self, pid: str, key: str, was: object, now: object) -> None:
        """One property changed in the background from `was` to `now`: the latest step to
        undo that changed it leaves it at `now`, and the next to redo starts from there."""
        for step in reversed(self._undo):
            image = step.people.get(pid)
            if image is not None and key in image.changed_keys():
                if image.after is not None and image.after.get(key) == was:
                    image.after[key] = now
                break
        for step in reversed(self._redo):
            image = step.people.get(pid)
            if image is not None and key in image.changed_keys():
                if image.before is not None and image.before.get(key) == was:
                    image.before[key] = now
                break

    async def trash_step[T](
        self,
        direction: Literal["out", "in"],
        person_id: object,
        run: Callable[[], Awaitable[tuple[T, str]]],
    ) -> T:
        """Moving someone to the Trash ("out") or back ("in"). `run` does it and returns
        (its result, the step's label)."""
        async with self.lock:
            result, label = await run()
            await self._push(Step(label=label, trash=(direction, str(person_id))))
            return result

    async def undo(self, ctx: Context, expect: str | None = None) -> Step:
        return await self._move(ctx, forward=False, expect=expect)

    async def redo(self, ctx: Context, expect: str | None = None) -> Step:
        return await self._move(ctx, forward=True, expect=expect)

    async def _move(self, ctx: Context, *, forward: bool, expect: str | None) -> Step:
        source, target = (self._redo, self._undo) if forward else (self._undo, self._redo)
        async with self.lock:
            if not source:
                raise RuleError("nothing", f"There's nothing to {'redo' if forward else 'undo'}.")
            step = source[-1]
            if expect is not None and step.id != expect:
                raise RuleError("not_latest", "Something else has been changed since.")
            try:
                await _apply(ctx, step, forward=forward)
            except CantUndoError:
                self.clear()
                raise
            source.pop()
            target.append(step)
            await self._tell(step, "redone" if forward else "undone")
            return step


async def _compare(
    tx: Tx,
    recorder: Recorder,
    started: Any,
    people_before: dict[str, Props],
    links_before: dict[str, repo.Link],
) -> Step:
    """What changed. Someone seen only afterwards is new if stamped after the change began;
    otherwise they were there all along, only not among the people read before."""
    people_after, links_after = await _snapshot(tx, recorder)
    if recorder.only is None:
        people_after |= await repo.people_by_id(tx, set(people_before) - set(people_after))
        links_after |= await repo.links_by_id(tx, set(links_before) - set(links_after))

    step = Step()
    step.unknown = {
        pid
        for people in (people_before, people_after)
        for pid, props in people.items()
        if props.get("placeholder")
    }
    for pid in people_before.keys() | people_after.keys():
        before, after = people_before.get(pid), people_after.get(pid)
        if before is None and after is not None and not _stamped_since(after, started):
            continue
        if recorder.only is not None and (before is None or after is None):
            continue  # it can't add or take out anyone: that was some other change
        image = PersonImage(before, after)
        if image.changed():
            step.people[pid] = image
            recorder.names.setdefault(pid, image.name)
    for lid in links_before.keys() | links_after.keys():
        link = LinkImage(links_before.get(lid), links_after.get(lid))
        if link.changed():
            step.links[lid] = link
    return step


def _stamped_since(props: Props, started: Any) -> bool:
    created = props.get("created_at")
    return created is not None and started is not None and bool(created >= started)


async def _apply(ctx: Context, step: Step, *, forward: bool) -> None:
    if step.trash is not None:
        await _apply_trash(ctx, *step.trash, forward=forward)
    elif step.settings is not None:
        await _apply_settings(ctx, *step.settings, forward=forward)
    elif step.pins is not None:
        await _apply_pins(ctx, *step.pins, forward=forward)
    elif not forward:
        await _check_files(ctx, step, forward=False)  # before anything is done
        # Those it moved to the Trash come back first, in the same transaction as the rest, so
        # the rest finds everyone it knew, and a refusal leaves them in the Trash.
        back = await _in_trash(ctx, step.removed)
        async with AsyncExitStack() as locks:
            for pid in sorted(back):
                await locks.enter_async_context(folder_lock(pid))
            await _apply_graph(ctx, step, forward=False, back=back)
        await _apply_files(ctx, step, forward=False)
    else:
        await _check_files(ctx, step, forward=True)
        await _apply_graph(ctx, step, forward=True)
        for pid in step.removed:
            await _apply_trash(ctx, "out", pid, forward=True)
        await _apply_files(ctx, step, forward=True)


async def _in_trash(ctx: Context, people: Iterable[str]) -> dict[str, TrashItem]:
    """The latest Trash entry of each of these people; refused if one isn't there."""
    wanted = list(people)
    if not wanted:
        return {}
    entries = [entry for entry in await people_service.trash(ctx) if not entry.damaged]
    found: dict[str, TrashItem] = {}
    for pid in wanted:
        entry = next((e.entry for e in entries if str(e.person_id) == pid), None)
        if entry is None:
            raise CantUndoError("someone it moved to the Trash is no longer there")
        found[pid] = await asyncio.to_thread(read_trash_item, ctx.data_dir, entry)
    return found


def _own_files(ctx: Context, people: Iterable[str]) -> dict[str, bytes]:
    """Each person's own files, such as their photo and story, by their place under the data
    folder; not who they are or who changed them, and nothing half-written."""
    found: dict[str, bytes] = {}
    for pid in people:
        for path in [Path(file.path) for file in files_under(person_dir(ctx.data_dir, pid))]:
            if path.name not in _NOT_OWN and not not_the_familys(path):
                found[path.relative_to(ctx.data_dir).as_posix()] = bytes_when_free(path)
    return found


def _files_now(ctx: Context, paths: Iterable[str]) -> dict[str, bytes | None]:
    files: dict[str, bytes | None] = {}
    for path in paths:
        target = ctx.data_dir / path
        files[path] = bytes_when_free(target) if target.is_file() else None
    return files


def _owner(path: str) -> str:
    """Whose file this is: people/<their id>/..."""
    return path.split("/")[1]


def _by_owner(step: Step) -> list[tuple[str, list[str]]]:
    """The files the step wrote, person by person."""
    owners = sorted({_owner(path) for path in step.files})
    return [(owner, [path for path in step.files if _owner(path) == owner]) for owner in owners]


async def _check_files(ctx: Context, step: Step, *, forward: bool) -> None:
    """Every file the step wrote is still as it left it: a photo or story changed since is
    never overwritten. And none is open in another program, before the tree changes: it would
    go back without them."""
    now = await asyncio.to_thread(_files_now, ctx, step.files)
    for path, image in step.files.items():
        expected, _ = image.get(forward)
        if now[path] != expected:
            whose = step.people.get(_owner(path))
            name = whose.name if whose else "someone"
            raise CantUndoError(f"{name}'s photo or story has changed since")
    for owner, paths in _by_owner(step):
        try:
            await asyncio.to_thread(all_free, [ctx.data_dir / path for path in paths])
        except PermissionError as error:
            whose = step.people.get(owner)
            raise people_service.in_use(whose.name if whose else "someone") from error


async def _apply_files(ctx: Context, step: Step, *, forward: bool) -> None:
    def put(paths: list[str]) -> None:
        for path in paths:
            _, wanted = step.files[path].get(forward)
            target = ctx.data_dir / path
            if wanted is None:
                target.unlink(missing_ok=True)
            else:
                atomic_write(target, wanted)

    for owner, paths in _by_owner(step):
        async with folder_lock(owner):
            await asyncio.to_thread(put, paths)


async def _apply_trash(ctx: Context, direction: str, person_id: str, *, forward: bool) -> None:
    # Back out of the Trash to undo a move there, or to redo a move back; else into it.
    if (direction == "out") != forward:
        # Their latest entry: an undo may have put them back in the Trash under a new one.
        entry = next(
            (e.entry for e in await people_service.trash(ctx) if str(e.person_id) == person_id),
            None,
        )
        if entry is None:
            raise CantUndoError("they're no longer in the Trash")
        try:
            await people_service.restore(ctx, entry, whole=True)
        except RuleError as error:
            if error.code == "not_whole":
                raise CantUndoError(error.message.rstrip(".")) from error
            if error.code in _LATER:
                raise
            raise CantUndoError("the Trash has changed since") from error
        except NotFoundError as error:
            raise CantUndoError("the Trash has changed since") from error
    else:
        try:
            await people_service.delete_person(ctx, UUID(person_id))
        except (RuleError, NotFoundError) as error:
            if isinstance(error, RuleError) and error.code in _LATER:
                raise
            raise CantUndoError("they have changed since") from error


async def _apply_settings(
    ctx: Context, before: TreeSettings, after: TreeSettings, *, forward: bool
) -> None:
    now, wanted = (before, after) if forward else (after, before)
    if await asyncio.to_thread(read_tree_settings, ctx.data_dir, surely=True) != now:
        raise CantUndoError("the tree's settings have changed since")
    await asyncio.to_thread(write_tree_settings, ctx.data_dir, wanted)


async def _apply_pins(ctx: Context, before: MapPins, after: MapPins, *, forward: bool) -> None:
    now, wanted = (before, after) if forward else (after, before)
    if await asyncio.to_thread(read_pins, ctx.data_dir, surely=True) != now:
        raise CantUndoError("the places on the map have changed since")
    await asyncio.to_thread(write_pins, ctx.data_dir, wanted)


async def _check_graph(tx: Tx, step: Step, *, forward: bool) -> None:
    """Everything the step touched is still as it left it, and can be put back."""
    changed: set[str] = set().union(*(image.changed_keys() for image in step.people.values()))
    present = await repo.properties(tx, step.people, changed)
    for pid, image in step.people.items():
        expected, _ = image.get(forward)
        current = present.get(pid)
        if (expected is None) != (current is None) or (
            expected is not None
            and current is not None
            and any(current.get(k) != expected.get(k) for k in image.changed_keys())
        ):
            raise CantUndoError(f"{image.name} has changed since")
    links = await repo.links_by_id(tx, step.links)
    for lid, link in step.links.items():
        expected_link, _ = link.get(forward)
        current_link = links.get(lid)
        if (expected_link is None) != (current_link is None) or (
            expected_link is not None
            and current_link is not None
            and (
                any(current_link[part] != expected_link[part] for part in _ENDS)
                or any(
                    current_link["props"].get(k) != expected_link["props"].get(k)
                    for k in link.changed_keys()
                )
            )
        ):
            raise CantUndoError("a link it changed has been changed again since")
    leaving = [
        lid for lid, link in step.links.items() if link.get(forward)[1] is None or link.moved()
    ]
    going = [pid for pid, image in step.people.items() if image.get(forward)[1] is None]
    if going and await repo.other_links(tx, going, leaving):
        raise CantUndoError("someone it added has been linked to others since")
    kinds: set[str] = set()
    for link in step.links.values():
        _, wanted = link.get(forward)
        if wanted is not None and wanted["type"] == "PARENT_OF" and wanted["props"].get("kind"):
            kinds.add(str(wanted["props"]["kind"]))
    if missing := kinds - await repo.kinds_present(tx, kinds):
        raise CantUndoError(f"the relationship kind '{sorted(missing)[0]}' has been deleted")


async def _apply_graph(
    ctx: Context, step: Step, *, forward: bool, back: Mapping[str, TrashItem] | None = None
) -> None:
    """The people and links as the step should leave them, in one transaction; `back`, those
    it brings back from the Trash first, by their entries."""
    # Anyone it would take out must have nothing of their own yet, such as a photo. person.json
    # and the journal only say who they are and who changed them.
    going = [pid for pid, image in step.people.items() if image.get(forward)[1] is None]
    for pid in going:
        if not await asyncio.to_thread(bare, person_dir(ctx.data_dir, pid)):
            raise CantUndoError(f"{step.people[pid].name} has a photo or a story now")

    new_people: list[Props] = []
    people_changes: dict[str, Props] = {}
    for pid, image in step.people.items():
        now, wanted = image.get(forward)
        if now is None and wanted is not None:
            new_people.append(wanted)
        elif now is not None and wanted is not None:
            people_changes[pid] = {k: wanted.get(k) for k in image.changed_keys()}
    old_links: list[str] = []
    new_links: list[repo.Link] = []
    link_changes: dict[str, Props] = {}
    for lid, link in step.links.items():
        now_link, wanted_link = link.get(forward)
        if now_link is not None and (wanted_link is None or link.moved()):
            old_links.append(lid)
        if wanted_link is not None and (now_link is None or link.moved()):
            new_links.append(wanted_link)
        elif now_link is not None and wanted_link is not None:
            link_changes[lid] = {k: wanted_link["props"].get(k) for k in link.changed_keys()}

    trash = dict(back or {})

    async def work(tx: Tx) -> None:
        # Those from the Trash, as they went, so the check finds everyone it knew. Their links
        # are checked with the step's, once all of it is done.
        back_links: list[str] = []
        for item in trash.values():
            try:
                await people_service.put_person_back(tx, item.tombstone)
            except RuleError as error:  # back in the tree some other way
                raise CantUndoError(error.message.rstrip(".")) from error
            returned = await people_service.put_links_back(tx, item.tombstone, checked=False)
            if not returned.whole:
                raise CantUndoError("someone they were linked to is no longer in the tree")
            back_links += returned.ids
        await _check_graph(tx, step, forward=forward)  # where it's written: nothing slips in
        await repo.delete_links(tx, old_links)
        await repo.delete_people(tx, going)
        await repo.create_people(tx, new_people)
        await repo.update_people(tx, people_changes)
        await repo.create_links(tx, new_links)
        await repo.update_links(tx, link_changes)
        # Each link put back keeps the rules a new one does: refused, nothing is done.
        put_back = [str(link["props"]["id"]) for link in new_links] + back_links
        broken = await relationships.broken(tx, put_back)
        if broken is not None:
            raise CantUndoError(f"a link it would put back breaks a rule. {broken.rstrip('.')}")

    async with people_service.files_back(ctx, list(trash.values())):  # their photos and stories
        await write(ctx, work)
    links_back = [link for item in trash.values() for link in item.tombstone["links"]]
    ends = {link[end] for link in links_back for end in ("source", "target")}
    await refresh_snapshots(ctx, (_snapshots_changed(step) | ends | set(trash)) - set(going))
    await asyncio.to_thread(remove_bare_folders, ctx.data_dir, going)


def _snapshots_changed(step: Step) -> set[str]:
    """Whose person.json the step changes: people whose details it changed, and both ends
    of every link it changed, since a person.json lists the relatives. Positions aren't in
    it, so Rearrange's hundreds of people aren't written again for nothing."""
    ids = {pid for pid, image in step.people.items() if image.changed_keys() - repo.POSITION}
    for link in step.links.values():
        for image in (link.before, link.after):
            if image is not None:
                ids |= {image["source"], image["target"]}
    return ids
