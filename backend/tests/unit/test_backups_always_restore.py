"""Every backup made can be restored: while the app is used, on a full disk, whatever the family
keeps in its folders. Names are the fictional family's."""

import hashlib
import io
import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest

from ancestree.exchange import backup
from ancestree.exchange.backup import plain_name, write_archive
from ancestree.exchange.restore import ArchiveError, _stage, check_archive, safe_parts
from ancestree.migrations.runner import load_migrations
from ancestree.services.automatic import back_up_if_due
from ancestree.services.context import Context
from ancestree.storage import files

SITI = "0192a000-0000-7000-8000-000000000001"
GRAPH: dict[str, Any] = {
    "schema_version": 1,
    "people": [{"id": SITI, "full_name": "Siti binti Hassan"}],
    "links": [],
    "relationship_kinds": [{"key": "biological", "blood": True}],
}


@pytest.fixture
def data(tmp_path: Path) -> Path:
    folder = tmp_path / "data" / "people" / SITI
    folder.mkdir(parents=True)
    (folder / "person.json").write_text("{}", encoding="utf-8")
    (folder / "biography.md").write_text("Her story.", encoding="utf-8")
    return tmp_path / "data"


def test_a_backup_says_how_to_read_it_without_ancestree(data: Path, tmp_path: Path) -> None:
    """It may be opened years on, with no AncesTree to be had: which end of a link is the
    parent, and which of someone's pictures is the photo as it was given, can't be guessed."""
    made = write_archive(GRAPH, data, tmp_path / "backups")
    with ZipFile(made.path) as archive:
        says = archive.read("README.txt").decode("utf-8")
    for word in ("PARENT_OF", "SPOUSE_OF", "person.json", "biography.md", "original", "media/"):
        assert word in says, word


def test_a_file_saved_while_a_backup_is_made_doesnt_spoil_it(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The daily backup is made while the app is used. A file saved just after it was read had
    another checksum than what went in, and the whole backup was refused when it was needed."""
    story = data / "people" / SITI / "biography.md"
    opened = Path.open

    def saved_since(self: Path, *args: Any, **kwargs: Any) -> Any:
        if self == story and args[:1] == ("rb",):
            with opened(self, *args, **kwargs) as found:
                text = found.read()
            with opened(self, "wb") as again:
                again.write(text + b" And more.")
            return io.BytesIO(text)
        return opened(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", saved_since)
    made = write_archive(GRAPH, data, tmp_path / "backups")
    monkeypatch.undo()

    assert check_archive(made.path).files == 2


def test_someone_moved_to_the_trash_while_a_backup_is_made_is_in_it_whole(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = backup._data_files
    moves = [data / "trash" / f"2026-12-01T10-00-00_{SITI}" / "files"]

    def then_moved(folder: Path) -> list[Path]:
        found = listed(folder)
        if moves:
            entry = moves.pop()
            entry.parent.mkdir(parents=True)
            (data / "people" / SITI).rename(entry)
        return found

    monkeypatch.setattr(backup, "_data_files", then_moved)
    made = write_archive(GRAPH, data, tmp_path / "backups")

    assert check_archive(made.path).files == 2


def test_a_file_half_written_is_left_out(data: Path, tmp_path: Path) -> None:
    (data / "people" / SITI / ".biography.md.x1y2.tmp").write_text("Her st", encoding="utf-8")
    (data / "people" / SITI / "Her letters.tmp").write_text("The family's own", encoding="utf-8")

    assert write_archive(GRAPH, data, tmp_path / "backups").files == 3


def test_a_folder_that_cant_be_read_is_never_left_out_of_a_backup(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Her folder open in another program that has it to itself: the backup was made without her
    photo and her story, and listed as a good one."""
    listed = os.scandir
    refusing = [True]

    def refused(folder: Any) -> Any:
        if refusing and Path(folder).name == SITI:
            raise PermissionError(13, "Access is denied", str(folder))
        return listed(folder)

    monkeypatch.setattr(files, "_WAITS", (0.0,))
    monkeypatch.setattr(os, "scandir", refused)
    with pytest.raises(PermissionError):
        write_archive(GRAPH, data, tmp_path / "backups")
    assert list((tmp_path / "backups").iterdir()) == []

    refusing.clear()  # let go: whole again
    assert write_archive(GRAPH, data, tmp_path / "backups").files == 2


def test_a_backup_that_doesnt_fit_leaves_nothing_behind(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tried again every hour, each left as much of itself as the disk still held."""
    backups = tmp_path / "backups"

    monkeypatch.setattr(backup, "json", _FullAtTheEnd)
    with pytest.raises(OSError, match="No space"):
        write_archive(GRAPH, data, backups)

    assert list(backups.iterdir()) == []


class _FullAtTheEnd:
    """json, but the disk is full by the time the manifest is written."""

    @staticmethod
    def dumps(value: Any, **kwargs: Any) -> str:
        if "sha256" in value:
            raise OSError(28, "No space left on device")
        return json.dumps(value, **kwargs)


def test_everyone_restored_has_a_folder_but_an_unknown_parent(data: Path, tmp_path: Path) -> None:
    """Someone's folder that isn't there is taken for one lost, and put back; an unknown parent
    is nobody yet, and has none."""
    hassan, unknown = SITI[:-1] + "2", SITI[:-1] + "3"
    people = [
        *GRAPH["people"],
        {"id": hassan, "full_name": "Hassan"},
        {"id": unknown, "full_name": "Unknown parent", "placeholder": True},
    ]
    made = write_archive({**GRAPH, "people": people}, data, tmp_path / "backups")
    _stage(made.path, tmp_path / "staging")
    folders = {folder.name for folder in (tmp_path / "staging" / "people").iterdir()}
    assert folders == {SITI, hassan}
    assert json.loads((tmp_path / "staging" / "settings" / "app.json").read_text()) == {}


def test_a_finished_backup_looked_at_by_another_program_is_kept(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An antivirus opens a new file the moment it's whole: the backup couldn't have its name just
    then, and was thrown away."""
    rename, looked = Path.replace, list[str]()

    def looked_at(self: Path, target: Path) -> Path:
        if self.name.endswith(".partial") and not looked:
            looked.append(self.name)
            raise PermissionError(13, "The process cannot access the file")
        return rename(self, target)

    monkeypatch.setattr(Path, "replace", looked_at)
    monkeypatch.setattr("ancestree.storage.files.sys.platform", "win32")

    assert check_archive(write_archive(GRAPH, data, tmp_path / "backups").path).files == 2
    assert looked


def test_a_backup_a_crash_cut_short_goes_the_next_day(data: Path, tmp_path: Path) -> None:
    backups = tmp_path / "backups"
    backups.mkdir()
    old = backups / "ancestree-backup-2026-12-01T10-00-00-automatic.zip.partial"
    new = backups / "ancestree-backup-2026-12-02T10-00-00-automatic.zip.partial"
    for path in (old, new):
        path.write_bytes(b"PK half a backup")
    two_days_ago = time.time() - 2 * 24 * 60 * 60
    os.utime(old, (two_days_ago, two_days_ago))

    write_archive(GRAPH, data, backups)

    assert not old.exists()
    assert new.exists()  # perhaps being written now


def test_a_long_film_kept_in_someones_folder_comes_back(data: Path, tmp_path: Path) -> None:
    """Each backup was made with it, and refused for it when it was needed: "larger than any
    AncesTree backup holds"."""
    with (data / "people" / SITI / "Her 70th birthday.mp4").open("wb") as film:
        film.truncate(257 * 1024 * 1024)

    assert check_archive(write_archive(GRAPH, data, tmp_path / "backups").path).files == 3


def test_a_file_dated_before_1980_goes_in(data: Path, tmp_path: Path) -> None:
    """A zip can't say 1970, as a file from an old disk or camera may: it stopped every backup."""
    os.utime(data / "people" / SITI / "biography.md", (0, 0))

    assert check_archive(write_archive(GRAPH, data, tmp_path / "backups").path).files == 2


@pytest.mark.parametrize(
    ("name", "plain"),
    [
        ("Birth: Siti?.pdf", "Birth_ Siti_.pdf"),
        ("con.txt", "_con.txt"),
        ("Letter to Tok.", "Letter to Tok"),
        ("...", "_"),
        ("Sijil lahir.pdf", "Sijil lahir.pdf"),
        ("سيتي.jpg", "سيتي.jpg"),
    ],
)
def test_a_document_named_as_only_some_systems_can_is_named_plainly(name: str, plain: str) -> None:
    """A Mac keeps "Birth: Siti?.pdf" beside someone's photo; a restore refuses such a name, and
    with it the whole backup."""
    assert plain_name(name) == plain
    assert safe_parts([plain_name(name)])


def test_two_documents_that_come_to_one_name_are_both_kept(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = data / "people" / SITI
    (folder / "a_b.pdf").write_bytes(b"one")
    (folder / "a-b.pdf").write_bytes(b"two")
    monkeypatch.setattr(backup, "plain_name", lambda name: name.replace("-b.pdf", "_b.pdf"))

    made = write_archive(GRAPH, data, tmp_path / "backups")

    assert check_archive(made.path).files == 4


def test_a_backup_naming_a_file_no_backup_holds_is_refused(data: Path, tmp_path: Path) -> None:
    """One that isn't a person's, a setting's or the Trash's, or that Windows would keep under
    another name, or give to a device."""
    good = write_archive(GRAPH, data, tmp_path / "backups").path
    with ZipFile(good) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        held = {name: archive.read(name) for name in manifest["sha256"]}

    def says(changed: dict[str, Any], name: str | None = None) -> str:
        crafted = tmp_path / "crafted.zip"
        files = held | ({name: b"x"} if name else {})
        listed = {each: hashlib.sha256(found).hexdigest() for each, found in files.items()}
        with ZipFile(crafted, "w") as archive:
            for each, found in files.items():
                archive.writestr(each, found)
            archive.writestr("manifest.json", json.dumps(manifest | {"sha256": listed} | changed))
        with pytest.raises(ArchiveError) as refused:
            check_archive(crafted)
        return str(refused.value)

    for name in ("family/keys.json", "people/../../x", "people/a./x", "people/CON", "people/a:b"):
        assert "unexpected place" in says({}, name), name
    assert "newer AncesTree" in says({"format": 2})
    newest = max(migration.version for migration in load_migrations())
    assert "newer AncesTree" in says({"schema_version": newest + 1})


@pytest.mark.anyio
@pytest.mark.parametrize(("away", "due"), [(400, True), (0.04, False), (-0.5, False), (-2, True)])
async def test_a_backup_dated_long_after_now_doesnt_stop_the_daily_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, away: float, due: bool
) -> None:
    """Made while the computer's clock was a year ahead, it said for a year that today's was
    made already: no daily backup, and nothing said."""
    now = datetime.now().astimezone()
    when = now + timedelta(days=away)
    backups = tmp_path / "data" / "exports"
    backups.mkdir(parents=True)
    (backups / f"ancestree-backup-{when:%Y-%m-%dT%H-%M-%S}-automatic.zip").write_bytes(b"zip")
    asked = []

    async def nobody(*_: object) -> dict[str, Any]:
        asked.append("read")
        return {"people": []}

    monkeypatch.setattr("ancestree.services.automatic.export_graph", nobody)
    await back_up_if_due(Context(None, "", tmp_path / "data"), now)  # type: ignore[arg-type]

    assert bool(asked) is due
