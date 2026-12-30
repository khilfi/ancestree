"""The family as the family folder carries it: entries, one for each thing that travels.

    about                 the family's name, as the keeper gave it
    schema                the database schema the entries come from
    person/<id>           a person's properties, as a backup archive's graph.json holds them
    link/<id>             a link: its type, whose it is, and its properties
    kind/<key>            a relationship kind
    file/<path>           a file in a person's folder (people/<id>/...): its size, SHA-256, and
                          the name of its one sealed copy in the folder's files/
    setting/kinship       the family's Malay birth-order titles
    setting/places        the places put on the map by hand

What stays on each computer, and never travels: "Me", the kinship language, and the tree's
centre and colours. So does the Trash.

The keeper's computer works the entries out from its family and publishes what changed; every
other computer builds an archive from them, as a backup archive would be, and restores it.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from ancestree.exchange.backup import kept_as, write_archive
from ancestree.exchange.restore import safe_parts
from ancestree.familyfolder.models import Delete, Put
from ancestree.familyfolder.seals import RefusedError
from ancestree.storage.biography import BIOGRAPHY, MEDIA, in_utf8, pictures_in, read_story
from ancestree.storage.files import (
    atomic_write,
    files_under,
    not_the_familys,
    read_when_free,
    shared_from,
    write_json,
)

Entries = dict[str, dict[str, Any]]
# How a file here looked when its sealed copy was last named: size, time, SHA-256, name.
Named = dict[str, tuple[int, int, str, str]]


def _plain(value: object) -> str:
    """Neo4j's dates and times as ISO 8601 text, as a backup archive writes them."""
    iso_format = getattr(value, "iso_format", None)
    if callable(iso_format):
        return str(iso_format())
    raise TypeError(f"cannot carry {type(value).__name__} in the family folder")


def own_settings(data_dir: Path) -> dict[str, Any]:
    """This computer's settings, app.json, as they are: its own "Me", language and tree settings,
    which never travel, with the family's titles and places. OSError while another program has it
    to itself: read as empty, the titles and places would go out as taken away, from everyone's."""
    try:
        found = json.loads(read_when_free(data_dir / "settings" / "app.json"))
    except FileNotFoundError, ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _someones(key: str) -> bool:
    """Whether a file's entry is one of someone's own folder (people/<id>/...), and the family's:
    not one put by hand beside everyone's folders, nor one a system left in them."""
    return (
        key.startswith("file/people/")
        and key.count("/") > 2
        and not not_the_familys(PurePosixPath(key))
    )


def whole(entries: Entries) -> Entries:
    """The family as it arrived, without the half-written files, and others of nobody's, that
    an earlier version's keeper sent with it. They're never kept here (`family_entries`), and
    would seem taken out here: a change of this computer's, sent to the keeper at every round,
    that nobody made."""
    return {k: value for k, value in entries.items() if _someones(k) or not k.startswith("file/")}


def family_entries(
    graph: dict[str, Any],
    data_dir: Path,
    name: str,
    store: Callable[[bytes], str],
    named: Named,
    *,
    publishing: bool = False,
) -> Entries:
    """The keeper's family as entries. `store` keeps a file's sealed copy in the family folder,
    once, and names it; `named` remembers the names, so an unchanged file isn't read again.
    `publishing`: on the keeper's computer, every story as UTF-8, however it was saved. On a
    relative's each is as it's kept there, or one that arrived would seem changed."""
    graph = json.loads(json.dumps(graph, default=_plain))
    entries: Entries = {"about": {"name": name}, "schema": {"version": graph["schema_version"]}}
    for person in graph["people"]:
        entries[f"person/{person['id']}"] = person
    for link in graph["links"]:
        entries[f"link/{link['properties']['id']}"] = link
    for kind in graph["relationship_kinds"]:
        entries[f"kind/{kind['key']}"] = kind
    within = len(str(data_dir / "people")) - len("people")
    seen: set[str] = set()
    # A folder that can't be read stops the round, as a file that can't be does: taken as empty,
    # everyone's photos in it would be taken out. In order, so that two of a name once they're
    # plainly named keep theirs from one round to the next.
    for file in sorted(files_under(data_dir / "people"), key=lambda file: file.path):
        path = Path(file.path)
        relative = file.path[within:].replace(os.sep, "/")
        if not _someones(f"file/{relative}"):
            continue
        stat = file.stat()
        known = named.get(relative)
        if known is None or known[:2] != (stat.st_size, stat.st_mtime_ns):
            data = path.read_bytes()
            if publishing and path.name == BIOGRAPHY:
                data = in_utf8(data)  # of another size than its file, so read again each time
            known = (len(data), stat.st_mtime_ns, hashlib.sha256(data).hexdigest(), store(data))
            named[relative] = known
        seen.add(relative)
        # A paper of the family's own on a Mac, "Birth: Siti.pdf", has a name no Windows computer
        # can keep, and no computer takes in: nobody else would have the family any more.
        key = kept_as(PurePosixPath(f"file/{relative}"), entries)
        entries[key] = {"size": known[0], "sha256": known[2], "blob": known[3]}
    for relative in set(named) - seen:
        del named[relative]
    settings = own_settings(data_dir)
    kinship = settings.get("kinship") or {}
    entries["setting/kinship"] = {
        key: kinship[key] for key in ("titles", "youngest") if key in kinship
    }
    entries["setting/places"] = settings.get("places") or {}
    return entries


def lost_files(familys: Entries, here: Entries, data_dir: Path) -> list[str]:
    """Files of people in the tree that this computer lost, though nobody took them out: they'd
    go out as taken out, of everyone's. `familys`: the family as the family folder has it.

    Everything in a folder that's gone, as AncesTree only takes one away with its person; a
    photo the tree still says they have, or a picture their story still shows; with none of the
    photo left, whatever else has gone from beside it: the folder went, and was made again as
    something about them was changed. And a file that's all zeroes, as a power cut or a failing
    disk leaves one. A story gone by itself isn't told from one deleted on purpose."""
    had, has = (_pictured(entries) for entries in (familys, here))
    folders: dict[str, bool] = {}
    lost = []
    for key, was in sorted(familys.items()):
        if not _someones(key):
            continue
        pid, path = key.split("/", 3)[2:]
        then, person, now = familys.get(f"person/{pid}"), here.get(f"person/{pid}"), here.get(key)
        if person is None or now == was:
            continue
        photo = (
            bool(person.get("has_photo"))
            and then is not None
            and person.get("photo_version") == then.get("photo_version")
        )
        shown = photo and path.startswith("profile/") and not path.startswith("profile/previous/")
        if pid not in folders:
            folders[pid] = (data_dir / "people" / pid).is_dir() and not (
                photo and pid in had and pid not in has
            )
        if (
            (not folders[pid] and now is None)
            or ((shown or _in_story(data_dir, pid, path)) and (now is None or not now["size"]))
            or (now is not None and _zeroes(now) and not _zeroes(was))
        ):
            lost.append(key)
    return lost


def _pictured(entries: Entries) -> set[str]:
    """Whose photo, or an earlier one, is among these files."""
    return {
        key.split("/")[2] for key in entries if _someones(key) and key.split("/")[3] == "profile"
    }


def _in_story(data_dir: Path, pid: str, path: str) -> bool:
    """Whether it's a picture their story here shows."""
    folder, _, name = path.partition("/")
    story = read_story(data_dir, pid) if folder == MEDIA else None
    return story is not None and name in pictures_in(story)


def _zeroes(file: dict[str, Any]) -> bool:
    """Whether a file is all zeroes, by its size and SHA-256."""
    size, digest = int(file["size"]), hashlib.sha256()
    for start in range(0, size, 1 << 20):
        digest.update(bytes(min(1 << 20, size - start)))
    return size > 0 and digest.hexdigest() == file["sha256"]


def put_back(
    entries: Entries, keys: Iterable[str], fetch: Callable[[str], bytes | None], data_dir: Path
) -> int:
    """These files where they were, from their sealed copies in the family folder; how many. One
    whose copy isn't here yet waits for a later round."""
    done = 0
    for key in keys:
        parts = key.removeprefix("file/").split("/")
        data = fetch(entries[key]["blob"]) if safe_parts(parts) else None
        if data is not None:
            atomic_write(data_dir.joinpath(*parts), data)
            done += 1
    return done


def changes_between(published: Entries, now: Entries) -> list[Put | Delete]:
    """What changed since the entries last published: each new or changed one put whole,
    each one gone deleted."""
    changes: list[Put | Delete] = [
        Put(id=key, data=value) for key, value in sorted(now.items()) if published.get(key) != value
    ]
    changes += [Delete(id=key) for key in sorted(published) if key not in now]
    return changes


def build_archive(
    entries: Entries,
    fetch: Callable[[str], bytes | None],
    data_dir: Path,
    dest: Path,
    *,
    keep_trash: bool = False,
) -> Path | None:
    """A backup archive of the family the entries hold, to restore on this computer: its own
    "Me", language and tree settings kept, the family's titles and places taken; and, with
    `keep_trash`, its own Trash, which never travels. None while a file hasn't reached this
    computer yet."""
    schema = entries.get("schema", {}).get("version", 0)
    graph: dict[str, Any] = {
        "schema_version": schema,
        "people": [value for key, value in sorted(entries.items()) if key.startswith("person/")],
        "links": [value for key, value in sorted(entries.items()) if key.startswith("link/")],
        "relationship_kinds": sorted(
            (value for key, value in entries.items() if key.startswith("kind/")),
            key=lambda kind: (kind.get("sort_order", 0), kind.get("key", "")),
        ),
    }
    staging = Path(tempfile.mkdtemp(prefix="ancestree-received-", dir=dest))
    try:
        for key, value in sorted(entries.items()):
            if not key.startswith("file/"):
                continue
            parts = key.removeprefix("file/").split("/")
            if len(parts) < 2 or parts[0] != "people" or not safe_parts(parts):
                raise RefusedError(f"{key} lies outside the people's folders")
            target = staging.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            if shared_from(data_dir.joinpath(*parts), value["sha256"], target):
                continue  # here already, as it's to be
            data = fetch(value["blob"])
            if data is None:
                return None
            if hashlib.sha256(data).hexdigest() != value["sha256"]:
                raise RefusedError(f"{key} isn't the file its entry names")
            target.write_bytes(data)
        settings = own_settings(data_dir)
        kinship = {**(settings.get("kinship") or {}), **entries.get("setting/kinship", {})}
        family_settings = {"kinship": kinship, "places": entries.get("setting/places", {})}
        write_json(staging / "settings" / "app.json", settings | family_settings)
        trash = data_dir / "trash"
        if keep_trash and trash.is_dir():
            shutil.copytree(trash, staging / "trash")
        return write_archive(graph, staging, dest).path
    finally:
        shutil.rmtree(staging, ignore_errors=True)
