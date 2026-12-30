"""Who changed someone, and when: each person's last changes, in
journal.json in their folder. So it travels with the family through the family folder, goes
into backups, and can be read without the app.

    {"format": 1, "changes": [{"at": ..., "what": "Edit Hassan bin Ismail", "by": "Home PC",
                               "from": {"computer": ..., "email": ..., "sent": ...}}, ...]}

"by" is the computer the change was made or brought in on; "from", for changes a relative's
computer sent through the family folder, is that computer, its owner's account and when it
sent them. The newest last.
"""

import json
import logging
from pathlib import Path
from typing import Any
from uuid import UUID

from ancestree.storage.files import moved, person_dir, read_when_free, unused_path, write_json

log = logging.getLogger(__name__)

JOURNAL = "journal.json"
KEPT = 30  # the newest changes kept for each person


def read_journal(data_dir: Path, person_id: UUID | str) -> list[dict[str, Any]]:
    """Someone's last changes, the newest last; none if there's no journal, or it can't be read."""
    try:
        return _changes(person_dir(data_dir, person_id) / JOURNAL) or []
    except OSError:
        return []


def _changes(path: Path) -> list[dict[str, Any]] | None:
    """Those in the file, if there's one; None if it's damaged (OSError if it's in use)."""
    if not path.exists():
        return []
    try:
        found = json.loads(read_when_free(path))
    except ValueError:
        return None
    changes = found.get("changes") if isinstance(found, dict) else None
    if not isinstance(changes, list):
        return None
    return [change for change in changes if isinstance(change, dict)]


def add_change(data_dir: Path, person_id: UUID | str, change: dict[str, Any]) -> None:
    """One more change to someone, the oldest let go beyond KEPT. OSError while the journal is
    in use, rather than a new one over all it held. A damaged one is kept in settings/, for
    whoever can mend it: in their own folder, it would travel to everyone's computer."""
    path = person_dir(data_dir, person_id) / JOURNAL
    changes = _changes(path)
    if changes is None:
        beside = unused_path(data_dir / "settings" / f"journal-{path.parent.name}.damaged.json")
        log.warning("%s's journal couldn't be read: kept as %s", path.parent.name, beside.name)
        beside.parent.mkdir(parents=True, exist_ok=True)
        moved(path, beside)
        changes = []
    write_json(path, {"format": 1, "changes": [*changes, change][-KEPT:]})
