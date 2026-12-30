"""settings/app.json holds several choices together, the places put on the map by hand among
them: none is ever lost by changing another."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import pytest
from neo4j import AsyncDriver

from ancestree.domain.graph import MeSettings, TreeSettings
from ancestree.domain.map import MapPins, Pin
from ancestree.familyfolder.entries import build_archive, family_entries
from ancestree.services import places
from ancestree.services.context import Context
from ancestree.services.history import History
from ancestree.storage import files
from ancestree.storage.settings import (
    read_me,
    read_pins,
    read_tree_settings,
    write_me,
    write_pins,
    write_tree_settings,
)


def in_use(monkeypatch: pytest.MonkeyPatch, held: Path, times: int) -> None:
    """The file is another program's to itself for the next `times` it's read."""
    read = Path.read_bytes
    left = [None] * times

    def busy(self: Path) -> bytes:
        if self == held and left:
            left.pop()
            raise PermissionError(13, "The process cannot access the file")
        return read(self)

    monkeypatch.setattr(Path, "read_bytes", busy)
    monkeypatch.setattr(files, "_WAITS", (0.0, 0.0), raising=False)


HERE = MeSettings(person=UUID("0192a000-0000-7000-8000-000000000001"))


def test_a_settings_file_in_use_for_a_moment_keeps_everything_else_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An antivirus or OneDrive had it open as the kinship language was changed: Me, the tree's
    settings and every place put on the map by hand were gone from it."""
    write_me(tmp_path, HERE)
    in_use(monkeypatch, tmp_path / "settings" / "app.json", 1)

    write_tree_settings(tmp_path, TreeSettings())

    assert read_me(tmp_path) == HERE


def test_a_settings_file_that_stays_in_use_is_never_written_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_me(tmp_path, HERE)
    in_use(monkeypatch, tmp_path / "settings" / "app.json", 3)

    with pytest.raises(PermissionError):
        write_tree_settings(tmp_path, TreeSettings())

    assert read_me(tmp_path) == HERE


@pytest.mark.anyio
@pytest.mark.parametrize("change", ["one more", "one less"])
async def test_a_place_put_on_the_map_as_the_file_is_in_use_loses_none_of_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    """Read as none while the file was in use, then written with the change once it wasn't."""
    here = [Pin(town=town, country="Malaysia", lat=3, lon=101) for town in ("Kuala A", "Kuala B")]
    write_pins(tmp_path, MapPins(pins=here))
    in_use(monkeypatch, tmp_path / "settings" / "app.json", 3)
    ctx = Context(cast(AsyncDriver, None), "neo4j", tmp_path)
    changed = (
        places.put_pin(ctx, here[0].model_copy(update={"town": "Kuala C"}))
        if change == "one more"
        else places.remove_pin(ctx, here[0].place())
    )

    with pytest.raises(PermissionError):
        await changed

    assert read_pins(tmp_path).pins == here


@pytest.mark.anyio
async def test_undo_of_a_place_never_takes_away_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file was another program's to itself as Undo noted what was there before: none, so
    Undo of one place took every place put on the map by hand off it."""
    ctx = Context(cast(AsyncDriver, None), "neo4j", tmp_path)
    kuantan, muar = (Pin(town=town, lat=2.5, lon=103.5) for town in ("Kuantan", "Muar"))
    write_pins(tmp_path, MapPins(pins=[kuantan]))
    history = History()

    async def put_muar() -> None:
        async with history.pins_change(ctx) as step:
            step.label = "Muar on the map"
            await places.put_pin(ctx, muar)

    with monkeypatch.context() as patched:
        in_use(patched, tmp_path / "settings" / "app.json", 3)
        with pytest.raises(PermissionError):  # nothing is changed: tried again, it's all there
            await put_muar()
    assert read_pins(tmp_path).pins == [kuantan]

    await put_muar()
    with monkeypatch.context() as patched:
        in_use(patched, tmp_path / "settings" / "app.json", 3)
        with pytest.raises(PermissionError):  # not that they've changed since, for good
            await history.undo(ctx)
    await history.undo(ctx)
    assert read_pins(tmp_path).pins == [kuantan]


@pytest.mark.anyio
async def test_undo_of_the_trees_settings_never_forgets_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = Context(cast(AsyncDriver, None), "neo4j", tmp_path)
    centred = TreeSettings(centre=HERE.person)
    write_tree_settings(tmp_path, centred)
    in_use(monkeypatch, tmp_path / "settings" / "app.json", 3)

    with pytest.raises(PermissionError):
        async with History().settings_change(ctx):
            pytest.fail("changed, with nothing known of what was there before")


def test_a_damaged_settings_file_is_kept_beside_the_new_one(tmp_path: Path) -> None:
    write_me(tmp_path, HERE)
    path = tmp_path / "settings" / "app.json"
    damaged = path.read_text(encoding="utf-8").replace("}", "", 1)
    path.write_text(damaged, encoding="utf-8")

    write_tree_settings(tmp_path, TreeSettings())

    assert path.with_name("app.damaged.json").read_text(encoding="utf-8") == damaged
    assert read_tree_settings(tmp_path) == TreeSettings()

    # Damaged once more: the first, which holds the most, was written over.
    path.write_bytes(b"")
    write_me(tmp_path, HERE)
    assert path.with_name("app.damaged.json").read_text(encoding="utf-8") == damaged


def test_two_settings_saved_at_once_are_both_kept(tmp_path: Path) -> None:
    for _ in range(20):
        with ThreadPoolExecutor() as pool:
            pool.submit(write_me, tmp_path, HERE)
            pool.submit(write_tree_settings, tmp_path, TreeSettings())
        assert set(json.loads((tmp_path / "settings" / "app.json").read_bytes())) == {"me", "tree"}
        (tmp_path / "settings" / "app.json").unlink()


EMPTY: dict[str, Any] = {
    "schema_version": 1,
    "people": [],
    "links": [],
    "relationship_kinds": [{"key": "biological", "blood": True}],
}


def test_the_familys_places_are_never_sent_as_taken_away_while_the_file_is_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Read as none for one round with the family folder, they were taken off every relative's
    map till the next; and, read so as a family arrived, off that computer's own for good."""
    write_pins(tmp_path, MapPins(pins=[Pin(town="Kuala A", country="Malaysia", lat=3, lon=101)]))
    held = tmp_path / "settings" / "app.json"

    in_use(monkeypatch, held, 1)
    sent = family_entries(EMPTY, tmp_path, "Contoh", lambda _: "blob", {})
    assert [pin["town"] for pin in sent["setting/places"]["pins"]] == ["Kuala A"]

    in_use(monkeypatch, held, 3)
    with pytest.raises(PermissionError):  # this round fails, and the next tries again
        family_entries(EMPTY, tmp_path, "Contoh", lambda _: "blob", {})


def test_a_family_that_arrives_while_the_file_is_in_use_never_costs_this_computers_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_me(tmp_path, HERE)
    entries = family_entries(EMPTY, tmp_path, "Contoh", lambda _: "blob", {})
    dest = tmp_path / "received"
    dest.mkdir()
    in_use(monkeypatch, tmp_path / "settings" / "app.json", 3)

    with pytest.raises(PermissionError):
        build_archive(entries, lambda _: None, tmp_path, dest)

    assert list(dest.iterdir()) == []
