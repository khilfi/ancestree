"""A relative's changes as the family folder carries them: kept on top of what the keeper
publishes, counted, and sent as the whole family. Names are the fictional family's."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import tracemalloc
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from ancestree.domain.biography import Said
from ancestree.familyfolder import changes
from ancestree.familyfolder.changes import (
    UnpackError,
    arranged,
    changed_by_both,
    family_to_send,
    own_changes,
    pack,
    rebased,
    records,
    unpack,
    with_stories_apart,
)
from ancestree.familyfolder.entries import build_archive, family_entries
from ancestree.familyfolder.seals import RefusedError
from ancestree.importing.returned import with_said, without_said

HASSAN = "00000000-0000-4000-8000-000000000001"
SITI = "00000000-0000-4000-8000-000000000002"
ALI = "00000000-0000-4000-8000-000000000003"
LINK = "00000000-0000-4000-8000-0000000000a1"


def person(pid: str, name: str, **more: Any) -> dict[str, Any]:
    return {"id": pid, "full_name": name, "gender": "male", **more}


def link(source: str, target: str, lid: str = LINK) -> dict[str, Any]:
    return {
        "type": "PARENT_OF",
        "source": source,
        "target": target,
        "properties": {"id": lid, "kind": "biological"},
    }


def family(*entries: tuple[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {"about": {"name": "Keluarga Contoh"}, "schema": {"version": 9}, **dict(entries)}


RECEIVED = family(
    (f"person/{HASSAN}", person(HASSAN, "Hassan bin Ismail", birth_year=1950)),
    (f"person/{SITI}", person(SITI, "Siti binti Hassan", gender="female")),
    (f"link/{LINK}", link(HASSAN, SITI)),
)


def test_the_keepers_changes_come_in_beneath_this_computers_own() -> None:
    mine = json.loads(json.dumps(RECEIVED))
    mine[f"person/{HASSAN}"]["nickname"] = "Pak Hassan"  # changed here
    now = json.loads(json.dumps(RECEIVED))
    now[f"person/{HASSAN}"]["birth_year"] = 1951  # changed by the keeper, of the same person
    now[f"person/{SITI}"]["nickname"] = "Kak Ti"
    family_here = rebased(RECEIVED, mine, now)
    assert family_here[f"person/{HASSAN}"] == person(
        HASSAN, "Hassan bin Ismail", birth_year=1951, nickname="Pak Hassan"
    )
    assert family_here[f"person/{SITI}"]["nickname"] == "Kak Ti"


def test_someone_added_here_stays_and_someone_the_keeper_took_out_goes() -> None:
    mine = json.loads(json.dumps(RECEIVED))
    mine[f"person/{ALI}"] = person(ALI, "Ali bin Hassan")
    mine["link/l2"] = link(HASSAN, ALI, "l2")
    mine[f"person/{SITI}"]["nickname"] = "Ti"  # changed here
    mine[f"file/people/{SITI}/biography.md"] = {"size": 1, "sha256": "x", "blob": "b"}
    now = {key: value for key, value in RECEIVED.items() if SITI not in key}  # Siti taken out
    family_here = rebased(RECEIVED, mine, now)
    assert f"person/{ALI}" in family_here
    assert "link/l2" in family_here
    assert f"person/{SITI}" not in family_here  # what was changed of her goes with her
    assert f"link/{LINK}" not in family_here
    assert f"file/people/{SITI}/biography.md" not in family_here


def test_once_answered_only_what_came_after_stays_and_where_people_sit_too() -> None:
    sent = json.loads(json.dumps(RECEIVED))
    sent[f"person/{HASSAN}"]["nickname"] = "Pak Hassan"  # sent, and not taken
    sent[f"person/{HASSAN}"]["layout_x"] = 120.0  # moved here before sending
    mine = json.loads(json.dumps(sent))
    mine[f"person/{SITI}"]["occupation"] = "Teacher"  # changed after sending
    family_here = rebased(sent, mine, RECEIVED, arranged_on=RECEIVED)
    assert "nickname" not in family_here[f"person/{HASSAN}"]
    assert family_here[f"person/{HASSAN}"]["layout_x"] == 120.0
    assert family_here[f"person/{SITI}"]["occupation"] == "Teacher"


def test_a_detail_emptied_here_stays_empty_whatever_the_keeper_changes() -> None:
    received = RECEIVED | {
        f"person/{SITI}": person(SITI, "Siti binti Hassan", occupation="Teacher", nickname="Ti")
    }
    mine = received | {f"person/{SITI}": person(SITI, "Siti binti Hassan", occupation="Teacher")}
    now = received | {
        f"person/{SITI}": person(SITI, "Siti binti Hassan", occupation="Head", nickname="Ti")
    }
    assert rebased(received, mine, now)[f"person/{SITI}"] == person(
        SITI, "Siti binti Hassan", occupation="Head"
    )


def test_someone_put_back_on_the_rings_here_stays_there() -> None:
    dragged = RECEIVED | {f"person/{SITI}": person(SITI, "Siti", layout_x=10.0, layout_y=20.0)}
    here = RECEIVED | {f"person/{SITI}": person(SITI, "Siti")}
    now = dragged | {f"person/{SITI}": person(SITI, "Siti Contoh", layout_x=10.0, layout_y=20.0)}
    assert arranged(now, dragged, here)[f"person/{SITI}"] == person(SITI, "Siti Contoh")


def test_a_story_or_a_photo_changed_by_the_keeper_too_is_said() -> None:
    story = f"file/people/{SITI}/biography.md"
    photo = f"file/people/{SITI}/profile/original.png"
    earlier = f"file/people/{SITI}/profile/previous/1-original.png"

    def with_files(said: str) -> dict[str, dict[str, Any]]:
        return RECEIVED | {key: {"sha256": said} for key in (story, photo, earlier)}

    was, mine, now = with_files("as it was"), with_files("mine"), with_files("the keeper's")
    assert changed_by_both(was, was, mine, now) == {f"{SITI}:story", f"{SITI}:photo"}
    assert changed_by_both(was, was, was | {photo: mine[photo]}, was | {photo: now[photo]}) == {
        f"{SITI}:photo"
    }
    # An earlier photo is only ever added: no change to choose between.
    assert not changed_by_both(was, was, was | {earlier: mine[earlier]}, now)
    assert not changed_by_both(was, was, mine, was)  # the keeper left them alone


def test_a_file_saved_again_is_read_again_and_a_relatives_story_kept_as_it_is(
    tmp_path: Path,
) -> None:
    """An unchanged file isn't read again; one of the same size, or of the same time, is."""
    story = tmp_path / "people" / SITI / "biography.md"
    story.parent.mkdir(parents=True)
    graph = {"schema_version": 9, "people": [], "links": [], "relationship_kinds": []}
    named: dict[str, tuple[int, int, str, str]] = {}

    def sent(words: bytes, saved_at: int) -> tuple[int, str]:
        story.write_bytes(words)
        os.utime(story, ns=(saved_at, saved_at))
        entries = family_entries(graph, tmp_path, "Keluarga Contoh", lambda data: "blob", named)
        entry = entries[f"file/people/{SITI}/biography.md"]
        return entry["size"], entry["sha256"]

    for words, saved_at in (
        (b"Born in Ipoh", 1_000_000_000),
        (b"Born in Kuah", 2_000_000_000),  # as long as before
        (b"Born in Kuantan", 2_000_000_000),  # at the same moment
        ("Café".encode("cp1252"), 3_000_000_000),
    ):
        assert sent(words, saved_at) == (len(words), hashlib.sha256(words).hexdigest())


@pytest.mark.parametrize(
    "path",
    [
        f"people/{SITI}/../../../outside.txt",
        "people/../settings/app.json",
        "settings/app.json",
        "people",
    ],
)
def test_a_file_the_folder_names_outside_the_peoples_folders_is_refused(
    path: str, tmp_path: Path
) -> None:
    data = b"not a family's file"
    named = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "blob": "blob"}
    dest = tmp_path / "a" / "b" / "c"
    dest.mkdir(parents=True)
    with pytest.raises(RefusedError, match="outside the people's folders"):
        build_archive(RECEIVED | {f"file/{path}": named}, lambda _: data, tmp_path / "d", dest)
    assert [file for file in tmp_path.rglob("*") if file.is_file()] == []


def test_a_file_that_isnt_the_one_named_is_refused(tmp_path: Path) -> None:
    named = {"size": 4, "sha256": hashlib.sha256(b"hers").hexdigest(), "blob": "blob"}
    family_now = RECEIVED | {f"file/people/{SITI}/biography.md": named}
    with pytest.raises(RefusedError, match="isn't the file its entry names"):
        build_archive(family_now, lambda _: b"else", tmp_path / "data", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_only_what_the_keeper_would_take_counts_as_changed() -> None:
    here = json.loads(json.dumps(RECEIVED))
    here[f"person/{HASSAN}"] |= {"layout_x": 10.0, "layout_y": 20.0, "updated_at": "2026-10-02"}
    here[f"file/people/{HASSAN}/person.json"] = {"size": 2, "sha256": "y", "blob": "c"}
    here["setting/places"] = {"pins": [1]}
    assert own_changes(RECEIVED, here) == {}
    here[f"person/{SITI}"]["nickname"] = "Ti"
    del here[f"link/{LINK}"]
    assert own_changes(RECEIVED, here) == {
        f"link/{LINK}": None,
        f"person/{SITI}": here[f"person/{SITI}"],
    }


def test_the_family_as_a_copy_to_edit_carries_it() -> None:
    spouse = {
        "type": "SPOUSE_OF",
        "source": HASSAN,
        "target": SITI,
        "properties": {"id": "l3", "status": "married"},
    }
    people, links = records(RECEIVED | {"link/l3": spouse})
    assert people[HASSAN]["full_name"] == "Hassan bin Ismail"
    assert people[HASSAN]["birth_year"] == 1950
    assert links[LINK] == {
        "id": LINK,
        "type": "parent",
        "source": HASSAN,
        "target": SITI,
        "kind": "biological",
        "status": None,
        "order": None,
    }
    assert links["l3"]["type"] == "spouse"
    assert links["l3"]["status"] == "married"


def test_what_is_sent_unpacks_with_a_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {"family": {"people": [], "links": []}, "stories": {}}
    assert unpack(pack(sent)) == sent
    with pytest.raises(UnpackError):
        unpack("not base64!")
    with pytest.raises(UnpackError):
        unpack(base64.b64encode(gzip.compress(b"[1, 2]")).decode())
    monkeypatch.setattr(changes, "MOST_SENT", 100)
    with pytest.raises(UnpackError):
        unpack(pack({"long": "x" * 1000}))


def test_a_small_sending_never_fills_the_memory() -> None:
    """95 KB as they're sent, these took 400 MB to read; as many as were let through, 6 GB."""
    tracemalloc.start()
    try:
        with pytest.raises(UnpackError, match="too big"):
            unpack(pack({"family": {"people": [{}] * 5_000_000, "links": []}}))
        assert tracemalloc.get_traced_memory()[1] < 150_000_000
    finally:
        tracemalloc.stop()


def _png(colour: str) -> bytes:
    data = BytesIO()
    Image.new("RGB", (40, 30), colour).save(data, format="PNG")
    return data.getvalue()


def test_only_a_changed_storys_pictures_and_a_changed_photo_are_sent(tmp_path: Path) -> None:
    for pid, words in ((HASSAN, "Hassan's story"), (SITI, "Siti's story")):
        folder = tmp_path / "people" / pid
        (folder / "media").mkdir(parents=True)
        (folder / "biography.md").write_text(
            f"# {words}\n\n![A day out](media/day-out.webp)\n", encoding="utf-8"
        )
        (folder / "media" / "day-out.webp").write_bytes(b"RIFF a made-up picture")
    profile = tmp_path / "people" / SITI / "profile"
    profile.mkdir()
    (profile / "original.png").write_bytes(_png("green"))
    (profile / "crop.json").write_text(
        json.dumps({"x": 0, "y": 0, "width": 100, "height": 100}), encoding="utf-8"
    )

    def story(pid: str, sha: str) -> dict[str, Any]:
        return {"size": 1, "sha256": sha, "blob": sha}

    received = RECEIVED | {
        f"file/people/{HASSAN}/biography.md": story(HASSAN, "a"),
        f"file/people/{SITI}/biography.md": story(SITI, "b"),
        f"file/people/{SITI}/profile/original.png": story(SITI, "c"),
    }
    here = json.loads(json.dumps(received))
    here[f"file/people/{SITI}/biography.md"] = story(SITI, "b2")  # her story changed here
    here[f"file/people/{SITI}/profile/original.png"] = story(SITI, "c2")  # and her photo
    here[f"person/{SITI}"] |= {"has_photo": True, "photo_version": 2}
    sent = family_to_send(here, received, tmp_path)

    assert {person["id"] for person in sent["family"]["people"]} == {HASSAN, SITI}
    assert [item["id"] for item in sent["family"]["links"]] == [LINK]
    assert set(sent["stories"]) == {HASSAN, SITI}  # every story
    assert sent["stories"][SITI]["story"].startswith("# Siti's story")
    assert list(sent["files"]) == [f"/api/persons/{SITI}/media/day-out.webp"]  # hers alone
    assert list(sent["photos"]) == [SITI]
    assert sent["photos"][SITI]["display"].startswith("data:image/webp;base64,")
    assert sent["photos"][SITI]["crop"] == {"x": 0, "y": 0, "width": 100, "height": 100}
    assert sent["addresses"] is True  # its places whole, so none is read as taken away


IPOH = {"residence_town": "Ipoh", "residence_state": "Perak", "residence_country": "Malaysia"}
KUANTAN = {"residence_town": "Kuantan", "residence_state": "Pahang"}


STORY = f"file/people/{HASSAN}/biography.md"


def test_a_date_or_a_place_travels_whole() -> None:
    """Never part by part (#3): the keeper's February and this computer's 31st made a
    31 February nobody entered; the keeper's Kuantan and this computer's pin, a Kuantan with
    Ipoh's pin."""
    was = json.loads(json.dumps(RECEIVED))
    was[f"person/{HASSAN}"] |= {"birth_month": 1, "birth_day": 15, **IPOH}
    was[f"person/{SITI}"] |= {"birth_qualifier": "between", "birth_year": 1950}
    was[f"person/{SITI}"]["birth_year_to"] = 1955
    mine = json.loads(json.dumps(was))
    mine[f"person/{HASSAN}"] |= {"birth_day": 31, "residence_lat": 4.5975}
    mine[f"person/{HASSAN}"] |= {"residence_lon": 101.0901, "residence_exact": "hand"}  # by hand
    mine[f"person/{SITI}"]["birth_year_to"] = 1958
    now = json.loads(json.dumps(was))
    now[f"person/{HASSAN}"] |= {"birth_month": 2, **KUANTAN}  # the keeper's, meanwhile
    now[f"person/{HASSAN}"]["nickname"] = "Pak Hassan"
    now[f"person/{SITI}"] |= {"birth_year": 1960, "birth_year_to": 1965}

    family_here = rebased(was, mine, now)

    hassan = family_here[f"person/{HASSAN}"]
    assert (hassan["birth_year"], hassan["birth_month"], hassan["birth_day"]) == (1950, 1, 31)
    assert (hassan["residence_town"], hassan["residence_exact"]) == ("Ipoh", "hand")
    assert hassan["nickname"] == "Pak Hassan"  # the keeper's, of a detail not changed here
    siti = family_here[f"person/{SITI}"]
    assert (siti["birth_year"], siti["birth_year_to"]) == (1950, 1958)


def test_each_person_taken_in_is_checked_and_one_that_wont_read_is_the_keepers() -> None:
    """A date broken here already, as #3 could break one before 0.8.7: the keeper's person is
    taken instead, and said."""
    from ancestree.familyfolder.changes import checked

    mine = json.loads(json.dumps(RECEIVED))
    mine[f"person/{HASSAN}"] |= {"birth_month": 2, "birth_day": 31}
    now = json.loads(json.dumps(RECEIVED))
    now[f"person/{HASSAN}"]["nickname"] = "Pak Hassan"

    family_here, said = checked(rebased(RECEIVED, mine, now), now)

    assert family_here[f"person/{HASSAN}"] == now[f"person/{HASSAN}"]
    [sentence] = said
    assert "Hassan bin Ismail" in sentence
    assert "February 1950 has no day 31" in sentence


def test_a_link_made_here_the_keepers_family_refuses_stays_out_and_is_said() -> None:
    """The keeper made Siti Ali's mother while this computer made Ali Siti's father: both
    coming in would be a loop of parents."""
    from ancestree.familyfolder.changes import checked

    was = json.loads(json.dumps(RECEIVED))
    was[f"person/{ALI}"] = person(ALI, "Ali bin Hassan")
    mine = json.loads(json.dumps(was))
    mine["link/l-here"] = link(ALI, SITI, "l-here")
    now = json.loads(json.dumps(was))
    now["link/l-keeper"] = link(SITI, ALI, "l-keeper")

    family_here, said = checked(rebased(was, mine, now), now)

    assert "link/l-keeper" in family_here
    assert "link/l-here" not in family_here
    [sentence] = said
    assert "Ali bin Hassan" in sentence
    assert "Siti binti Hassan" in sentence


def test_a_link_made_here_of_a_kind_the_keeper_took_out_stays_out_and_is_said() -> None:
    """Unused in the keeper's family, a kind can be taken out of it. A link of it made here
    meanwhile stopped every round of this computer's: no restore takes one."""
    from ancestree.familyfolder.changes import checked

    was = json.loads(json.dumps(RECEIVED))
    was[f"person/{ALI}"] = person(ALI, "Ali bin Hassan")
    was["kind/milk"] = {"key": "milk", "label": "Milk"}
    mine = json.loads(json.dumps(was))
    mine["link/l-here"] = link(ALI, SITI, "l-here")
    mine["link/l-here"]["properties"]["kind"] = "milk"
    mine[f"link/{LINK}"]["properties"]["kind"] = "milk"  # the keeper's, of that kind here
    now = json.loads(json.dumps(was))
    del now["kind/milk"]
    now[f"person/{HASSAN}"]["nickname"] = "Pak Hassan"

    family_here, said = checked(rebased(was, mine, now), now)

    assert "link/l-here" not in family_here
    assert family_here[f"link/{LINK}"] == now[f"link/{LINK}"]
    assert len(said) == 2
    assert any("Ali bin Hassan was to Siti binti Hassan" in sentence for sentence in said)


def test_what_explains_a_folder_is_the_keepers_once_nothing_is_changed_here() -> None:
    """Changed on this computer once, a person.json stayed as it was then for good, whatever
    the keeper changed about them since."""

    def explains(sha: str) -> dict[str, Any]:
        return {"size": 1, "sha256": sha, "blob": sha}

    hassan, siti = (f"file/people/{pid}/person.json" for pid in (HASSAN, SITI))
    was = RECEIVED | {hassan: explains("a"), siti: explains("b")}
    mine = json.loads(json.dumps(was)) | {hassan: explains("a-here"), siti: explains("b-here")}
    mine[f"person/{SITI}"]["nickname"] = "Mak Siti"  # hers is changed here still
    now = json.loads(json.dumps(was)) | {hassan: explains("a-now"), siti: explains("b-now")}
    now[f"person/{HASSAN}"]["nickname"] = "Pak Hassan"

    family_here = rebased(was, mine, now)

    assert family_here[hassan] == now[hassan]
    assert family_here[siti] == mine[siti]


def test_a_picture_made_from_the_same_photo_is_no_change_to_send() -> None:
    """Damaged here, or made again here by another version, it was sent to the keeper as a new
    photo, smaller than the one the family has."""
    profile = f"file/people/{SITI}/profile"
    received = RECEIVED | {
        f"{profile}/{name}": {"size": 1, "sha256": "a", "blob": "a"}
        for name in ("original.jpg", "crop.json", "display.webp", "avatar-128.webp")
    }
    other = {"size": 1, "sha256": "b", "blob": "b"}
    here = received | {f"{profile}/{name}": other for name in ("display.webp", "avatar-128.webp")}
    assert own_changes(received, here) == {}
    assert rebased(received, here, received) == received
    for changed in ("original.jpg", "crop.json"):  # a new photo, or another crop of it
        new = here | {f"{profile}/{changed}": other}
        assert f"{profile}/display.webp" in own_changes(received, new)


FIRST, BETTER, OURS = "The story, first.", "Told better by the keeper.", "Told by a cousin."
WORDS = "I remember him."


@pytest.mark.parametrize(
    ("was", "mine", "now", "wanted", "story_is_ours"),
    [
        ((FIRST, []), (FIRST, [WORDS]), (BETTER, []), (BETTER, [WORDS]), False),
        # What was sent, once answered: the story turned down, and words written after it.
        ((OURS, []), (OURS, [WORDS]), (FIRST, []), (FIRST, [WORDS]), False),
        ((FIRST, []), (OURS, [WORDS]), (BETTER, ["He was tall."]), (OURS, 2), True),
        ((FIRST, [WORDS]), (FIRST, []), (BETTER, [WORDS]), (BETTER, []), False),  # taken back
        ((FIRST, [WORDS]), (OURS, [WORDS]), (FIRST, []), (OURS, []), True),  # by the keeper
        ((FIRST, []), (FIRST, [WORDS]), None, ("", [WORDS]), False),
    ],
)
def test_what_people_say_never_keeps_the_keepers_story_out(
    was: Any, mine: Any, now: Any, wanted: Any, story_is_ours: bool
) -> None:
    """A story's file holds both. Whole, words waiting for the keeper kept their next story
    out, and sent back the one before it as if it had been changed here; and words written
    after a story brought it again once it was turned down."""
    blobs: dict[str, bytes] = {}

    def store(data: bytes) -> str:
        name = hashlib.sha256(data).hexdigest()
        blobs[name] = data
        return name

    def family(told: tuple[str, list[str]] | None) -> dict[str, Any]:
        if told is None:
            return RECEIVED
        story, said = told
        ids = {WORDS: "0000000a", "He was tall.": "0000000b"}
        text = with_said(story, [Said(id=ids[words], text=words, writer="Ali") for words in said])
        name = store(text.encode())
        return RECEIVED | {STORY: {"size": len(text), "sha256": name, "blob": name}}

    then, here, theirs = family(was), family(mine), family(now)
    merged, untouched = with_stories_apart(
        rebased(then, here, theirs), then, here, theirs, blobs.get, store
    )

    story, said = without_said(blobs[merged[STORY]["blob"]].decode())
    assert story.strip() == wanted[0]
    assert (len(said) if wanted[1] == 2 else [each.text for each in said]) == wanted[1]
    assert (f"{HASSAN}:story" not in untouched) == story_is_ours


def test_a_photo_put_and_removed_again_is_no_change() -> None:
    """The keeper was shown a computer's changes with nothing in them; and a photo of theirs,
    put meanwhile, came in as none."""
    mine = json.loads(json.dumps(RECEIVED))
    mine[f"person/{HASSAN}"] |= {"has_photo": False, "photo_version": 2}
    earlier = f"file/people/{HASSAN}/profile/previous/2026-12-30-original.png"
    mine[earlier] = {"size": 1, "sha256": "a", "blob": "a"}  # kept here, as removed ones are
    now = json.loads(json.dumps(RECEIVED))
    now[f"person/{HASSAN}"] |= {"has_photo": True, "photo_version": 1}

    assert own_changes(RECEIVED, mine) == {}
    assert rebased(RECEIVED, mine, now)[f"person/{HASSAN}"] == now[f"person/{HASSAN}"]
    assert earlier in rebased(RECEIVED, mine, now)
    assert changed_by_both(RECEIVED, RECEIVED, mine, now) == set()

    removed = json.loads(json.dumps(now)) | {f"person/{HASSAN}": mine[f"person/{HASSAN}"]}
    assert list(own_changes(now, removed)) == [f"person/{HASSAN}"]  # the keeper's, removed here
