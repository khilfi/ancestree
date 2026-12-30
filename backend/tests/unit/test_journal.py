"""Who changed someone, and when: the journal in each person's folder, as the Undo
history tells it. Names are the fictional family's."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ancestree.services.history import LinkImage, PersonImage, Step
from ancestree.services.journal import journal_of, record
from ancestree.storage import files
from ancestree.storage import journal as storage

HASSAN = "00000000-0000-4000-8000-000000000001"
SITI = "00000000-0000-4000-8000-000000000002"
UNKNOWN = "00000000-0000-4000-8000-000000000003"


def a_step(label: str, **parts: object) -> Step:
    step = Step(label=label)
    for name, value in parts.items():
        setattr(step, name, value)
    return step


def test_each_person_a_step_changed_gets_a_line(tmp_path: Path) -> None:
    hassan = {"id": HASSAN, "full_name": "Hassan bin Ismail"}
    link = {"id": "l1", "type": "PARENT_OF", "source": HASSAN, "target": SITI, "props": {}}
    step = a_step(
        "Link Hassan and Siti",
        people={HASSAN: PersonImage(hassan, {**hassan, "nickname": "Pak Hassan"})},
        links={"l1": LinkImage(None, link)},
    )
    record(tmp_path, step, "Home PC", "done")
    [line] = journal_of(tmp_path, HASSAN)
    assert (line.what, line.by, line.from_computer) == ("Link Hassan and Siti", "Home PC", None)
    assert [entry.what for entry in journal_of(tmp_path, SITI)] == ["Link Hassan and Siti"]

    record(tmp_path, step, "Home PC", "undone")
    assert [entry.what for entry in journal_of(tmp_path, HASSAN)] == [
        "Undid: Link Hassan and Siti",
        "Link Hassan and Siti",
    ]


def test_changes_brought_in_say_where_they_came_from(tmp_path: Path) -> None:
    siti = {"id": SITI, "full_name": "Siti binti Hassan"}
    step = a_step(
        "Changes from Mak Long's laptop",
        people={SITI: PersonImage(siti, {**siti, "occupation": "Teacher"})},
        sent_by={"computer": "Mak Long's laptop", "email": "r@example.com", "sent": "2026-10-02"},
    )
    record(tmp_path, step, "Home PC", "done")
    [line] = journal_of(tmp_path, SITI)
    assert (line.by, line.from_computer, line.from_email) == (
        "Home PC",
        "Mak Long's laptop",
        "r@example.com",
    )
    assert line.sent_at is not None


def test_no_line_for_whoever_went_to_the_trash_nor_an_unknown_parent(tmp_path: Path) -> None:
    unknown = {"id": UNKNOWN, "full_name": "Unknown parent", "placeholder": True}
    step = a_step(
        "Move Hassan bin Ismail to the Trash",
        trash=("out", HASSAN),
        people={UNKNOWN: PersonImage(unknown, {**unknown, "birth_year": 1900})},
    )
    record(tmp_path, step, "", "done")
    assert not (tmp_path / "people" / HASSAN).exists()  # their folder went with them
    assert not (tmp_path / "people" / UNKNOWN).exists()
    record(tmp_path, step, "", "undone")  # back from the Trash
    assert [line.what for line in journal_of(tmp_path, HASSAN)] == [
        "Undid: Move Hassan bin Ismail to the Trash"
    ]


def test_only_the_newest_are_kept_and_a_damaged_journal_is_none(tmp_path: Path) -> None:
    for number in range(storage.KEPT + 5):
        storage.add_change(
            tmp_path, HASSAN, {"at": "2026-10-02T01:00:00+08:00", "what": f"{number}"}
        )
    lines = journal_of(tmp_path, HASSAN)
    assert len(lines) == storage.KEPT
    assert lines[0].what == f"{storage.KEPT + 4}"  # the newest first
    path = tmp_path / "people" / SITI / storage.JOURNAL
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"changes": [{"what": "no time"}, "not a change"]}), "utf-8")
    assert journal_of(tmp_path, SITI) == []


def test_a_journal_in_use_is_never_started_afresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Read as empty while another program had it, it was written again with one change in it."""
    storage.add_change(tmp_path, SITI, {"at": "2026-12-01T10:00:00+08:00", "what": "Add Siti"})

    def busy(*_: object) -> bytes:
        raise PermissionError(13, "The process cannot access the file")

    with monkeypatch.context() as patched:
        patched.setattr(Path, "read_bytes", busy)
        patched.setattr(files, "_WAITS", (), raising=False)
        with pytest.raises(PermissionError):
            storage.add_change(
                tmp_path, SITI, {"at": "2026-12-02T10:00:00+08:00", "what": "Edit Siti"}
            )

    assert [change["what"] for change in storage.read_journal(tmp_path, SITI)] == ["Add Siti"]


@pytest.mark.parametrize(
    "damaged", [b'{"format": 1, "chan', b"[]", b'{"changes": {}}', b"\xff\xfe"]
)
def test_a_damaged_journal_is_kept_beside_not_written_over(tmp_path: Path, damaged: bytes) -> None:
    """The next change wrote over it, and all that could still be read in it went for good."""
    path = tmp_path / "people" / SITI / storage.JOURNAL
    path.parent.mkdir(parents=True)
    path.write_bytes(damaged)
    for what in ("Edit Siti", "Edit Siti again"):
        storage.add_change(tmp_path, SITI, {"at": "2026-12-02T10:00:00+08:00", "what": what})

    changes = storage.read_journal(tmp_path, SITI)
    assert [change["what"] for change in changes] == ["Edit Siti", "Edit Siti again"]
    # In settings/, which stays on this computer: what's in her own folder travels.
    kept = tmp_path / "settings" / f"journal-{SITI}.damaged.json"
    assert kept.read_bytes() == damaged
    assert [file.name for file in path.parent.iterdir()] == [storage.JOURNAL]
