"""Numbers and words the pages and the engine each write down, held together: changed in one
place alone, this fails and names the other. The pages' types already come from the engine's own;
these are what no type says: how long a box may be, how big a photo, how many days."""

import re
from collections.abc import Iterable

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from ancestree.config import REPO_ROOT
from ancestree.desktop import families, removing
from ancestree.domain.biography import SaidWords, Source
from ancestree.domain.exports import ExportRequest
from ancestree.domain.familyfolder import Name, Note
from ancestree.domain.kinship import KinshipSettings
from ancestree.domain.relationship import GenderedLabel
from ancestree.domain.requests import KindInput, PersonInput
from ancestree.exchange.copies import MARKER
from ancestree.familyfolder.computers import MAY_SEND
from ancestree.media.photos import MAX_UPLOAD_BYTES
from ancestree.ownneo4j.runtime import NEO4J_VERSION
from ancestree.places.names import STATES, country_named
from ancestree.services import elsewhere, places
from ancestree.storage.files import TRASH_DAYS

PAGES = REPO_ROOT / "frontend" / "src"
MB = 1024 * 1024


def limits(schema: dict[str, object], *names: str) -> set[object]:
    """Every value of these limits anywhere in a shape: `maxLength`, say."""
    found = {value for name, value in schema.items() if name in names}
    for value in schema.values():
        for part in value if isinstance(value, list) else [value]:
            if isinstance(part, dict):
                found |= limits(part, *names)
    return found


def of(shape: type[BaseModel], field: str, name: str = "maxLength") -> object:
    """One field's limit, as the engine checks it."""
    (limit,) = limits(shape.model_json_schema()["properties"][field], name)
    return limit


def of_words(shape: object) -> object:
    (limit,) = limits(TypeAdapter(shape).json_schema(), "maxLength")
    return limit


def written(path: str, pattern: str) -> set[int]:
    """Every number the pattern's group finds in the pages' file."""
    found = re.findall(pattern, (PAGES / path).read_text(encoding="utf-8"))
    return {int(number.replace("_", "").replace(",", "")) for number in found}


BOX = r"maxLength=\{([\d_]+)\}"

SAID: Iterable[tuple[str, str, object]] = [
    # A photo or a picture too big is refused before it's sent.
    ("features/person/PhotoDialog.tsx", r"(\d+) \* 1024 \* 1024", MAX_UPLOAD_BYTES // MB),
    ("features/person/PhotoDialog.tsx", r"(\d+) MB", MAX_UPLOAD_BYTES // MB),
    ("features/biography/StoryEditor.tsx", r"(\d+) \* 1024 \* 1024", MAX_UPLOAD_BYTES // MB),
    ("features/biography/StoryEditor.tsx", r"(\d+) MB", MAX_UPLOAD_BYTES // MB),
    # Boxes that take no more than the engine does, or it's refused once written.
    ("features/person/personSchema.ts", r"\.max\((\d+)", of(PersonInput, "notes")),
    ("features/person/personSchema.ts", r"under ([\d,]+) characters", of(PersonInput, "notes")),
    ("features/biography/WhatPeopleSay.tsx", BOX, of(SaidWords, "text")),
    ("features/biography/SourcesList.tsx", BOX, of_words(Source)),
    ("features/export/CopyDialog.tsx", BOX, of(ExportRequest, "title")),
    (
        "features/export/CopyDialog.tsx",
        r"SHORTEST_PASSWORD = (\d+)",
        of(ExportRequest, "password", "minLength"),
    ),
    (
        "features/settings/ElsewherePanel.tsx",
        r"SHORTEST_PASSWORD = (\d+)",
        elsewhere.SHORTEST_PASSWORD,
    ),
    ("features/settings/FamilyFolderSection.tsx", BOX, of_words(Name)),
    ("features/settings/FolderReview.tsx", BOX, of_words(Note)),
    ("features/settings/KindDialog.tsx", r"\.max\((\d+)", of(KindInput, "label")),
    ("features/settings/KindDialog.tsx", r"\.max\((\d+)", of(GenderedLabel, "neutral")),
    ("features/settings/KinshipSection.tsx", BOX, of(KinshipSettings, "youngest")),
    (
        "features/settings/KinshipSection.tsx",
        r"MOST_PLACES = (\d+)",
        of(KinshipSettings, "titles", "maxItems"),
    ),
    # How big a town is named from a state's zoom, on the drawn map as in the engine's answer.
    ("features/map/labels.ts", r"BIG_TOWN = ([\d_]+)", places.BIG),
    # What someone's told as they delete someone, or a family.
    ("features/person/PersonPanel.tsx", r"Trash for (\d+) days", TRASH_DAYS),
    ("features/person/MergeDialog.tsx", r"the other for (\d+) days", TRASH_DAYS),
    (
        "features/settings/FamiliesSection.tsx",
        r"\+ (\d+) \* 86_400_000",
        families.KEEP_REMOVED.days,
    ),
    ("features/settings/FamiliesSection.tsx", r"for (\d+) days", families.KEEP_REMOVED.days),
]


@pytest.mark.parametrize(("path", "pattern", "engines"), SAID)
def test_the_pages_say_the_engines_number(path: str, pattern: str, engines: object) -> None:
    assert written(path, pattern) == {engines}


def test_the_person_form_lists_the_states_the_engine_knows() -> None:
    form = (PAGES / "lib" / "people.ts").read_text(encoding="utf-8")
    listed = form.split("MALAYSIAN_STATES = [", 1)[1].split("]", 1)[0]
    assert re.findall(r'"([^"]+)"', listed) == list(STATES)


def test_a_copys_page_has_the_place_its_family_goes_in() -> None:
    pages = REPO_ROOT / "frontend"
    for path in ("viewer.html", "vite.config.ts"):
        assert (pages / path).read_text(encoding="utf-8").count(MARKER) == 1, path


def test_every_refusal_the_pages_act_on_is_one_the_engine_gives() -> None:
    """A code renamed in the engine alone: the page would show its words, and never ask what it
    asks then, such as a locked backup's password."""
    engine = "".join(
        path.read_text(encoding="utf-8")
        for folder in (REPO_ROOT / "backend" / "src", REPO_ROOT / "desktop" / "engine")
        for path in folder.rglob("*.py")
        if not path.name.startswith("test_")
    )
    acted_on = {
        code
        for path in [*PAGES.rglob("*.ts"), *PAGES.rglob("*.tsx")]
        if ".test." not in path.name
        for code in re.findall(r'\bcode === "([a-z_]+)"', path.read_text(encoding="utf-8"))
    }
    assert len(acted_on) > 5
    # The pages' own word for an engine that says nothing.
    assert {code for code in acted_on if f'"{code}"' not in engine} == {"not_answering"}


def test_the_uninstaller_counts_the_days_its_warning_says() -> None:
    """The engine writes the words, and Windows' uninstaller counts, in seconds."""
    hooks = REPO_ROOT / "desktop" / "src-tauri" / "windows" / "hooks.nsh"
    counted = re.findall(r"Int64Op \$R4 > (\d+)", hooks.read_text(encoding="ascii"))
    assert counted == [str(int(removing.RECENT.total_seconds()))]
    for several in (False, True):
        assert f"the last {removing.RECENT.days} days." in removing.not_copied("Ours", several)


def test_the_pages_and_the_engine_agree_who_sends_changes() -> None:
    """The pages offer Edit by it, and the engine refuses by it."""
    page = (PAGES / "api" / "familyFolder.ts").read_text(encoding="utf-8")
    listed = page.split("const SENDS = new Set([", 1)[1].split("]", 1)[0]
    assert set(re.findall(r'"(\w+)"', listed)) == MAY_SEND  # a viewer sends words alone


def test_the_tests_run_on_the_neo4j_the_app_has() -> None:
    image = f"neo4j:{NEO4J_VERSION}-community"
    for path in ("docker-compose.yml", "backend/tests/integration/conftest.py"):
        text = (REPO_ROOT / path).read_text(encoding="utf-8")
        assert re.findall(r"neo4j:\d[\w.]*-community", text) == [image], path


def test_a_text_too_long_is_refused_in_the_words_the_pages_know() -> None:
    """Pydantic's own sentence, which the pages say more plainly, and which a newer Pydantic may
    word another way: people would then read it as it is."""
    page = (PAGES / "api" / "errors.ts").read_text(encoding="utf-8")
    (known,) = re.findall(r"message\.match\(/(\^String .+?)/\)", page)
    with pytest.raises(ValidationError) as refused:
        TypeAdapter(Name).validate_python("a" * 1000)
    assert re.match(known, refused.value.errors()[0]["msg"])


def test_the_countries_without_states_go_by_the_names_the_engine_gives_them() -> None:
    page = (PAGES / "features" / "map" / "levels.ts").read_text(encoding="utf-8")
    listed = page.split("const STATELESS = new Set([", 1)[1].split("]", 1)[0]
    names = re.findall(r'"([^"]+)"', listed)
    assert names
    assert [country_named(name) for name in names] == names
