"""Several families on one computer (0.4.0): each completely apart, one open at a time.

AncesTree's own folder holds `families.json`: the families on this computer, each one's name and
folder, and which is open. Every family's folder holds the same three:

    family/    its data folder: photos, stories, settings, the Trash, its family folder's part
    neo4j/     its own database: its settings, its store, its password
    backups/   its backups

The family there before 0.4.0 stays where it was, as the first: its folder is AncesTree's own
folder. Each family added since has one of its own, families/<id>/. Neo4j and its Java, in
neo4j/runtime/ of AncesTree's own folder, serve every family and hold none.

The engine opens one family, and is given that family's folders alone: one family's database
can't show another's people, as no filter keeps them apart that could be missed. Switching is
the engine starting again on the other family's folders.

A family removed goes to removed/, with its three folders, for 30 days, and can be put back;
then it's deleted, as people are from the Trash.

A list that's damaged or gone is made again from the families' folders (found.py), and what was
there is kept beside it: it never stops AncesTree opening, and no family is left out.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import secrets
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ancestree.desktop.found import families_found
from ancestree.storage.files import atomic_write, moved, read_when_free, unused_path

log = logging.getLogger(__name__)

FILE = "families.json"
DAMAGED = "families.damaged.json"  # one that couldn't be read, kept for whoever can mend it
FIRST = "."  # the first family's folder: AncesTree's own, where it always was
REMOVED = "removed"
KEEP_REMOVED = timedelta(days=30)
GOING = ".going"  # after the name of a removed family's folder being deleted: what's left of one
ID = re.compile(r"[0-9a-f]{16}")
NAME_LENGTH = 60
# A family's database files in its neo4j/ folder: Neo4j's program and Java, in the first
# family's, aren't its own.
DATABASE = ("conf", "store", "password")


class FamiliesError(Exception):
    """What can't be done with the families here, in plain words, with a code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Family:
    id: str
    name: str
    folder: str  # relative to AncesTree's own folder
    added: str
    # What the family last said of itself while open: its part in a family folder ("keeper",
    # "member", "waiting" to be let in, "removed", or "" for none) and when it was last in step
    # with it.
    role: str = ""
    in_step: str = ""
    # A backup to restore when it next opens, by name in its backups/: a family added from it.
    restore: str = ""
    removed: str = ""  # when it was removed, if it's in removed/
    # The example family: made up, to look around in; and filled with it when it
    # next opens, which it is once.
    example: bool = False
    fill: bool = False
    tried: bool = False  # a start began on `restore` or `fill`, and hasn't said it's done
    # When its backups were last saved to a folder by Remove AncesTree from this computer… (D88):
    # a copy in another place, as the uninstaller's note counts them.
    saved: str = ""


@dataclass(frozen=True)
class Places:
    """A family's three folders."""

    data: Path
    neo4j: Path
    backups: Path


def clean_name(name: str) -> str:
    """A family's name as it's kept: on one line, without spaces around it."""
    cleaned = " ".join(name.split())[:NAME_LENGTH]
    if not cleaned:
        raise FamiliesError("no_name", "A family needs a name.")
    return cleaned


@dataclass
class Families:
    """The families on this computer, kept in `families.json` in AncesTree's own folder."""

    root: Path
    open_id: str = ""
    families: list[Family] = field(default_factory=list)
    removed: list[Family] = field(default_factory=list)
    # Told after each save: the engine keeps the uninstaller's note in step with it.
    saved: Callable[[Families], object] | None = field(default=None, repr=False, compare=False)

    @classmethod
    def load(cls, root: Path, first_name: str = "My family") -> Families:
        """The families here; the first time, the family already here, as the first."""
        path = root / FILE
        damaged: bytes | None = None
        if path.exists():
            try:
                if path.is_dir():
                    raise ValueError("a folder is in its place")
                return cls._listed(root, json.loads(read_when_free(path)))
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                log.warning("The families' list can't be read, and is made again: %r", error)
                damaged = None if path.is_dir() else path.read_bytes()
                moved(path, unused_path(root / DAMAGED))
        families = cls._listed(root, families_found(root, damaged, clean_name(first_name)))
        families.save()
        return families

    @classmethod
    def _listed(cls, root: Path, saved: dict[str, Any]) -> Families:
        """The families as `families.json` keeps them; ValueError, KeyError or TypeError where
        it isn't as AncesTree writes it."""
        families = cls(
            root,
            saved["open"],
            [_family(family) for family in saved["families"]],
            [_family(family) for family in saved.get("removed", [])],
        )
        if not families.families:
            raise ValueError("no family in it")
        for family in families.removed:
            if datetime.fromisoformat(family.removed).tzinfo is None:
                raise ValueError("a time with no zone")
        if families.find(families.open_id) is None:
            families.open_id = families.families[0].id  # chosen, then removed by hand
        return families

    def save(self) -> None:
        """Written whole: under a temporary name, on the disk, then renamed, so a power cut
        never leaves half of it."""
        self.root.mkdir(parents=True, exist_ok=True)
        saved = {
            "format": 1,
            "open": self.open_id,
            "families": [asdict(family) for family in self.families],
            "removed": [asdict(family) for family in self.removed],
        }
        atomic_write(self.root / FILE, json.dumps(saved, indent=1, ensure_ascii=False).encode())
        if self.saved is not None:
            self.saved(self)

    # Finding

    def find(self, family_id: str) -> Family | None:
        return next((family for family in self.families if family.id == family_id), None)

    def get(self, family_id: str) -> Family:
        family = self.find(family_id)
        if family is None:
            raise FamiliesError("no_such_family", "There's no such family on this computer.")
        return family

    @property
    def open(self) -> Family:
        return self.get(self.open_id)

    def places(self, family: Family) -> Places:
        folder = self.root / family.folder
        if not folder.resolve().is_relative_to(self.root.resolve()):
            # Never a folder outside AncesTree's own, whatever families.json says.
            raise FamiliesError("no_such_family", "There's no such family on this computer.")
        return Places(folder / "family", folder / "neo4j", folder / "backups")

    # Changing

    @contextmanager
    def _changing(self) -> Iterator[None]:
        """A change to the list, saved as it ends; or, where it can't be, the list as it was:
        else the next save, a minute later, made what had been said to have failed."""
        open_id, families, removed = self.open_id, list(self.families), list(self.removed)
        kept = [(family, replace(family)) for family in [*families, *removed]]
        try:
            yield
            self.save()
        except OSError:
            for family, was in kept:
                for each in fields(Family):
                    setattr(family, each.name, getattr(was, each.name))
            self.open_id, self.families, self.removed = open_id, families, removed
            raise

    def add(
        self,
        name: str,
        family_id: str | None = None,
        *,
        example: bool = False,
        backup: tuple[Path, str] | None = None,
    ) -> Family:
        """A new family, empty, in a folder of its own; `family_id`: the id it had elsewhere,
        when it comes from a backup. An id that isn't one AncesTree makes (16 hex digits) is
        a backup's that was tampered with: the family gets a new one, and never a folder named
        by it. The example family is filled when it first opens. `backup`: a backup to move
        into its backups, by this name, and to restore when it first opens."""
        if family_id is not None and not ID.fullmatch(family_id):
            family_id = None
        if family_id is not None and (self.find(family_id) or self._removed(family_id)):
            raise FamiliesError(
                "family_here",
                "That family is on this computer already. Open it, and restore the backup there.",
            )
        family_id = family_id or secrets.token_hex(8)
        family = Family(family_id, clean_name(name), f"families/{family_id}", _now())
        family.example = family.fill = example
        folder = self.root / family.folder
        new = not folder.exists()
        try:
            for place in (self.places(family).data, self.places(family).backups):
                place.mkdir(parents=True, exist_ok=True)
            if backup is not None:  # there before it's listed: it would open empty
                moved(backup[0], self.places(family).backups / backup[1])
                family.restore = backup[1]
            with self._changing():
                self.families.append(family)
        except OSError:
            if new:
                shutil.rmtree(folder, ignore_errors=True)
            raise
        return family

    def rename(self, family_id: str, name: str) -> Family:
        family = self.get(family_id)
        with self._changing():
            family.name = clean_name(name)
        return family

    def choose(self, family_id: str) -> Family:
        """The family to open at the next start."""
        family = self.get(family_id)
        with self._changing():
            self.open_id = family.id
        return family

    def note(self, family_id: str, **what: str | bool) -> None:
        """What a family says of itself while open: its part, when it was last in step, that
        its backup is restored."""
        family = self.find(family_id)
        if family is None:
            return
        if any(getattr(family, key) != value for key, value in what.items()):
            with self._changing():
                for key, value in what.items():
                    setattr(family, key, value)

    def first_filled(self, family_id: str) -> tuple[str, bool]:
        """What fills a family as it first opens: a backup's name, or whether the example. If
        AncesTree is stopped before it's `filled`, the next start tries once more, and none after
        that: it may be the backup that stops it, and the family is to open."""
        family = self.get(family_id)
        asked = family.restore, family.fill
        if family.tried:
            self.filled(family_id)
        elif any(asked):
            self.note(family_id, tried=True)
        return asked

    def filled(self, family_id: str) -> None:
        """The family has opened, filled or not: one that can't be restored stays in its
        backups."""
        self.note(family_id, restore="", fill=False, tried=False)

    def remove(self, family_id: str) -> Family:
        """A family out of the way: in removed/, with its three folders, for 30 days. Not the
        open one, whose database runs."""
        family = self.get(family_id)
        if family.id == self.open_id:
            raise FamiliesError(
                "family_open", "The family that's open can't be removed: open another first."
            )
        stamp = datetime.now().astimezone().strftime("%Y-%m-%dT%H-%M-%S")
        aside = self.root / REMOVED / f"{family.id}-{stamp}"
        moves: list[tuple[Path, Path]] = []
        if family.folder == FIRST:
            # Its folders sit beside Neo4j's program and Java, which stay.
            places = self.places(family)
            for place, name in ((places.data, "family"), (places.backups, "backups")):
                if place.exists():
                    moves.append((place, aside / name))
            for name in DATABASE:
                if (places.neo4j / name).exists():
                    moves.append((places.neo4j / name, aside / "neo4j" / name))
        else:
            source = self.root / family.folder
            if source.exists():
                moves += [(item, aside / item.name) for item in source.iterdir()]
        aside.mkdir(parents=True)
        if family.folder == FIRST:
            (aside / "neo4j").mkdir()
        with self._moved(family, moves):
            was = family.folder
            self.families.remove(family)
            family.folder = aside.relative_to(self.root).as_posix()
            family.removed = _now()
            self.removed.append(family)
        if was != FIRST:
            with contextlib.suppress(OSError):
                (self.root / was).rmdir()  # empty now
        return family

    @contextmanager
    def _moved(self, family: Family, moves: list[tuple[Path, Path]]) -> Iterator[None]:
        """A family's folders moved, then the list written in the body: all of it, or, with a
        file open in another program or the disk full, nothing, and the list as it was. Half
        moved, its database and its photos were in two places, and neither was listed."""
        done: list[tuple[Path, Path]] = []
        try:
            for source, target in moves:
                moved(source, target)
                done.append((source, target))
            with self._changing():
                yield
        except OSError as error:
            for source, target in reversed(done):
                moved(target, source)
            made = {target.parent for _, target in moves}
            for folder in sorted(made, key=lambda each: len(each.parts), reverse=True):
                with contextlib.suppress(OSError):
                    folder.rmdir()  # made for this, and empty again
            with contextlib.suppress(OSError):
                self.save()
            raise FamiliesError(
                "folder_in_use",
                f"{family.name}'s folder couldn't be moved, so nothing was changed. Close any "
                "program with a file of it open, then try again.",
            ) from error

    def _removed(self, family_id: str) -> Family | None:
        return next((family for family in self.removed if family.id == family_id), None)

    def put_back(self, family_id: str) -> Family:
        """A removed family back among the others, in a folder of its own."""
        family = self._removed(family_id)
        if family is None:
            raise FamiliesError("no_such_family", "There's no such family in the Trash.")
        target = self.root / "families" / family.id
        if target.exists():
            raise FamiliesError("family_here", "That family's folder is in use already.")
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._moved(family, [(self.root / family.folder, target)]):
            self.removed.remove(family)
            family.folder = target.relative_to(self.root).as_posix()
            family.removed = ""
            self.families.append(family)
        return family

    def tidy(self, now: datetime | None = None) -> list[str]:
        """Families removed over 30 days ago, deleted; the names of those that went. One with a
        file open in another program stays, whole and listed, for a later start."""
        now = now or datetime.now(UTC)
        gone: list[str] = []
        for family in list(self.removed):
            if now - datetime.fromisoformat(family.removed) < KEEP_REMOVED:
                continue
            folder = self.root / family.folder
            inside = folder.resolve().is_relative_to(self.root.resolve())
            if inside and folder.resolve() != self.root.resolve() and folder.exists():
                try:
                    moved(folder, folder.with_name(f"{folder.name}{GOING}"))
                except OSError as error:
                    log.warning("%s couldn't be deleted yet: %s", family.id, error)
                    continue
            self.removed.remove(family)
            gone.append(family.name)
        if gone:
            self.save()
        for left in (self.root / REMOVED).glob(f"*{GOING}"):
            shutil.rmtree(left, ignore_errors=True)
        return gone

    def listed(self) -> dict[str, Any]:
        """The families, as the app shows them."""
        return {
            "open": self.open_id,
            "families": [_shown(family, self.open_id) for family in self.families],
            "removed": [
                {"id": family.id, "name": family.name, "removed": family.removed}
                for family in self.removed
            ],
        }


def _shown(family: Family, open_id: str) -> dict[str, Any]:
    return {
        "id": family.id,
        "name": family.name,
        "open": family.id == open_id,
        "role": family.role,
        "in_step": family.in_step or None,
        "added": family.added,
        "example": family.example,
    }


def _family(saved: dict[str, Any]) -> Family:
    """A family as families.json keeps it, what a later version adds to it left aside."""
    known = {field.name: bool if field.type == "bool" else str for field in fields(Family)}
    family = Family(**{key: value for key, value in saved.items() if key in known})
    for name, kind in known.items():
        if not isinstance(getattr(family, name), kind):
            raise TypeError(f"{name} isn't as AncesTree writes it")
    return family


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
