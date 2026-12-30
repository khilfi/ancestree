"""The small notes AncesTree keeps beside the family: damaged, from a later version, or marked
read-only, none stops anything else, and what can't be read is said. Made-up folders only."""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, get_args, get_origin, get_type_hints

import pytest

from ancestree.config import WhichFamily
from ancestree.familyfolder.protect import write_secret
from ancestree.services import elsewhere, keeping
from ancestree.services.context import Context
from ancestree.services.familyfolder import Setup
from ancestree.storage.files import as_kept, write_json

FAMILY = WhichFamily("3f9c0a1b2c3d4e5f", "Keluarga Contoh")
BACKUP = "ancestree-backup-2026-10-01T09-00-00.zip"


@pytest.fixture
def ctx(tmp_path: Path) -> Context:
    data, backups = tmp_path / "family", tmp_path / "backups"
    data.mkdir()
    backups.mkdir()
    (backups / BACKUP).write_bytes(b"a made-up archive")
    (tmp_path / "usb").mkdir()
    return Context(None, "neo4j", data, backups, True, FAMILY)  # type: ignore[arg-type]


def filled(hint: Any, one: Any = None) -> Any:
    """A value of a field's own kind, that isn't what it starts as."""
    of, held = get_origin(hint), get_args(hint)
    if of is Literal:
        return held[0] if one is None else one
    if of is list:
        return [filled(held[0])]
    if of is dict:
        return {"a": filled(held[1])}
    return {str: "2026-10-01T09:00:00+00:00", int: 7, bool: True, Any: "anything"}[hint]


@pytest.mark.parametrize("kind", [Setup, elsewhere.Chosen, keeping.Note])
def test_every_part_of_a_note_comes_back_as_it_was_kept(kind: type) -> None:
    """`role`, one of two words, was left aside as of no kind known, and every computer in a
    family folder would have been told its part in it can't be opened."""
    hints = get_type_hints(kind)
    whole = kind(**{name: filled(hint) for name, hint in hints.items()})
    kept = json.loads(json.dumps(asdict(whole)))
    assert set(kept) == set(hints)
    assert as_kept(kind, kept) == kept
    assert kind(**as_kept(kind, kept)) == whole


@pytest.mark.parametrize("role", ["keeper", "member"])
def test_a_part_in_the_family_folder_keeps_its_role(role: Literal["keeper", "member"]) -> None:
    fresh = Setup(role, "folder", "Keluarga Contoh", "PC", "keeper@example.com")
    assert Setup(**as_kept(Setup, asdict(fresh))) == fresh


def test_a_note_keeps_what_fits_and_leaves_the_rest_aside() -> None:
    @dataclass
    class Made:
        one: Literal["a", "b"] = "a"
        either: str | None = "x"
        number: float = 0.5
        count: int = 0
        words: list[str] = field(default_factory=list)

    assert as_kept(Made, {"one": "b", "either": None, "number": 3, "count": 2, "words": ["y"]}) == {
        "one": "b",
        "either": None,
        "number": 3,
        "count": 2,
        "words": ["y"],
    }
    odd = {"one": "c", "either": 5, "number": "3", "count": True, "words": [1], "later": "teal"}
    assert as_kept(Made, odd) == {}


def test_a_file_marked_read_only_is_written_all_the_same(tmp_path: Path) -> None:
    """As one copied back from a disc is: nothing in it could be changed any more."""
    path = tmp_path / "app.json"
    path.write_text("{}")
    path.chmod(0o444)
    write_json(path, {"me": 1})
    assert json.loads(path.read_bytes()) == {"me": 1}
    secret = tmp_path / "secret.bin"
    secret.write_bytes(b"old")
    secret.chmod(0o444)
    write_secret(secret, b"new")
    assert secret.read_bytes() != b"old"


@pytest.mark.parametrize(
    "what", [b"", bytes(90), b'{"folder": "E:', b"[1]", b"5", b'{"folder": 5, "locked": "yes"}']
)
def test_a_damaged_note_of_the_second_place_is_said(
    ctx: Context, tmp_path: Path, what: bytes
) -> None:
    """Read as none, the copies stopped, and Settings showed the place never chosen."""
    elsewhere.choose(ctx, str(tmp_path / "usb"), None)
    (ctx.data_dir / "elsewhere.json").write_bytes(what)
    assert elsewhere.catch_up(ctx) == 0
    status = elsewhere.status(ctx)
    assert status is not None
    assert "choose the place again" in status.problem
    elsewhere.choose(ctx, str(tmp_path / "usb"), None)
    assert elsewhere.catch_up(ctx) == 1
    elsewhere.stop(ctx)
    assert elsewhere.status(ctx) is None


def test_what_a_later_version_keeps_of_the_second_place_is_left_aside(
    ctx: Context, tmp_path: Path
) -> None:
    elsewhere.choose(ctx, str(tmp_path / "usb"), None)
    path = ctx.data_dir / "elsewhere.json"
    write_json(path, {**json.loads(path.read_bytes()), "colour": "teal", "copied": 7})
    assert elsewhere.catch_up(ctx) == 1
    status = elsewhere.status(ctx)
    assert status is not None
    assert (status.problem, status.copies) == ("", 1)


@pytest.mark.parametrize(
    "what", [b"", b"[1]", b'{"at": 5}', b'{"at": "last week", "backups": 2}', b'{"stayed": "two"}']
)
def test_a_damaged_note_of_what_went_to_the_bin_is_none(ctx: Context, what: bytes) -> None:
    (ctx.data_dir / keeping.NOTE).write_bytes(what)
    assert keeping.binned(ctx) is None
