"""A relative's changes, as the family folder carries them.

A relative's computer changes the family as the keeper's does, in its own database. What it
changed is kept as the difference between its family and the family it last received, so
whatever the keeper publishes next can come in beneath it: `rebased`, detail by detail for
people, a date or a place always whole, and a story apart from what people say about
them (`with_stories_apart`). Before it's taken in, `checked` checks everyone and every link
this computer changed, as a restore would. Once the keeper has answered, what was answered
goes, and only what came after stays.

What it sends the keeper is its whole family (exchange/records.py, exchange/returned.py):
everyone, every link and every life story; and, where they differ from the family as received,
a story's pictures and the photo, made again here. The keeper's computer compares it with the
family as the record had it when the change was made, and with the tree now, as changes from a
copy to edit were compared: the keeper's review decides.
"""

from __future__ import annotations

import base64
import binascii
import gzip
import hashlib
import json
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ancestree.domain.biography import Said
from ancestree.domain.links import Link, Rules
from ancestree.domain.relationship import BIOLOGICAL
from ancestree.exchange.records import in_link_order, link_record, person_record
from ancestree.familyfolder.entries import Entries
from ancestree.importing.returned import with_said, without_said
from ancestree.media.photos import EXTENSIONS, PhotoError, process_picture
from ancestree.repo.mapping import unreadable, whole_of
from ancestree.services.biography import told as told_story
from ancestree.storage import biography as stories
from ancestree.storage import files

# What a computer sends, unpacked: a family with a few hundred photos made small (each at most
# 1600 pixels), and its life stories.
MOST_SENT = 256 * 1024 * 1024
# And the records and lists in it: each person and link is one, and a story two. Read, one takes
# some twenty times the room it had, so a small sending of nothing else could fill the memory.
MOST_RECORDS = 500_000
_WEBP = "data:image/webp;base64,"
# Where someone sits on this computer's tree, and when their record was last written here:
# this computer's own, never a change to send. So are person.json, which only explains a
# person's folder to someone reading it without the app, and journal.json, which only the
# keeper's computer writes.
HERE_ONLY = frozenset({"layout_x", "layout_y", "updated_at"})
PLACED = ("layout_x", "layout_y")  # where someone was dragged to on this computer's tree
_EXPLAINS = ("/person.json", "/journal.json")
_PHOTO = frozenset({"has_photo", "photo_version"})  # a person's own word of their photo


def _people(entries: Entries) -> set[str]:
    return {key.removeprefix("person/") for key in entries if key.startswith("person/")}


def rebased(
    was: Entries, mine: Entries, now: Entries, *, arranged_on: Entries | None = None
) -> Entries:
    """The family as received `now`, with this computer's own changes since `was` on top.

    A person's details come in one by one, so whatever else the keeper changed about them
    stays, a date or a place whole, never part by part; a link, a file or a setting
    comes whole. A person the keeper took out goes, with
    what was changed about them. A link left joining someone no longer here goes too, as does
    a file of theirs. Where people sit on this computer's tree stays as arranged here since
    `arranged_on`, when that's another family than `was` (the one last received)."""
    family = _rebased(was, mine, now)
    if arranged_on is not None:
        for key, value in family.items():
            then, here = arranged_on.get(key), mine.get(key)
            if not key.startswith("person/") or then is None or here is None:
                continue
            moved = {
                name: here[name] for name in HERE_ONLY & here.keys() if then.get(name) != here[name]
            }
            if moved:
                family[key] = {**value, **moved}
    return family


def arranged(now: Entries, was: Entries, mine: Entries) -> Entries:
    """The family as received `now`, with people where this computer's tree has them, for
    those moved here since the family last arrived (`was`): on a computer that sends no
    changes, its own arrangement stays (0.3.1). Everyone else sits where the keeper put them,
    as the keeper moves them."""
    family = dict(now)
    for key, value in now.items():
        then, here = was.get(key), mine.get(key)
        if not key.startswith("person/") or then is None or here is None:
            continue
        moved = [name for name in PLACED if then.get(name) != here.get(name)]
        if not moved:
            continue
        person = dict(value)
        for name in moved:
            if name in here:
                person[name] = here[name]
            else:
                person.pop(name, None)  # put back on the rings here
        family[key] = person
    return family


def _same_photo(key: str, was: Entries, mine: Entries) -> bool:
    """Whether this is a photo's original, kept a little differently here of the very photo
    that arrived. Each arrival cleans what a camera wrote out of the originals once more
    (storage/files.py), and a version that cleans more than the keeper's makes other bytes of
    the same photo. Someone changing a photo changes its picture or its crop too, and an
    earlier photo is only ever added. Or a picture made from it, damaged here or made again
    (services/photos.py), beside the same photo and crop."""
    if not key.startswith("file/people/") or key not in was or key not in mine:
        return False
    folder, _, name = key.rpartition("/")
    if folder.endswith("/profile/previous"):
        return "-original." in name
    if not folder.endswith("/profile"):
        return False
    if name.startswith("original."):
        same = ["display.webp", "crop.json"]
    elif name.endswith(".webp"):
        same = [*(f"original.{kind}" for kind in EXTENSIONS), "crop.json"]
    else:
        return False
    then, here = (entries.get(f"person/{key.split('/')[2]}") or {} for entries in (was, mine))
    return all(then.get(word) == here.get(word) for word in _PHOTO) and all(
        was.get(f"{folder}/{part}") == mine.get(f"{folder}/{part}") for part in same
    )


def _no_photo_still(then: dict[str, Any], now: dict[str, Any]) -> bool:
    """Whether they had no photo then and have none now: one put and removed in between leaves
    another version, which alone was sent as a change with nothing in it to review."""
    return not then.get("has_photo") and not now.get("has_photo")


def _rebased(was: Entries, mine: Entries, now: Entries) -> Entries:
    family = dict(now)
    for key in was.keys() | mine.keys():
        before, after = was.get(key), mine.get(key)
        if before == after or _same_photo(key, was, mine):
            continue
        if after is None:
            family.pop(key, None)
        elif before is None or not key.startswith("person/"):
            family[key] = after
        elif key in family:
            theirs = dict(family[key])
            # A date's or a place's parts all come from here, or all from the keeper: never
            # the keeper's month with this computer's day.
            changed = {
                whole_of(name)
                for name in before.keys() | after.keys()
                if before.get(name) != after.get(name)
            }
            if _no_photo_still(before, after) and theirs.get("has_photo"):
                changed -= _PHOTO  # put here and removed again: the keeper's since stays
            for name in before.keys() | after.keys() | theirs.keys():
                if whole_of(name) not in changed:
                    continue
                if name in after:
                    theirs[name] = after[name]
                else:
                    theirs.pop(name, None)
            family[key] = theirs
    # What explains someone's folder is the keeper's again once nothing of theirs is changed
    # here any more: kept as last written here, it told of them as they were, for good.
    ours = _changed_here(family, now)
    for key, value in now.items():
        if key.endswith(_EXPLAINS) and key in family and key.split("/")[2] not in ours:
            family[key] = value
    here = _people(family)

    def stranded(key: str, value: dict[str, Any]) -> bool:
        if key.startswith("link/"):
            return not {value.get("source"), value.get("target")} <= here
        return key.startswith("file/people/") and key.split("/")[2] not in here

    return {key: value for key, value in family.items() if not stranded(key, value)}


def with_stories_apart(
    family: Entries,
    was: Entries,
    mine: Entries,
    now: Entries,
    fetch: Callable[[str], bytes | None],
    store: Callable[[bytes], str],
) -> tuple[Entries, set[str]]:
    """The family as `rebased` made it, with each life story's file that both sides changed
    since `was` put together from both: the story itself comes whole, as a date does, from here
    if it was changed here; and what people say about them piece by piece. A file is all
    of it: whole, someone's words kept the keeper's next story out until they were answered,
    and sent back the one before it, or one the keeper had turned down, as if changed here.
    Also whose story itself wasn't changed here ("<id>:story"): never changed by both."""
    family, untouched = dict(family), set[str]()

    def pieces(value: dict[str, Any] | None) -> tuple[str, list[Said]] | None:
        if value is None:
            return "", []
        data = fetch(str(value.get("blob")))
        return None if data is None else without_said(stories.story_text(data))

    for key in sorted(was.keys() | mine.keys()):
        if not key.startswith("file/people/") or not key.endswith(f"/{stories.BIOGRAPHY}"):
            continue
        then, here, theirs = was.get(key), mine.get(key), now.get(key)
        pid = key.split("/")[2]
        if here in (then, theirs) or then == theirs or f"person/{pid}" not in family:
            continue
        before, ours, keepers = pieces(then), pieces(here), pieces(theirs)
        if before is None or ours is None or keepers is None:
            continue  # not to be read here now: whole, from here, as anything else
        if ours[0] == before[0]:
            untouched.add(f"{pid}:story")
        said_then, said_here = ({each.id: each for each in said} for _, said in (before, ours))
        changed = {
            each
            for each in said_then.keys() | said_here.keys()
            if said_then.get(each) != said_here.get(each)
        }
        if f"{pid}:story" in untouched and not changed:
            family.pop(key, None)  # laid out otherwise, and no more
            if theirs is not None:
                family[key] = theirs
            continue
        said = [said_here.get(each.id) if each.id in changed else each for each in keepers[1]]
        kept = {each.id for each in keepers[1]}
        said += [each for each in ours[1] if each.id in changed and each.id not in kept]
        text = with_said(
            (keepers if f"{pid}:story" in untouched else ours)[0],
            [each for each in said if each is not None],
        )
        if not text.strip():
            family.pop(key, None)
            continue
        data = text.encode("utf-8")
        family[key] = {
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "blob": store(data),
        }
    return family, untouched


def _changed_here(family: Entries, now: Entries) -> set[str]:
    """Everyone this computer has otherwise than the keeper, or linked otherwise."""

    def told(value: dict[str, Any] | None) -> dict[str, Any]:
        return {name: part for name, part in (value or {}).items() if name not in HERE_ONLY}

    changed = set[str]()
    for key in family.keys() | now.keys():
        ours, theirs = family.get(key), now.get(key)
        if ours == theirs:
            continue
        if key.startswith("person/") and told(ours) != told(theirs):
            changed.add(key.removeprefix("person/"))
        elif key.startswith("link/"):
            for link in (ours or {}, theirs or {}):
                changed |= {str(link.get("source")), str(link.get("target"))}
    return changed


def checked(family: Entries, now: Entries) -> tuple[Entries, list[str]]:
    """The family as this computer will take it in, with what it changed checked first, as a
    restore checks it: `now` is the family as the keeper published it. Someone whose
    dates or places it left unreadable comes in as the keeper has them; a link it made that
    the rules refuse on the keeper's family, or of a kind no longer in it, stays out. Each is
    said, in a sentence."""
    family, said = dict(family), []
    for key, value in sorted(family.items()):
        if not key.startswith("person/") or value == now.get(key):
            continue
        problem = unreadable(value)
        if problem is None:
            continue
        name = str(value.get("full_name") or "someone")
        keepers = now.get(key)
        if keepers is not None and unreadable(keepers) is None:
            family[key] = keepers
            said.append(
                f"What this computer changed about {name} can't be read ({problem}): "
                f"{name} is as your keeper has them."
            )
            continue
        family[key] = _readable(value)
        said.append(f"{problem[:1].upper()}{problem[1:]}: it's left out on this computer.")
    names = {
        key.removeprefix("person/"): str(value.get("full_name") or "")
        for key, value in family.items()
        if key.startswith("person/")
    }
    kinds = {str(value.get("key")) for key, value in family.items() if key.startswith("kind/")}
    blood = {
        str(value.get("key"))
        for key, value in family.items()
        if key.startswith("kind/") and value.get("blood")
    }

    def as_link(value: dict[str, Any]) -> Link:
        props = value.get("properties") or {}
        return Link(
            str(props.get("id")),
            "PARENT_OF" if value.get("type") == "PARENT_OF" else "SPOUSE_OF",
            str(value.get("source")),
            str(value.get("target")),
            (props.get("kind") or BIOLOGICAL) in blood,
        )

    def kind_gone(value: dict[str, Any]) -> str | None:
        """A link of a kind the keeper took out of the family since, unused there: a restore
        takes none, so the family would never have come in here again."""
        kind = str((value.get("properties") or {}).get("kind") or BIOLOGICAL)
        if value.get("type") != "PARENT_OF" or kind in {BIOLOGICAL, *kinds}:
            return None
        parent, child = (names.get(str(value.get(end))) for end in ("source", "target"))
        return f"your keeper has taken out the kind of parent {parent} was to {child}."

    rules = Rules(names)
    links = sorted(key for key in family if key.startswith("link/"))
    for key in links:
        if family[key] == now.get(key):
            rules.take(as_link(family[key]))  # the keeper's, as published
    for key in links:
        if family[key] == now.get(key):
            continue
        refused = kind_gone(family[key]) or rules.add(as_link(family[key]))
        if refused is None:
            continue
        said.append(f"A link made on this computer stays out: {refused}")
        if key in now:
            family[key] = now[key]
            rules.take(as_link(now[key]))
        else:
            del family[key]
    return family, said


def _changed(before: Entries, after: Entries) -> set[str]:
    """What differs between two of the family's, as the keeper's review names it: a detail of
    someone in both ("<id>:nickname"), a date or a place whole, their story ("<id>:story") or
    photo ("<id>:photo"); and a link ("<id>:link")."""
    found: set[str] = set()
    for key in before.keys() | after.keys():
        then, now = before.get(key), after.get(key)
        if then == now:
            continue
        kind, _, rest = key.partition("/")
        if kind == "person" and then is not None and now is not None:
            same = HERE_ONLY | _PHOTO if _no_photo_still(then, now) else HERE_ONLY
            for name in then.keys() | now.keys():
                if name not in same and then.get(name) != now.get(name):
                    detail = "photo" if name in _PHOTO else whole_of(name)
                    found.add(f"{rest}:{detail}")
        elif kind == "link":
            found.add(f"{rest}:link")
        elif kind == "file" and rest.endswith(f"/{stories.BIOGRAPHY}"):
            found.add(f"{rest.split('/')[1]}:story")
        elif kind == "file" and rest.split("/")[2:3] == ["profile"] and "/previous/" not in rest:
            found.add(f"{rest.split('/')[1]}:photo")
    return found


def changed_by_both(was: Entries, since: Entries, mine: Entries, now: Entries) -> set[str]:
    """What this computer changed since `since` (what it last sent, once that's answered, or
    `was`), and the keeper changed too since the family last arrived (`was`), differently: laid
    over the keeper's (`rebased`), this computer's would seem made on it when it's sent, so
    it's said with it, and the keeper decides."""
    return _changed(since, mine) & _changed(since, now) & _changed(was, now) & _changed(now, mine)


def still_changed(since: Entries, mine: Entries, clashes: set[str]) -> set[str]:
    """Of `clashes`, those this computer's own changes since `since` still hold."""
    return clashes & _changed(since, mine)


def gone_with(was: Entries, mine: Entries, now: Entries) -> list[str]:
    """What this computer changed about people the keeper has since taken out, which goes with
    them (`rebased`): each said, in a sentence."""
    changed = {
        key.split("/")[2] for key in own_changes(was, mine) if key.startswith("file/people/")
    }
    changed |= {
        key.removeprefix("person/") for key in own_changes(was, mine) if key.startswith("person/")
    }
    return [
        f"Your keeper has taken out {mine[f'person/{pid}'].get('full_name') or 'someone'}, so "
        "what you changed about them has gone too. This computer backed the family up first."
        for pid in sorted(changed)
        if f"person/{pid}" in was and f"person/{pid}" in mine and f"person/{pid}" not in now
    ]


def _readable(person: dict[str, Any]) -> dict[str, Any]:
    """Someone with each date and place that can't be read left out."""
    kept = dict(person)
    for whole in ("birth_date", "death_date", "birth_place", "death_place", "residence_place"):
        parts = {name: value for name, value in kept.items() if whole_of(name) == whole}
        if parts and unreadable({"full_name": "", **parts}) is not None:
            for name in parts:
                del kept[name]
    return kept


def _sent_part(key: str, value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None or not key.startswith("person/"):
        return value
    left_out = HERE_ONLY if value.get("has_photo") else HERE_ONLY | _PHOTO
    return {name: item for name, item in value.items() if name not in left_out}


def own_changes(received: Entries, family: Entries) -> dict[str, dict[str, Any] | None]:
    """What this computer changed in the family it received: each entry it added or changed,
    as it is now; each it took out, as None. Only what it sends the keeper: not where people
    sit on its tree, nor person.json, nor a photo it no longer shows; nor the family's name,
    schema or settings, which are the keeper's."""
    keys = {
        key
        for key in received.keys() | family.keys()
        if key.startswith(("person/", "link/", "file/"))
        and not key.endswith(_EXPLAINS)
        and "/profile/previous/" not in key
    }
    return {
        key: family.get(key)
        for key in sorted(keys)
        if _sent_part(key, received.get(key)) != _sent_part(key, family.get(key))
        and not _same_photo(key, received, family)
    }


def records(entries: Entries) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """The family the entries hold, as it's sent (exchange/records.py): everyone's record and
    every link's, by id."""
    people = {
        key.removeprefix("person/"): person_record(value)
        for key, value in entries.items()
        if key.startswith("person/")
    }
    links: dict[str, dict[str, Any]] = {}
    for key, value in entries.items():
        if not key.startswith("link/"):
            continue
        props = value.get("properties") or {}
        links[str(props["id"])] = link_record(
            {
                "id": props["id"],
                "type": "parent" if value.get("type") == "PARENT_OF" else "spouse",
                "source": value["source"],
                "target": value["target"],
                "kind": props.get("kind"),
                "status": props.get("status"),
                "order": props.get("order"),
            }
        )
    return people, links


def _picture(data: bytes) -> str:
    return _WEBP + base64.b64encode(data).decode("ascii")


def family_to_send(
    family: Entries, received: Entries, data_dir: Path, clashes: set[str] | None = None
) -> dict[str, Any]:
    """This computer's family as it's sent, for the keeper's review: everyone, every link and
    every life story; and, where they differ from the family as received, the pictures in a
    story and the photo, made again here (WebP, at most 1600 pixels). `clashes`: what the
    keeper has changed too since it was changed here (`changed_by_both`), said with it while
    it's still changed here."""
    people, links = records(family)
    told: dict[str, Any] = {}
    pictures: dict[str, str] = {}
    photos: dict[str, Any] = {}
    for pid in sorted(people):
        story_key = f"file/people/{pid}/{stories.BIOGRAPHY}"
        text = stories.read_story(data_dir, pid) if story_key in family else None
        if text and text.strip():
            told[pid] = told_story(text)  # parts and all, as every version reads it
            if family.get(story_key) != received.get(story_key):
                for name in stories.pictures_in(text):
                    path = stories.picture_file(data_dir, pid, name)
                    if path is not None:
                        pictures[f"/api/persons/{pid}/media/{name}"] = _picture(path.read_bytes())
        profile = f"file/people/{pid}/profile/"

        def photo_of(entries: Entries, profile: str = profile) -> dict[str, Any]:
            return {
                key: value
                for key, value in entries.items()
                if key.startswith(profile)
                and "/previous/" not in key
                and not _same_photo(key, received, family)
            }

        if not people[pid].get("has_photo") or photo_of(family) == photo_of(received):
            continue
        original, crop = files.read_original(data_dir, pid), files.read_crop(data_dir, pid)
        if original is None or crop is None:
            continue
        try:
            display = process_picture(original)
        except PhotoError:
            continue  # unreadable here: the keeper's review says it isn't in what was sent
        photos[pid] = {"display": _picture(display), "crop": crop.model_dump()}
    return {
        "family": {"people": list(people.values()), "links": in_link_order(links.values())},
        "stories": told,
        "files": pictures,
        "photos": photos,
        "addresses": True,  # its places whole: exchange/returned.py's _Sent
        # An earlier version's keeper passes it over.
        "clashes": sorted((clashes or set()) & _changed(received, family)),
    }


def pack(family: dict[str, Any]) -> str:
    """A family to send, as a proposal holds it: JSON, gzipped, in base64."""
    text = json.dumps(family, ensure_ascii=False, separators=(",", ":"))
    return base64.b64encode(gzip.compress(text.encode("utf-8"), mtime=0)).decode("ascii")


class UnpackError(ValueError):
    """What a computer sent can't be read: it's left out of the keeper's inbox."""


def unpack(packed: str) -> dict[str, Any]:
    """A family a computer sent, unpacked with a limit: a small proposal can't make the
    keeper's computer unpack gigabytes."""
    try:
        data = base64.b64decode(packed, validate=True)
        unpacker = zlib.decompressobj(16 + zlib.MAX_WBITS)
        unpacked = unpacker.decompress(data, MOST_SENT + 1)
    except (binascii.Error, ValueError, zlib.error) as error:
        raise UnpackError("what it sent can't be unpacked") from error
    pieces = unpacked.count(b"{") + unpacked.count(b"[")  # and any in words, as good as none
    if len(unpacked) > MOST_SENT or unpacker.unconsumed_tail or pieces > MOST_RECORDS:
        raise UnpackError("what it sent is too big to bring in")
    try:
        found = json.loads(unpacked)
    except ValueError as error:
        raise UnpackError("what it sent can't be read") from error
    if not isinstance(found, dict):
        raise UnpackError("what it sent can't be read")
    return found
