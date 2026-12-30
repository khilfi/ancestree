"""The families' list made again from the families' own folders, where `families.json` is gone or
can't be read: a disk's fault, or an edit by hand, never stops AncesTree opening.

Every family is in its folder, and the folders say nearly all the list did: whose each is, those in
removed/ and since when, and which was open last, whose database was started last. A family's name
is taken from where it's written down, never guessed: what can still be read of the damaged list,
the uninstaller's note, which Windows keeps in step with it (removing.py), its newest backup, and
its family folder. One written nowhere is said to have none, to be named again in Settings.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import Any

from ancestree.exchange.restore import ArchiveError, read_info
from ancestree.seed.example import NAME as EXAMPLE_NAME
from ancestree.seed.example import load_example_family

UNNAMED = "A family without its name"
NOTE = "uninstall.ini"
_ID = re.compile(r"[0-9a-f]{16}")
_REMOVED = re.compile(r"([0-9a-f]{16})-(\d{4}-\d\d-\d\dT\d\d-\d\d-\d\d)")
_PARTS = ("family", "neo4j", "backups")  # what a family's folder holds: one of them at least
_NEWEST = 5  # how many of its newest backups are asked for a family's name


def families_found(root: Path, damaged: bytes | None, first_name: str) -> dict[str, Any]:
    """The list, as `families.json` keeps it, from what's in `root` and what can still be read of
    the damaged file. `first_name`: what the first family is called where nothing says."""
    text = (damaged or b"").decode("utf-8", errors="replace")
    known = _still_readable(text)
    noted = _names_noted(root)
    here = [_family(root, folder, known, noted, first_name) for folder in _folders(root)]
    unnamed = [family for family in here if family["name"] == UNNAMED]
    for number, family in enumerate(unnamed, start=1):
        family["name"] = UNNAMED if number == 1 else f"{UNNAMED} ({number})"  # told apart
    families = [family for family in here if not family["removed"]]
    if not families:  # a new computer, or only families removed
        families = [_family(root, ".", known, noted, first_name)]
    return {
        "open": _opened_last(root, text, families),
        "families": families,
        "removed": [family for family in here if family["removed"]],
    }


def _folders(root: Path) -> list[str]:
    """Each family's folder in `root`, by its path there: the first's, those added since, and
    those removed."""
    found = []
    # The first family's lies beside Neo4j's program, which alone isn't a family.
    if any((root / part).exists() for part in ("family", "neo4j/store", "backups")):
        found.append(".")
    for inside, name in (("families", _ID), ("removed", _REMOVED)):
        folder = root / inside
        found += [
            path.relative_to(root).as_posix()
            for path in (sorted(folder.iterdir(), key=_made) if folder.is_dir() else [])
            if name.fullmatch(path.name) and any((path / part).is_dir() for part in _PARTS)
        ]
    return found


def _family(
    root: Path,
    folder: str,
    known: dict[str, dict[str, Any]],
    noted: dict[str, str],
    first_name: str,
) -> dict[str, Any]:
    """A family as the list keeps it, from its folder."""
    place, kept = root / folder, known.get(folder, {})
    backups = sorted((place / "backups").glob("ancestree-backup-*.zip"), reverse=True)
    backed_up_id, backed_up_name = _in_backups(backups[:_NEWEST])
    removed = _REMOVED.fullmatch(place.name) if folder.startswith("removed/") else None
    of_its_own = place.name if folder.startswith("families/") else ""
    since = _when(kept.get("removed")) or (_stamped(removed[2]) if removed else None)
    name = (
        kept.get("name")
        or noted.get(folder)
        or backed_up_name
        or _in_its_family_folder(place)
        or (first_name if folder == "." else UNNAMED)
    )
    # The example is always added as a family of its own, never the first here.
    example = kept.get("example") is True or (
        folder != "." and name == EXAMPLE_NAME and _example_in(place)
    )
    new = folder != "." and not (place / "neo4j" / "store").exists()  # it has never opened
    return {
        "id": (removed[1] if removed else of_its_own)
        or kept.get("id")
        or backed_up_id
        or secrets.token_hex(8),
        "name": name,
        "folder": folder,
        "added": (_when(kept.get("added")) or _made_at(place)).isoformat(timespec="seconds"),
        # Added from a backup and not opened yet: it's restored as it opens.
        "restore": backups[0].name if new and backups else "",
        "removed": since.isoformat(timespec="seconds") if removed and since else "",
        "example": example,
        "fill": example and new and kept.get("fill") is True,
    }


def _still_readable(text: str) -> dict[str, dict[str, Any]]:
    """Each family that's whole in the damaged list, by its folder: only with a name and an id."""
    found: dict[str, dict[str, Any]] = {}
    for match in re.finditer(r"\{[^{}]*\}", text):
        try:
            one = json.loads(match[0])
        except ValueError:
            continue
        name, folder, family_id = one.get("name"), one.get("folder"), one.get("id")
        if (
            isinstance(folder, str)
            and isinstance(name, str)
            and (name := " ".join(name.split()))
            and isinstance(family_id, str)
            and _ID.fullmatch(family_id)
        ):
            found[folder] = {**one, "name": name}
    return found


def _names_noted(root: Path) -> dict[str, str]:
    """Each family's name by its folder, in the uninstaller's note, which only Windows has."""
    try:
        lines = (root / NOTE).read_text(encoding="utf-16").splitlines()
    except OSError, ValueError:
        return {}
    found, name = {}, ""
    for line in lines:
        key, _, value = line.partition("=")
        if key == "name":
            name = value.strip()
        elif key == "backups" and name and value:
            found[PureWindowsPath(value).parent.as_posix()] = name
    return found


def _in_backups(newest: list[Path]) -> tuple[str, str]:
    """A family's id and name as its newest backup that says them does (since 0.4.0)."""
    for path in newest:
        try:
            info = read_info(path)
        except ArchiveError:
            continue
        if info.family_id and info.family_name:
            return info.family_id, " ".join(info.family_name.split())
    return "", ""


def _in_its_family_folder(place: Path) -> str:
    try:
        setup = json.loads((place / "family" / "familyfolder" / "setup.json").read_bytes())
    except OSError, ValueError:
        return ""
    name = setup.get("family") if isinstance(setup, dict) else None
    return " ".join(name.split()) if isinstance(name, str) else ""


def _example_in(place: Path) -> bool:
    """Whether a family's folder holds the example family, whose people have the same ids in
    each. A family of one's own by that name is never taken for it, nor one with nobody yet, as
    a new computer's first family is."""
    people = place / "family" / "people"
    here = {path.name for path in people.iterdir()} if people.is_dir() else set[str]()
    example = load_example_family()
    return any(str(example.person_id(each.key)) in here for each in example.people)


def _opened_last(root: Path, text: str, families: list[dict[str, Any]]) -> str:
    """The family that was open: as the damaged list still says, or whose database's settings,
    written at each start, are the newest."""
    said = re.search(r'"open"\s*:\s*"([0-9a-f]{16})"', text)
    ids = [family["id"] for family in families]
    if said and said[1] in ids:
        return said[1]

    def started(family: dict[str, Any]) -> float:
        place = root / str(family["folder"])
        try:
            return (place / "neo4j" / "conf" / "neo4j.conf").stat().st_mtime
        except OSError:
            return 0.0

    newest: str = max(families, key=started)["id"]
    return newest


def _when(text: object) -> datetime | None:
    try:
        when = datetime.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None
    return when if when is None or when.tzinfo else when.astimezone()


def _stamped(stamp: str) -> datetime:
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H-%M-%S").astimezone()
    except ValueError:
        return datetime.now(UTC)


def _made(path: Path) -> float:
    try:
        stat = path.stat()
    except OSError:
        return 0.0
    return min(stat.st_ctime, stat.st_mtime)


def _made_at(path: Path) -> datetime:
    return datetime.fromtimestamp(_made(path), UTC)
