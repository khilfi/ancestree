"""Importing a spreadsheet in the app."""

import csv
import io
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest

from ancestree.config import Settings
from ancestree.domain.views import TrashEntry
from ancestree.services import people as people_service
from ancestree.services.context import Context
from tests.integration.conftest import create_person, get_person, link

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

HEADER = "ID,Full name,Gender,Born,Parents,Spouses,Children"


def sheet(*rows: str) -> bytes:
    return ("\r\n".join([HEADER, *rows]) + "\r\n").encode("utf-8-sig")


async def exported(client: httpx.AsyncClient) -> list[dict[str, str]]:
    """The tree's spreadsheet export, row by row, to edit as in Excel."""
    made = await client.post("/api/exports", json={"format": "csv"})
    assert made.status_code == 201, made.text
    text = (await client.get(f"/api/exports/{made.json()['name']}")).content.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def written(rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def row_of(rows: list[dict[str, str]], name: str) -> dict[str, str]:
    return next(row for row in rows if row["Full name"] == name)


def new_row(rows: list[dict[str, str]], **cells: str) -> dict[str, str]:
    return {**dict.fromkeys(rows[0], ""), **{k.replace("_", " "): v for k, v in cells.items()}}


async def send(
    client: httpx.AsyncClient,
    path: str,
    data: bytes,
    answers: dict[str, str] | None = None,
    name: str = "cousins.csv",
    chosen: list[str] | None = None,
) -> httpx.Response:
    form = {"answers": json.dumps(answers or {})}
    if chosen is not None:
        form["chosen"] = json.dumps(chosen)
    return await client.post(path, files={"file": (name, data, "text/csv")}, data=form)


async def preview(client: httpx.AsyncClient, data: bytes, **more: Any) -> dict[str, Any]:
    response = await send(client, "/api/imports/preview", data, **more)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def run(client: httpx.AsyncClient, data: bytes, **more: Any) -> dict[str, Any]:
    response = await send(client, "/api/imports", data, **more)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def names(client: httpx.AsyncClient) -> list[str]:
    graph = (await client.get("/api/graph")).json()
    return sorted(p["full_name"] for p in graph["people"] if not p["placeholder"])


async def test_the_template_and_its_example_download_as_csv(client: httpx.AsyncClient) -> None:
    template = await client.get("/api/imports/template")
    assert template.status_code == 200
    assert template.headers["content-type"].startswith("text/csv")
    assert "ancestree-import-template.csv" in template.headers["content-disposition"]
    header = next(csv.reader(io.StringIO(template.content.decode("utf-8-sig"))))
    assert header[:3] == ["ID", "Full name", "Nickname"]
    # Every cell quoted: an Excel that splits on ";" never splits one.
    assert template.content.decode("utf-8-sig").startswith('"ID","Full name","Nickname"')

    example = await client.get("/api/imports/template", params={"example": "true"})
    assert "Hassan bin Ismail" in example.content.decode("utf-8-sig")


async def test_the_preview_writes_nothing_and_the_import_does_what_it_showed(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    hassan = await create_person(client, "Hassan bin Ismail", gender="male", birth_date="1938")
    data = sheet(
        "P1,Adam bin Hassan,Male,1965,Hassan bin Ismail,Nadia binti Omar,",
        "P2,Nadia binti Omar,Female,1968,,,",
        "P3,Irfan bin Adam,Male,1990,P1; P2,,",
    )

    shown = await preview(client, data)

    assert [p["name"] for p in shown["people"]] == [
        "Adam bin Hassan",
        "Nadia binti Omar",
        "Irfan bin Adam",
    ]
    assert (shown["links"], shown["links_to_tree"]) == (4, 1)
    assert shown["questions"] == []
    assert await names(client) == ["Hassan bin Ismail"]  # nothing written

    done = await run(client, data)

    assert (done["people"], done["links"], done["left_out"]) == (3, 4, 0)
    assert done["label"] == "Import 3 people from cousins.csv"
    assert await names(client) == [
        "Adam bin Hassan",
        "Hassan bin Ismail",
        "Irfan bin Adam",
        "Nadia binti Omar",
    ]
    detail = await get_person(client, hassan["id"])
    assert [c["full_name"] for g in detail["child_groups"] for c in g["children"]] == [
        "Adam bin Hassan"
    ]
    history = (await client.get("/api/history")).json()
    assert history["undo"]["label"] == "Import 3 people from cousins.csv"
    backups = list((settings.data_dir / "exports").glob("*.zip"))
    assert [path.name for path in backups] == [done["backup"]]  # made first


async def test_an_import_is_one_undo_step(client: httpx.AsyncClient) -> None:
    hassan = await create_person(client, "Hassan bin Ismail", gender="male")
    await run(client, sheet(",Adam bin Hassan,Male,1965,Hassan bin Ismail,,"))

    step = (await client.get("/api/history")).json()["undo"]
    undone = await client.post("/api/history/undo", params={"step": step["id"]})

    assert undone.status_code == 200, undone.text
    assert await names(client) == ["Hassan bin Ismail"]
    detail = await get_person(client, hassan["id"])
    assert detail["child_groups"] == []


async def test_a_link_the_rules_refuse_is_left_out_and_only_that_link(
    client: httpx.AsyncClient,
) -> None:
    hassan = await create_person(client, "Hassan bin Ismail", gender="male")
    for parent in ("Ismail bin Ahmad", "Fatimah binti Yusof"):
        person = await create_person(client, parent)
        await link(client, person["id"], hassan["id"], "parent")

    shown = await preview(client, sheet(",Latif bin Omar,Male,1910,,,Hassan bin Ismail"))

    assert [p["name"] for p in shown["people"]] == ["Latif bin Omar"]
    [left_out] = shown["left_out"]
    assert (left_out["row"], left_out["column"], left_out["written"]) == (
        2,
        "Children",
        "Hassan bin Ismail",
    )
    assert "already has two biological parents" in left_out["why"]
    assert shown["links"] == 0
    assert ids_of(shown, "add_link") == []  # nothing to tick that wouldn't be done


async def test_answers_decide_who_is_who(client: httpx.AsyncClient) -> None:
    hassan = await create_person(client, "Hassan bin Ismail", gender="male", birth_date="1938")
    data = sheet(",Hasan bin Ismail,Male,1938,,,", ",Adam bin Hassan,Male,1965,Hasan bin Ismail,,")

    asked = await preview(client, data)
    [question] = asked["questions"]
    assert question["id"] == "same:2"
    assert question["answer"] == "new"
    assert len(asked["people"]) == 2

    answered = await preview(client, data, answers={"same:2": f"person:{hassan['id']}"})
    assert [p["name"] for p in answered["people"]] == ["Adam bin Hassan"]
    assert (answered["matched"], answered["links_to_tree"]) == (1, 1)
    # The file has no Version, so the other spelling waits for your tick.
    [spelling] = [c for c in answered["changes"] if c["kind"] == "set"]
    assert (spelling["column"], spelling["before"], spelling["after"]) == (
        "Full name",
        "Hassan bin Ismail",
        "Hasan bin Ismail",
    )
    assert (spelling["unsure"], spelling["ticked"]) == (True, False)


async def test_take_back_moves_everyone_it_added_to_the_trash(
    client: httpx.AsyncClient,
) -> None:
    await create_person(client, "Hassan bin Ismail", gender="male")
    done = await run(
        client,
        sheet(",Adam bin Hassan,Male,1965,Hassan bin Ismail,,", ",Nadia binti Omar,Female,,,,"),
    )

    taken = await client.post(f"/api/imports/{done['id']}/take-back")

    assert taken.status_code == 200, taken.text
    assert taken.json() == {
        "moved": 2, "gone": 0, "restored": 0, "reverted": 0, "kept": 0,
        "links": 0, "stories": 0, "photos": 0, "left_out": [],
    }  # fmt: skip
    assert await names(client) == ["Hassan bin Ismail"]
    trash = (await client.get("/api/trash")).json()
    assert sorted(entry["full_name"] for entry in trash) == ["Adam bin Hassan", "Nadia binti Omar"]
    [summary] = (await client.get("/api/imports")).json()
    assert summary["people_present"] == 0
    assert summary["taken_back_at"] is not None
    again = await client.post(f"/api/imports/{done['id']}/take-back")
    assert again.status_code == 409


async def test_a_take_back_stopped_on_its_way_says_so_and_goes_on(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A story of the second person's open elsewhere: it said nothing was changed, the first in
    the Trash already."""
    await create_person(client, "Hassan bin Ismail", gender="male")
    done = await run(client, sheet(",Adam bin Hassan,Male,,,,", ",Nadia binti Omar,Female,,,,"))
    path = f"/api/imports/{done['id']}/take-back"
    moves: list[str] = []
    delete = people_service.delete_person

    async def second_open(ctx: Context, person_id: UUID) -> TrashEntry:
        moves.append(str(person_id))
        if len(moves) in (1, 3):
            raise people_service.in_use("Nadia binti Omar")
        return await delete(ctx, person_id)

    with monkeypatch.context() as patched:
        patched.setattr(people_service, "delete_person", second_open)
        nothing = await client.post(path)
        assert (nothing.status_code, len(await names(client))) == (409, 3)
        assert "nothing was changed" in nothing.json()["detail"]["message"]
        assert (await client.get("/api/history")).json()["undo"]  # and it can be undone still

        partly = await client.post(path)
    assert partly.status_code == 409
    assert partly.json()["detail"]["code"] == "partly_taken_back"
    assert "nothing was changed" not in partly.json()["detail"]["message"]
    assert len(await names(client)) == 2
    assert not (await client.get("/api/history")).json()["undo"]

    assert (await client.post(path)).json()["moved"] == 1  # the rest
    assert await names(client) == ["Hassan bin Ismail"]
    [summary] = (await client.get("/api/imports")).json()
    assert summary["taken_back_at"] is not None


async def test_an_import_is_kept_with_its_report(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    done = await run(client, sheet(",Adam bin Hassan,x,31/2/1965,,,", ",,Male,,,,"))

    [summary] = (await client.get("/api/imports")).json()
    assert summary["id"] == done["id"]
    assert summary["file_name"] == "cousins.csv"
    assert (summary["people"], summary["people_present"]) == (1, 1)
    assert [(i["row"], i["column"]) for i in summary["left_out"]] == [
        (2, "Gender"),
        (2, "Born"),
        (3, "Full name"),
    ]
    report = await client.get(f"/api/imports/{done['id']}/report")
    assert report.status_code == 200
    text = report.content.decode("utf-8-sig")
    assert next(csv.reader(io.StringIO(text))) == ["Row", "Column", "Written", "What happened"]
    assert "Left out. Use Male or Female" in text
    folder: Path = settings.data_dir / "imports" / done["id"]
    assert (folder / "source.csv").read_bytes().startswith(b"\xef\xbb\xbfID,Full name")

    # What's missing shows what the spreadsheet said beside the date picker.
    graph = (await client.get("/api/graph")).json()
    [adam] = graph["people"]
    assert (adam["born"], adam["birth_text"]) == (None, "31/2/1965")


async def test_a_file_that_isnt_a_spreadsheet_of_people_is_refused(
    client: httpx.AsyncClient,
) -> None:
    refused = await send(client, "/api/imports/preview", b"Name,Born\r\nZul,1980\r\n")
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "bad_spreadsheet"

    garbled = await client.post(
        "/api/imports/preview",
        files={"file": ("a.csv", sheet(",Zul,,,,,"), "text/csv")},
        data={"answers": "[1, 2]"},
    )
    assert garbled.status_code == 422
    assert garbled.json()["detail"]["code"] == "bad_answers"


async def test_a_file_with_nothing_new_is_refused(client: httpx.AsyncClient) -> None:
    hassan = await create_person(client, "Hassan bin Ismail")

    refused = await send(client, "/api/imports", sheet(f"{hassan['id']},Hassan bin Ismail,,,,,"))

    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "nothing_to_import"
    assert list((await client.get("/api/imports")).json()) == []

    unticked = await send(client, "/api/imports", sheet(",Adam bin Hassan,Male,,,,"), chosen=[])
    assert unticked.status_code == 409
    assert unticked.json()["detail"]["code"] == "nothing_chosen"


# --- An export edited and brought back ---


async def edited_family(client: httpx.AsyncClient) -> tuple[dict[str, str], bytes]:
    """Three people in the tree, and their export edited: Hassan's occupation changed and
    his nickname emptied, Hassan and Mariam married, Latif marked Remove, and Adam added."""
    hassan = await create_person(
        client, "Hassan bin Ismail", gender="male", occupation="Station master", nickname="Acan"
    )
    mariam = await create_person(
        client, "Mariam binti Salleh", gender="female", occupation="Teacher"
    )
    latif = await create_person(client, "Latif bin Omar", gender="male")
    rows = await exported(client)
    row_of(rows, "Hassan bin Ismail").update(
        {"Occupation": "Retired", "Nickname": "", "Spouses": "Mariam binti Salleh"}
    )
    row_of(rows, "Mariam binti Salleh")["Occupation"] = "Headmistress"
    row_of(rows, "Latif bin Omar")["Remove"] = "yes"
    rows.append(new_row(rows, Full_name="Adam bin Hassan", Parents=hassan["id"]))
    ids = {"hassan": hassan["id"], "mariam": mariam["id"], "latif": latif["id"]}
    return ids, written(rows)


def ids_of(shown: dict[str, Any], kind: str, column: str | None = None) -> list[str]:
    return [
        c["id"]
        for c in shown["changes"]
        if c["kind"] == kind and (column is None or c["column"] == column)
    ]


async def test_an_edited_export_changes_only_what_you_tick(client: httpx.AsyncClient) -> None:
    ids, data = await edited_family(client)

    shown = await preview(client, data)

    assert [(c["kind"], c["column"], c["ticked"]) for c in shown["changes"]] == [
        ("set", "Nickname", True),
        ("set", "Occupation", True),
        ("set", "Occupation", True),
        ("add_person", None, True),
        ("add_link", "Spouses", True),
        ("add_link", "Parents", True),
        ("remove_person", None, False),  # only by your own tick
    ]
    assert await names(client) == ["Hassan bin Ismail", "Latif bin Omar", "Mariam binti Salleh"]

    hassans = f"set:{ids['hassan']}:occupation"
    removal = f"remove:{ids['latif']}"
    done = await run(client, data, chosen=[hassans, removal])

    assert (done["people"], done["links"], done["changed"], done["removed"]) == (0, 0, 1, 1)
    assert done["label"] == "Import 1 change from cousins.csv"
    hassan = await get_person(client, ids["hassan"])
    assert (hassan["occupation"], hassan["nickname"], hassan["spouses"]) == ("Retired", "Acan", [])
    assert (await get_person(client, ids["mariam"]))["occupation"] == "Teacher"
    assert await names(client) == ["Hassan bin Ismail", "Mariam binti Salleh"]
    trash = (await client.get("/api/trash")).json()
    assert [entry["full_name"] for entry in trash] == ["Latif bin Omar"]
    [summary] = (await client.get("/api/imports")).json()
    assert (summary["changed"], summary["removed"]) == (1, 1)


async def test_undo_puts_back_the_details_and_brings_back_those_removed(
    client: httpx.AsyncClient,
) -> None:
    ids, data = await edited_family(client)
    shown = await preview(client, data)
    await run(client, data, chosen=[c["id"] for c in shown["changes"]])  # everything
    assert await names(client) == ["Adam bin Hassan", "Hassan bin Ismail", "Mariam binti Salleh"]

    step = (await client.get("/api/history")).json()["undo"]
    undone = await client.post("/api/history/undo", params={"step": step["id"]})

    assert undone.status_code == 200, undone.text
    assert await names(client) == ["Hassan bin Ismail", "Latif bin Omar", "Mariam binti Salleh"]
    hassan = await get_person(client, ids["hassan"])
    assert (hassan["occupation"], hassan["nickname"], hassan["spouses"]) == (
        "Station master",
        "Acan",
        [],
    )
    assert (await client.get("/api/trash")).json() == []

    redone = await client.post("/api/history/redo")
    assert redone.status_code == 200, redone.text
    assert await names(client) == ["Adam bin Hassan", "Hassan bin Ismail", "Mariam binti Salleh"]
    assert (await get_person(client, ids["hassan"]))["occupation"] == "Retired"


async def test_take_back_after_undo_says_nothing_was_changed_again(
    client: httpx.AsyncClient,
) -> None:
    """Undo has put the details back already: none was "changed again since, so kept"."""
    _, data = await edited_family(client)
    shown = await preview(client, data)
    done = await run(client, data, chosen=[c["id"] for c in shown["changes"]])
    step = (await client.get("/api/history")).json()["undo"]
    await client.post("/api/history/undo", params={"step": step["id"]})

    taken = (await client.post(f"/api/imports/{done['id']}/take-back")).json()

    assert (taken["reverted"], taken["kept"]) == (0, 0)


async def test_take_back_puts_back_what_the_import_changed(client: httpx.AsyncClient) -> None:
    ids, data = await edited_family(client)
    shown = await preview(client, data)
    everything = [c["id"] for c in shown["changes"] if c["column"] != "Nickname"]
    done = await run(client, data, chosen=everything)
    assert (done["people"], done["links"], done["changed"], done["removed"]) == (1, 2, 2, 1)
    # Hassan's occupation is changed again since: that stays.
    changed = await client.put(
        f"/api/persons/{ids['hassan']}",
        json={
            "full_name": "Hassan bin Ismail",
            "gender": "male",
            "nickname": "Acan",
            "occupation": "Guru",
        },
    )
    assert changed.status_code == 200, changed.text

    taken = await client.post(f"/api/imports/{done['id']}/take-back")

    assert taken.status_code == 200, taken.text
    assert taken.json() == {
        "moved": 1, "gone": 0, "restored": 1, "reverted": 1, "kept": 1,
        "links": 0, "stories": 0, "photos": 0, "left_out": [],
    }  # fmt: skip
    assert await names(client) == ["Hassan bin Ismail", "Latif bin Omar", "Mariam binti Salleh"]
    hassan = await get_person(client, ids["hassan"])
    assert (hassan["occupation"], hassan["spouses"]) == ("Guru", [])  # the marriage it made went
    assert (await get_person(client, ids["mariam"]))["occupation"] == "Teacher"
    trash = (await client.get("/api/trash")).json()
    assert [entry["full_name"] for entry in trash] == ["Adam bin Hassan"]


async def test_someone_marked_remove_stays_unless_ticked(client: httpx.AsyncClient) -> None:
    """As it's ticked to begin with, an import takes no one out."""
    _, data = await edited_family(client)

    done = await run(client, data)

    assert done["removed"] == 0
    assert await names(client) == [
        "Adam bin Hassan",
        "Hassan bin Ismail",
        "Latif bin Omar",
        "Mariam binti Salleh",
    ]
    assert (await client.get("/api/trash")).json() == []


async def test_undo_takes_out_everyone_an_import_added_linked_or_not(
    client: httpx.AsyncClient,
) -> None:
    await create_person(client, "Hassan bin Ismail", gender="male")
    await run(client, sheet(",Nadia binti Omar,Female,1970,,,", ",Zul,Male,,,,"))

    undone = await client.post("/api/history/undo")

    assert undone.status_code == 200, undone.text
    assert await names(client) == ["Hassan bin Ismail"]


async def test_an_import_stopped_at_a_removal_can_be_undone_and_taken_back(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Latif's story is open in another program: the rest of the import is done by then. It's
    an Undo step without him, and on record, for Take back."""
    _, data = await edited_family(client)
    shown = await preview(client, data)

    async def open_elsewhere(ctx: Context, person_id: UUID) -> TrashEntry:
        raise people_service.in_use("Latif bin Omar")

    with monkeypatch.context() as patched:
        patched.setattr(people_service, "delete_person", open_elsewhere)
        stopped = await send(
            client, "/api/imports", data, chosen=[c["id"] for c in shown["changes"]]
        )
    assert (stopped.status_code, stopped.json()["detail"]["code"]) == (409, "folder_in_use")
    everyone = ["Hassan bin Ismail", "Latif bin Omar", "Mariam binti Salleh"]
    assert await names(client) == ["Adam bin Hassan", *everyone]
    [summary] = (await client.get("/api/imports")).json()
    assert (summary["people"], summary["people_present"]) == (1, 1)

    undone = await client.post("/api/history/undo")

    assert undone.status_code == 200, undone.text
    assert await names(client) == everyone


async def test_take_back_empties_what_was_empty_and_says_so_in_each_folder(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    def kept(person: dict[str, Any]) -> dict[str, Any]:
        folder = settings.data_dir / "people" / person["id"]
        found: dict[str, Any] = json.loads((folder / "person.json").read_text("utf-8"))
        return found

    zul = await create_person(client, "Zul bin Omar", gender="male")
    aina = await create_person(client, "Aina binti Omar", gender="female")
    rows = await exported(client)
    row_of(rows, "Zul bin Omar").update({"Occupation": "Teacher", "Spouses": "Aina binti Omar"})
    done = await run(client, written(rows))
    assert (done["changed"], done["links"]) == (1, 1)
    assert kept(zul)["occupation"] == "Teacher"
    for one, other in ((zul, aina), (aina, zul)):
        assert other["full_name"] in json.dumps(kept(one))

    taken = await client.post(f"/api/imports/{done['id']}/take-back")

    assert taken.status_code == 200, taken.text
    assert (taken.json()["reverted"], taken.json()["kept"]) == (1, 0)
    assert (await get_person(client, zul["id"]))["occupation"] is None
    assert kept(zul)["occupation"] is None
    for one, other in ((zul, aina), (aina, zul)):
        assert other["full_name"] not in json.dumps(kept(one))
    # Nothing before it can be undone: what the import did is in none of those steps.
    assert (await client.get("/api/history")).json() == {"undo": None, "redo": None}


@pytest.mark.parametrize("undone_first", [False, True])
async def test_take_back_puts_back_an_address_and_where_it_is_on_the_map(
    client: httpx.AsyncClient, undone_first: bool
) -> None:
    """An address changed is looked for on the map again by the import: Take back left the new
    address there, and said it had been changed again since. A new postcode beside it moves the
    same pin; and with Undo first, there's nothing left to put back, and nothing kept."""
    at_town = {"address": "No. 5, Jalan Sultan", "town": "Kota Bharu", "state": "Kelantan"}
    people = [
        await create_person(client, "Aina binti Omar", residence={"town": "Kota Bharu"}),
        await create_person(client, "Zul bin Omar", residence=at_town),
    ]
    before = [(await get_person(client, person["id"]))["residence"] for person in people]
    assert [home["exact"] for home in before] == [None, "town"]
    rows = await exported(client)
    for row in rows:
        row |= {"Address": "No. 3, Jalan Mahmood", "Postcode": "15200"}
    data = written(rows)
    shown = await preview(client, data)
    done = await run(client, data, chosen=[c["id"] for c in shown["changes"]])
    for person in people:
        home = (await get_person(client, person["id"]))["residence"]
        assert (home["address"], home["postcode"], home["exact"]) == (
            "No. 3, Jalan Mahmood",
            "15200",
            "town",
        )
    if undone_first:
        assert (await client.post("/api/history/undo")).status_code == 200

    taken = (await client.post(f"/api/imports/{done['id']}/take-back")).json()

    assert (taken["reverted"], taken["kept"]) == ((0, 0) if undone_first else (4, 0))
    after = [(await get_person(client, person["id"]))["residence"] for person in people]
    assert after == before


async def test_a_location_in_the_file_is_where_they_are(client: httpx.AsyncClient) -> None:
    """Someone new with an address and a location: a pin, not the middle of the town."""
    header = "Full name,Lives in,Address,Location"
    row = 'Aina binti Omar,"Kota Bharu, Kelantan","No. 3, Jalan Sultan","6.1301, 102.2402"'
    await run(client, f"{header}\r\n{row}\r\n".encode())

    [aina] = (await client.get("/api/graph")).json()["people"]
    home = (await get_person(client, aina["id"]))["residence"]
    assert (home["lat"], home["lon"], home["exact"]) == (6.1301, 102.2402, "hand")
