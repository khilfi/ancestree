"""Person folders, photos and the Trash on disk.

File names are always generated here, never taken from uploads, and every write is
atomic (temp file, then rename), so a crash can't leave half a file behind.
"""

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PurePath
from typing import Any, get_type_hints
from uuid import UUID

from pydantic import TypeAdapter, ValidationError

from ancestree.media.metadata import without_metadata
from ancestree.media.photos import AVATAR_SIZES, Crop, PhotoError, ProcessedPhoto, middle

log = logging.getLogger(__name__)

TRASH_DAYS = 30
COMING = ".coming-"  # in DATA_DIR, with whose it is: a new photo, until all of it is written
# In settings/: every photo kept here has been through clean_photos (0.4.2).
PHOTOS_CLEANED = "photos-without-metadata"
_TRASH_ENTRY = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}_[0-9a-f-]{36}$")


# How long to wait, in all, for another program to let go of a file or a folder: an antivirus or
# OneDrive looks at each new file for a moment, and Windows moves nothing that's open.
_WAITS = (0.02, 0.05, 0.1, 0.2, 0.4, 0.8)


def writable(path: Path) -> None:
    """Take a file's read-only mark away: Windows neither writes over nor deletes one that has it,
    as everything copied back from a disc, or from some disks, can."""
    with contextlib.suppress(OSError):
        if path.is_file() and not path.stat().st_mode & stat.S_IWRITE:
            path.chmod(stat.S_IREAD | stat.S_IWRITE)


def deletable(folder: Path) -> Path:
    """A folder about to be deleted, with no file in it marked read-only (`writable`)."""
    for path in folder.rglob("*"):
        writable(path)
    return folder


def moved(source: Path, target: Path) -> None:
    """Rename a file, over the one there, or a folder: whole, or not at all. On Windows one that's
    open in another program can't be, so it's tried again for a second or two."""
    for wait in _WAITS:
        try:
            source.replace(target)
        except PermissionError:
            if sys.platform != "win32":
                raise
            writable(target)
            time.sleep(wait)
        else:
            return
    source.replace(target)


_WORTH_SHARING = 64 * 1024  # bytes: a photo, say. A smaller file is as soon written again


def shared_from(here: Path, sha256: str, target: Path) -> bool:
    """`target` made a second name of the file at `here`, if that's the one wanted, so the photos
    aren't all written again each time a family comes in. False if it isn't, or this disk can't:
    it's to be written then. Never a story, which another program may write in where it is;
    AncesTree itself puts every file it changes in the old one's place. Nor one marked read-only:
    the mark is on every name of a file, and Windows takes away none of them."""
    if here.suffix.lower() in (".md", ".json"):
        return False
    try:
        if here.is_symlink() or here.stat().st_size < _WORTH_SHARING:
            return False
        if not os.access(here, os.W_OK):
            return False
        with here.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != sha256:
                return False
        os.link(here, target)
    except OSError:
        return False
    return True


def unused_path(path: Path) -> Path:
    """`path`, or with -2, -3... added if a file of that name is already there."""
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}-{number}{path.suffix}")
        number += 1
    return candidate


def bytes_when_free(path: Path) -> bytes:
    """What a file holds, waiting a moment for another program that has it to itself."""
    for wait in _WAITS:
        try:
            return path.read_bytes()
        except PermissionError:
            time.sleep(wait)
    return path.read_bytes()


def taken_away(path: Path) -> None:
    """A file taken away, though it's marked read-only (`writable`), waiting a moment for another
    program that has it open."""
    writable(path)
    for wait in _WAITS:
        try:
            return path.unlink(missing_ok=True)
        except PermissionError:
            time.sleep(wait)
    path.unlink(missing_ok=True)


def read_when_free(path: Path) -> str:
    """A file's text, waiting for it as `bytes_when_free` does. A mark at its start, as Notepad
    can save it with, isn't part of it."""
    return bytes_when_free(path).decode("utf-8-sig")


def _listed(folder: Path | str) -> list[os.DirEntry[str]]:
    for wait in _WAITS:
        try:
            with os.scandir(folder) as found:
                return list(found)
        except FileNotFoundError:
            return []  # nothing in it yet, or it went this moment
        except PermissionError:
            time.sleep(wait)
    with os.scandir(folder) as found:
        return list(found)


def files_under(folder: Path | str) -> Iterator[os.DirEntry[str]]:
    """Every file in a folder and the folders in it; none if it isn't there. One that can't be
    read is waited for, as `bytes_when_free` waits, and then it's an OSError: `rglob` passes over
    it without a word, and what's in it would be taken as gone, or never be in a backup. Windows
    gives each file's size and time with the folder's list, where asking for them file by file
    takes four times as long."""
    for entry in _listed(folder):
        if entry.is_dir(follow_symlinks=False):
            yield from files_under(entry.path)
        elif entry.is_file():
            yield entry


def as_kept(kind: type, saved: object) -> dict[str, Any]:
    """What of a dataclass kept as JSON it still takes: what a later version adds is left aside,
    and so is a value its field doesn't hold (one of its words, a list of text, a number)."""
    if not isinstance(saved, dict):
        raise TypeError(f"not a {kind.__name__}")
    kept: dict[str, Any] = {}
    for name, holds in get_type_hints(kind).items():
        if name in saved:
            with contextlib.suppress(ValidationError):
                TypeAdapter(holds).validate_python(saved[name], strict=True)
                kept[name] = saved[name]
    return kept


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        moved(Path(temp_name), path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


@contextlib.contextmanager
def written_whole(target: Path) -> Iterator[Path]:
    """For a file too big for `atomic_write`: where to write it, beside `target`, whose name it
    takes once all of it is written and on the disk. Nothing's left of one that couldn't be."""
    partial = target.with_name(f"{target.name}.partial")
    try:
        yield partial
        with partial.open("rb+") as file:
            os.fsync(file.fileno())
        moved(partial, target)
    finally:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)


def being_written(path: PurePath) -> bool:
    """Whether this is a file on its way to its place (`atomic_write`), whole there in a moment,
    or left by a crash: never sent or kept. A family's own document may end in .tmp too."""
    return path.name.startswith(".") and path.name.endswith(".tmp")


# What a computer's own system leaves in a folder someone looks into: the Mac's Finder, Windows'
# File Explorer, and KDE's Dolphin.
_LEFT_BY_SYSTEMS = frozenset({".ds_store", "desktop.ini", "thumbs.db", ".directory"})


def not_the_familys(path: PurePath) -> bool:
    """Whether a file in the family's folders is none of theirs, never sent or kept: one still
    `being_written`, or one a system leaves there, as the Mac's Finder does in each folder it's
    shown, and on some disks beside each file, "._" before its name."""
    name = path.name
    return being_written(path) or name.lower() in _LEFT_BY_SYSTEMS or name.startswith("._")


def write_json(path: Path, value: Any) -> None:
    atomic_write(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def person_dir(data_dir: Path, person_id: UUID | str) -> Path:
    # Going through UUID guarantees the name can't point outside people/.
    return data_dir / "people" / str(UUID(str(person_id)))


def write_snapshot(data_dir: Path, person_id: UUID | str, snapshot: dict[str, Any]) -> None:
    """person.json: who this folder belongs to, readable without the app (never read back)."""
    write_json(person_dir(data_dir, person_id) / "person.json", snapshot)


def remove_bare_folders(data_dir: Path, person_ids: Iterable[str]) -> int:
    """Remove the folders of people taken out of the tree, if they hold only person.json, and
    their journal.

    person.json is only a copy of what the database held; a folder with anything else in
    it (a photo, a biography) is left alone.
    """
    removed = 0
    for person_id in person_ids:
        folder = person_dir(data_dir, person_id)
        try:
            if folder.is_dir() and bare(folder):
                shutil.rmtree(folder)
                removed += 1
        except OSError as error:  # in use: they're out of the tree already, and it holds nothing
            log.warning("%s's folder couldn't be removed: %s", person_id, error)
    return removed


# --- Photos -------------------------------------------------------------------------------


def _profile(data_dir: Path, person_id: UUID | str) -> Path:
    return person_dir(data_dir, person_id) / "profile"


def _originals(profile: Path) -> list[Path]:
    return sorted(profile.glob("original.*")) if profile.is_dir() else []


def _derived(profile: Path) -> list[Path]:
    return [profile / "display.webp", *(profile / f"avatar-{s}.webp" for s in AVATAR_SIZES)]


def _new_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H-%M-%S-%f")


def all_free(paths: Iterable[Path]) -> None:
    """Whether these files can all be replaced or moved, before any is: PermissionError, with
    nothing changed, while one is open in another program, or being shown. Renaming a file to
    its own name changes nothing, and Windows refuses it as it would any other."""
    for path in paths:
        if path.exists():
            writable(path)  # one marked read-only is renamed all the same, but never deleted
            moved(path, path)


def _free(profile: Path) -> None:
    all_free([*_originals(profile), profile / "crop.json", *_derived(profile)])


def _keep_previous(profile: Path, stamp: str) -> str | None:
    """Move the current original and crop to previous/, under `stamp`: a new photo never destroys
    the old one. The stamp, or None when there was no photo."""
    kept = False
    for path in [*_originals(profile), profile / "crop.json"]:
        if path.exists():
            target = profile / "previous" / f"{stamp}-{path.name}"
            target.parent.mkdir(parents=True, exist_ok=True)
            moved(path, target)
            kept = True
    for derived in _derived(profile):
        derived.unlink(missing_ok=True)  # generated from the original; nothing is lost
    return stamp if kept else None


def _coming(data_dir: Path, person_id: UUID | str) -> Path:
    return data_dir / f"{COMING}{UUID(str(person_id))}"


def store_photo(
    data_dir: Path, person_id: UUID | str, original: bytes, photo: ProcessedPhoto
) -> str | None:
    """The new photo in place, the one before kept: its stamp in previous/, if there was one.
    PermissionError, with nothing changed, while one of its files is open (`_free`)."""
    profile = _profile(data_dir, person_id)
    # Without what the camera wrote into it, where it was taken included (0.4.2): the original
    # travels in backups, the family folder and copies.
    cleaned = without_metadata(original, photo.extension)
    # All of the new one written before the old one moves: a full disk, or one whose metadata
    # can't be taken out, leaves the old one shown. Outside people/, so no backup or relative
    # is ever sent one that isn't in place yet.
    coming = _coming(data_dir, person_id)
    shutil.rmtree(coming, ignore_errors=True)  # an earlier one's, that couldn't be finished
    try:
        atomic_write(coming / f"original.{photo.extension}", cleaned)
        _write_rendering(coming, photo)
        _free(profile)
        atomic_write(coming / _CHANGING, _new_stamp().encode())
    except BaseException:
        shutil.rmtree(coming, ignore_errors=True)
        raise
    return finish_photo(data_dir, person_id)


# In a photo's folder in COMING once it's all there, with the stamp the one before is kept under:
# from then on they change places, which the next start finishes if this one is cut short.
_CHANGING = ".changing"


def photos_cut_short(data_dir: Path) -> list[str]:
    """Whose photo was changing as the app was stopped (`finish_photo`)."""
    changing = data_dir.glob(f"{COMING}*/{_CHANGING}")
    return sorted(path.parent.name.removeprefix(COMING) for path in changing)


def finish_photo(data_dir: Path, person_id: UUID | str) -> str | None:
    """The new photo, all written, in place of the one before, which is kept: from wherever it
    was stopped. The stamp of the one before, if there was one."""
    profile, coming = _profile(data_dir, person_id), _coming(data_dir, person_id)
    stamp = (coming / _CHANGING).read_text(encoding="utf-8")
    profile.mkdir(parents=True, exist_ok=True)
    if new := _originals(coming):  # the first in, once the one before is away
        _keep_previous(profile, stamp)
        moved(new[0], profile / new[0].name)
    for path in sorted(coming.iterdir()):
        if path.name != _CHANGING:
            moved(path, profile / path.name)
    shutil.rmtree(coming, ignore_errors=True)
    return stamp if list((profile / "previous").glob(f"{stamp}-*")) else None


def clear_half_written(data_dir: Path) -> None:
    """As the app starts: what a crash left of files being written, in place only once whole."""
    for coming in data_dir.glob(f"{COMING}*"):
        if not (coming / _CHANGING).exists():
            shutil.rmtree(coming, ignore_errors=True)
    for path in (data_dir / "people").rglob(".*.tmp"):
        with contextlib.suppress(OSError):
            path.unlink()


def photo_originals(data_dir: Path) -> list[Path]:
    """Every photo's original kept here: people's, their earlier ones, and the Trash's."""
    found: list[Path] = []
    for root in (data_dir / "people", data_dir / "trash"):
        found += [
            path
            for path in (Path(file.path) for file in files_under(root))
            if path.parent.name in ("profile", "previous")
            and (path.name.startswith("original.") or "-original." in path.name)
        ]
    return sorted(found)


def photos_cleaned(data_dir: Path) -> bool:
    return (data_dir / "settings" / PHOTOS_CLEANED).is_file()


def _clean_photo(path: Path) -> bool:
    data = bytes_when_free(path)
    try:
        cleaned = without_metadata(data, path.suffix.removeprefix(".").lower())
    except Exception as error:  # whatever it is, the photos after it still lose theirs
        log.warning("A photo's metadata couldn't be taken out of %s: %s", path.name, error)
        return False
    if cleaned == data:
        return False
    atomic_write(path, cleaned)
    return True


def clean_photos(data_dir: Path) -> int:
    """Every photo's original kept here without what its camera wrote into it (0.4.2): those
    from before, and those a backup brings back. How many changed; one that can't be read as a
    photo is left as it is, and one in use now is looked at again at the next start."""
    changed, later = 0, False
    for path in photo_originals(data_dir):
        try:
            changed += _clean_photo(path)
        except OSError as error:
            log.warning("%s couldn't be looked at for its metadata yet: %s", path.name, error)
            later = True
    if later:
        return changed
    marker = data_dir / "settings" / PHOTOS_CLEANED
    if not marker.is_file():  # one a backup brings back stays as the backup holds it
        marker.parent.mkdir(parents=True, exist_ok=True)
        when = datetime.now().astimezone().isoformat(timespec="seconds")
        marker.write_text(when, encoding="utf-8")
    return changed


def store_rendering(data_dir: Path, person_id: UUID | str, photo: ProcessedPhoto) -> None:
    """Crop, avatars and the display copy, after a re-crop. PermissionError, with nothing
    changed, while one of them is open."""
    profile = _profile(data_dir, person_id)
    all_free([profile / "crop.json", *_derived(profile)])
    _write_rendering(profile, photo)


def _write_rendering(folder: Path, photo: ProcessedPhoto) -> None:
    write_json(folder / "crop.json", photo.crop.model_dump())
    atomic_write(folder / "display.webp", photo.display)
    for size, data in photo.avatars.items():
        atomic_write(folder / f"avatar-{size}.webp", data)


def whole_webp(path: Path) -> bool:
    """Whether a picture made here is all there, by its first bytes: they say what it is, and how
    long. A power cut or a failing disk leaves one empty, blank or cut short."""
    with path.open("rb") as file:
        head = file.read(12)
    length = int.from_bytes(head[4:8], "little") + 8
    return head[:4] == b"RIFF" and head[8:] == b"WEBP" and length <= path.stat().st_size


def mend_rendering(data_dir: Path, person_id: UUID | str, photo: ProcessedPhoto) -> None:
    """The pictures made from someone's photo that are damaged or gone, written again; one that's
    whole is left as it is, or it would go to everyone as changed."""
    profile = _profile(data_dir, person_id)
    made = {f"avatar-{size}.webp": data for size, data in photo.avatars.items()}
    for name, data in {"display.webp": photo.display, **made}.items():
        path = profile / name
        if not (path.is_file() and whole_webp(path)):
            atomic_write(path, data)


def read_original(data_dir: Path, person_id: UUID | str) -> bytes | None:
    originals = _originals(_profile(data_dir, person_id))
    return bytes_when_free(originals[0]) if originals else None


def read_crop(data_dir: Path, person_id: UUID | str) -> Crop | None:
    """The square of someone's photo that's shown; None if they have none. One that's damaged,
    or gone from beside its photo, is the middle of it."""
    path = _profile(data_dir, person_id) / "crop.json"
    if path.is_file():
        try:
            return Crop.model_validate_json(bytes_when_free(path))
        except ValueError as error:
            log.warning("A photo's crop couldn't be read: %s", error)
    original = read_original(data_dir, person_id)
    try:
        return middle(original) if original else None
    except PhotoError:
        return None


def remove_photo(data_dir: Path, person_id: UUID | str) -> str | None:
    """The stamp in previous/ of the photo taken off, if there was one. PermissionError, with
    nothing changed, while one of its files is open."""
    profile = _profile(data_dir, person_id)
    _free(profile)
    return _keep_previous(profile, _new_stamp())


def previous_photo(
    data_dir: Path, person_id: UUID | str, stamp: str
) -> tuple[bytes, Crop | None] | None:
    """A photo kept in previous/ by its stamp: its original and crop; None if it's gone."""
    previous = _profile(data_dir, person_id) / "previous"
    originals = sorted(previous.glob(f"{stamp}-original.*")) if previous.is_dir() else []
    if not originals:
        return None
    crop_file = previous / f"{stamp}-crop.json"
    crop = Crop.model_validate_json(bytes_when_free(crop_file)) if crop_file.exists() else None
    return bytes_when_free(originals[0]), crop


def photo_file(data_dir: Path, person_id: UUID | str, name: str) -> Path | None:
    path = _profile(data_dir, person_id) / name
    return path if path.is_file() else None


# --- Trash --------------------------------------------------------------------------------


@dataclass(frozen=True)
class TrashItem:
    entry: str
    tombstone: dict[str, Any]
    deleted_at: datetime


def _entry_dir(data_dir: Path, entry: str) -> Path:
    if not _TRASH_ENTRY.match(entry):
        raise KeyError(entry)
    return data_dir / "trash" / entry


def move_to_trash(data_dir: Path, person_id: str, tombstone: dict[str, Any]) -> str:
    """Put the tombstone and the person's folder in a new Trash entry; return its name. The
    folder goes whole, or, while a file in it is open in another program, not at all: then
    there's no entry, and everything is where it was (OSError). `end_move` once they're out of
    the tree too."""
    now = datetime.now().astimezone()
    entry = f"{now:%Y-%m-%dT%H-%M-%S}_{UUID(person_id)}"
    entry_dir = _entry_dir(data_dir, entry)
    entry_dir.mkdir(parents=True)
    try:
        start_move(data_dir, entry)
        write_json(entry_dir / "tombstone.json", {**tombstone, "deleted_at": now.isoformat()})
        folder = person_dir(data_dir, person_id)
        if folder.exists():
            moved(folder, entry_dir / "files")
    except BaseException:
        shutil.rmtree(entry_dir, ignore_errors=True)  # the tombstone alone
        raise
    return entry


# In a Trash entry from before its files move until the tree is written too: one still there at
# a start is a move that a crash or a power cut stopped half way.
_MOVING = ".moving"


def start_move(data_dir: Path, entry: str) -> None:
    atomic_write(_entry_dir(data_dir, entry) / _MOVING, b"")


def end_move(data_dir: Path, entry: str) -> None:
    with contextlib.suppress(OSError):  # in use: the next start sees it was done
        (_entry_dir(data_dir, entry) / _MOVING).unlink(missing_ok=True)


def moves_cut_short(data_dir: Path) -> list[tuple[str, str]]:
    """The Trash entries whose move, in or out, a crash stopped, each with whose it is. Never
    told by the folders alone: on a relative's computer someone can be back in the tree with
    nothing in their folder since the keeper took it out, and an old entry of theirs here."""
    root = data_dir / "trash"
    names = sorted(path.parent.name for path in root.glob(f"*/{_MOVING}"))
    return [(name, name.rpartition("_")[2]) for name in names if _TRASH_ENTRY.match(name)]


def bare(folder: Path) -> bool:
    """Whether a person's folder holds nothing of their own: only who they are, or nothing."""
    return all(
        file.name in ("person.json", "journal.json") or not_the_familys(PurePath(file.path))
        for file in files_under(folder)
    )


def files_out_of_trash(data_dir: Path, entry: str, person_id: str) -> None:
    """Move someone's files back into people/, whole or not at all; the entry stays until
    `remove_entry`. A folder there already that holds nothing of theirs makes way."""
    files = _entry_dir(data_dir, entry) / "files"
    if not files.exists():
        return
    target = person_dir(data_dir, person_id)
    if target.exists():
        if not bare(target):
            raise FileExistsError(target)
        shutil.rmtree(deletable(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    moved(files, target)


def files_back_to_trash(data_dir: Path, entry: str, person_id: str) -> None:
    """Undo `files_out_of_trash`, for someone who couldn't be put back after all."""
    files, folder = _entry_dir(data_dir, entry) / "files", person_dir(data_dir, person_id)
    if folder.exists() and not files.exists():
        moved(folder, files)


def finish_move(data_dir: Path, entry: str, person_id: str, *, in_tree: bool) -> None:
    """A move that was cut short (`moves_cut_short`), finished as the tree has it."""
    if in_tree:
        with contextlib.suppress(FileExistsError):  # they have files of their own: both stay
            take_out_of_trash(data_dir, entry, person_id)
        end_move(data_dir, entry)
    else:
        files_back_to_trash(data_dir, entry, person_id)
        end_move(data_dir, entry)


def remove_entry(data_dir: Path, entry: str) -> None:
    """A Trash entry whose person is back, taken away: its tombstone first, so they're listed no
    more even if it's stopped there. One that can't be, as a file in it is open, is left: its
    files are back already, and the 30 days see to the rest."""
    entry_dir = deletable(_entry_dir(data_dir, entry))
    with contextlib.suppress(OSError):
        (entry_dir / "tombstone.json").unlink(missing_ok=True)
    shutil.rmtree(entry_dir, ignore_errors=True)


def take_out_of_trash(data_dir: Path, entry: str, person_id: str) -> None:
    """Move the files back into people/ and remove the entry."""
    files_out_of_trash(data_dir, entry, person_id)
    remove_entry(data_dir, entry)


def read_trash_item(data_dir: Path, entry: str) -> TrashItem:
    """An entry, by its name: KeyError for a name that isn't one, anything for one damaged."""
    entry_dir = _entry_dir(data_dir, entry)
    tombstone = json.loads(read_when_free(entry_dir / "tombstone.json"))
    deleted_at = datetime.fromisoformat(tombstone["deleted_at"])
    return TrashItem(entry, tombstone, deleted_at if deleted_at.tzinfo else deleted_at.astimezone())


def trash_names(data_dir: Path) -> list[str]:
    """Every entry in the Trash with a tombstone, damaged or not."""
    root = data_dir / "trash"
    if not root.is_dir():
        return []
    return [
        path.name
        for path in root.iterdir()
        if _TRASH_ENTRY.match(path.name) and (path / "tombstone.json").exists()
    ]


def damaged_trash_item(data_dir: Path, entry: str) -> tuple[datetime, str]:
    """When someone whose tombstone can't be read went to the Trash, and their name, by what
    else there is: the entry's own name, and person.json among their files."""
    deleted_at = datetime.strptime(entry.partition("_")[0], "%Y-%m-%dT%H-%M-%S").astimezone()
    try:
        path = _entry_dir(data_dir, entry) / "files" / "person.json"
        name = json.loads(read_when_free(path))["full_name"]
    except OSError, ValueError, KeyError, TypeError:
        name = None
    return deleted_at, name if isinstance(name, str) else ""


def list_trash(data_dir: Path) -> list[TrashItem]:
    items = []
    for name in trash_names(data_dir):
        try:
            items.append(read_trash_item(data_dir, name))
        except Exception as error:
            # Damaged, however it is: left out of the list, and where it is, rather than
            # stopping the rest, or the family opening at all.
            log.warning("%s in the Trash can't be read: %r", name, error)
    return sorted(items, key=lambda item: item.deleted_at, reverse=True)


def purge_trash(data_dir: Path, *, days: int = TRASH_DAYS) -> int:
    """Delete Trash entries older than `days`; return how many went. One with a file open in
    another program stays, its tombstone too, to go at a later start."""
    cutoff = datetime.now().astimezone() - timedelta(days=days)
    gone = 0
    for item in list_trash(data_dir):
        entry_dir = _entry_dir(data_dir, item.entry)
        if item.deleted_at >= cutoff or (entry_dir / _MOVING).exists():
            continue  # one still moving may hold the files of someone who's in the tree
        try:
            deletable(entry_dir)
            if (entry_dir / "files").exists():
                shutil.rmtree(entry_dir / "files")
            shutil.rmtree(entry_dir)
        except OSError as error:
            log.warning("%s couldn't leave the Trash yet: %s", item.entry, error)
            continue
        gone += 1
    return gone
