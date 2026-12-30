"""A file of the family's damaged, open in another program, or that can't be written: only what
it holds is missing, everything else goes on, and the family is told in words."""

import errno
import json
from pathlib import Path

import httpx
import pytest

from ancestree.config import Settings
from ancestree.storage import files
from tests.integration.conftest import create_person
from tests.integration.test_import_api import names, run, send, sheet
from tests.integration.test_photos_api import upload

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

DAMAGE = [b"", bytes(200), b'{"x": 1', b"5", b'{"id": 5, "people": 7, "x": "left"}']


@pytest.mark.parametrize("what", DAMAGE)
async def test_an_import_with_a_damaged_record_hides_no_other(
    client: httpx.AsyncClient, settings: Settings, what: bytes
) -> None:
    first = await run(client, sheet("1,Aminah binti Yusof,Female,1950,,,"))
    second = await run(client, sheet("2,Osman bin Said,Male,1948,,,"))
    folder = settings.data_dir / "imports" / first["id"]
    (folder / "spreadsheet.json").write_bytes(what)
    listed = await client.get("/api/imports")
    assert listed.status_code == 200
    assert [each["id"] for each in listed.json()] == [second["id"]]
    assert (folder / "spreadsheet.json").read_bytes() == what


async def test_a_report_thats_gone_is_said(client: httpx.AsyncClient, settings: Settings) -> None:
    made = await run(client, sheet("1,Aminah binti Yusof,Female,1950,,,"))
    (settings.data_dir / "imports" / made["id"] / "report.csv").unlink()
    asked = await client.get(f"/api/imports/{made['id']}/report")
    assert asked.status_code == 404
    assert "isn't on this computer any more" in asked.json()["detail"]["message"]


@pytest.mark.parametrize("what", [None, *DAMAGE])
async def test_a_photo_whose_crop_is_damaged_is_cropped_again_from_its_middle(
    client: httpx.AsyncClient, settings: Settings, what: bytes | None
) -> None:
    person = await create_person(client, "Hassan bin Ismail")
    await upload(client, person["id"], {"x": 10, "y": 10, "width": 50, "height": 75})
    crop = settings.data_dir / "people" / person["id"] / "profile" / "crop.json"
    if what is None:
        crop.unlink()
    else:
        crop.write_bytes(what)
    asked = await client.get(f"/api/persons/{person['id']}/photo/crop")
    assert asked.status_code == 200
    assert asked.json()["height"] == 100
    again = await client.put(f"/api/persons/{person['id']}/photo/crop", json=asked.json())
    assert again.status_code == 200
    assert json.loads(crop.read_bytes())["height"] == 100


async def test_an_import_that_cant_be_put_on_record_adds_nobody(
    client: httpx.AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The disk full as its record was written: it answered as not done, with everyone in the
    tree, and couldn't be taken back."""
    written = files.moved

    def full(source: Path, target: Path) -> None:
        if target.name in {"report.csv", "spreadsheet.json"}:
            raise OSError(errno.ENOSPC, "No space left on device")
        written(source, target)

    rows = sheet("1,Aminah binti Yusof,Female,1950,,,")
    with monkeypatch.context() as patched:
        patched.setattr(files, "moved", full)
        answer = await send(client, "/api/imports", rows)
    assert answer.status_code == 500
    assert "the disk is full" in answer.json()["detail"]["message"]
    assert await names(client) == []
    assert not list((settings.data_dir / "imports").iterdir())
    again = await run(client, rows)
    assert await names(client) == ["Aminah binti Yusof"]
    back = await client.post(f"/api/imports/{again['id']}/take-back")
    assert back.status_code == 200
    assert await names(client) == []


async def test_a_backup_on_a_full_disk_says_so(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It said the backup folder can't be reached, and asked whether its disk is connected."""
    await create_person(client, "Hassan bin Ismail")

    def full(*_: object, **__: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr("ancestree.exchange.backup.ZipFile.writestr", full)
        answer = await client.post("/api/exports", json={"format": "archive"})
    assert answer.status_code == 409
    assert "the disk is full" in answer.json()["detail"]["message"]
    assert "connected" not in answer.json()["detail"]["message"]


@pytest.mark.parametrize(
    ("error", "said"),
    [
        (PermissionError(errno.EACCES, "Permission denied"), "didn't let AncesTree use a file"),
        (OSError(errno.ENOSPC, "No space left on device"), "the disk is full"),
    ],
)
async def test_a_file_that_cant_be_written_is_said_in_words(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, error: OSError, said: str
) -> None:
    person = await create_person(client, "Hassan bin Ismail")

    def refused(source: Path, target: Path) -> None:
        raise error

    with monkeypatch.context() as patched:
        patched.setattr(files, "moved", refused)
        answer = await client.put(
            f"/api/persons/{person['id']}/photo/crop",
            json={"x": 0, "y": 0, "width": 50, "height": 50},
        )
        assert answer.status_code == 404  # no photo: nothing to write
        answer = await client.put(
            f"/api/persons/{person['id']}/biography",
            json={"story": "Told.", "sources": [], "base_version": "none"},
        )
    assert answer.status_code == 500
    assert said in answer.json()["detail"]["message"]
