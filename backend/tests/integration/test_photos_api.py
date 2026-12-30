import json
import time
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest
from PIL import Image

from ancestree.config import Settings
from tests.integration.conftest import create_person, get_person

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def jpeg(size: tuple[int, int] = (600, 400)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, (90, 120, 200)).save(buffer, "JPEG")
    return buffer.getvalue()


async def upload(
    client: httpx.AsyncClient, person_id: str, crop: dict[str, float] | None = None
) -> httpx.Response:
    data = {"crop": json.dumps(crop)} if crop else {}
    files = {"file": ("photo.jpg", jpeg(), "image/jpeg")}
    return await client.put(f"/api/persons/{person_id}/photo", files=files, data=data)


async def test_a_new_photo_never_has_a_version_used_before(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A browser keeps each photo by its version, for good. After an Undo took a photo back, the
    next one had its version, and the window showed the one taken back: here, someone else's."""
    now = time.time() // 60 * 60
    monkeypatch.setattr(time, "time", lambda: now)
    ali = await create_person(client, "Ali bin Hassan")
    twice = await create_person(client, "Ali Hassan")
    await upload(client, twice["id"])
    merged = await client.post(f"/api/persons/{ali['id']}/merge", json={"other": twice["id"]})
    assert merged.status_code == 200, merged.text
    copied = (await get_person(client, ali["id"]))["photo_version"]
    assert (await client.post("/api/history/undo")).status_code == 200

    now += 3  # quicker than anyone chooses a photo
    given = (await upload(client, ali["id"])).json()["photo_version"]

    assert given != copied


async def test_upload_serve_replace_recrop_and_remove(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    person = await create_person(client, "Hassan bin Ismail")
    profile = settings.data_dir / "people" / person["id"] / "profile"

    uploaded = await upload(client, person["id"], {"x": 10, "y": 10, "width": 50, "height": 75})

    assert uploaded.status_code == 200, uploaded.text
    first = uploaded.json()["photo_version"]
    names = {p.name for p in profile.iterdir()}
    assert names >= {
        "original.jpg",
        "crop.json",
        "display.webp",
        "avatar-128.webp",
        "avatar-512.webp",
    }
    avatar = await client.get(
        f"/api/persons/{person['id']}/photo/avatar", params={"size": 512, "v": first}
    )
    assert avatar.headers["content-type"] == "image/webp"
    assert "immutable" in avatar.headers["cache-control"]
    assert Image.open(BytesIO(avatar.content)).size == (512, 512)
    graph = (await client.get("/api/graph")).json()
    assert [p["photo_version"] for p in graph["people"]] == [first]
    crop = await client.get(f"/api/persons/{person['id']}/photo/crop")
    assert crop.json() == {"x": 10, "y": 10, "width": 50, "height": 75}

    replaced = await upload(client, person["id"])
    assert replaced.json()["photo_version"] == first + 1
    assert len(list((profile / "previous").glob("*-original.jpg"))) == 1  # the old one is kept

    recropped = await client.put(
        f"/api/persons/{person['id']}/photo/crop",
        json={"x": 0, "y": 0, "width": 100, "height": 100},
    )
    assert recropped.json()["photo_version"] == first + 2

    removed = await client.delete(f"/api/persons/{person['id']}/photo")
    assert removed.json()["photo_version"] is None
    gone = await client.get(f"/api/persons/{person['id']}/photo/avatar")
    assert gone.status_code == 404
    assert (await client.get(f"/api/persons/{person['id']}/photo/crop")).status_code == 404
    assert len(list((profile / "previous").glob("*-original.jpg"))) == 2


async def test_a_file_that_is_not_a_photo_is_refused(client: httpx.AsyncClient) -> None:
    person = await create_person(client, "Hassan bin Ismail")

    response = await client.put(
        f"/api/persons/{person['id']}/photo",
        files={"file": ("notes.jpg", b"this is not a picture", "image/jpeg")},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "bad_photo"
    assert (await get_person(client, person["id"]))["photo_version"] is None


async def test_where_a_photo_was_taken_reaches_no_backup(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    """Nor the family folder or a copy, which carry the same originals (0.4.2): what the camera
    wrote, its make and where it was, is out of the original as the photo comes in."""
    person = await create_person(client, "Hassan bin Ismail")
    camera = Image.Exif()
    camera[0x010F] = "MadeUpCam"
    camera.get_ifd(0x8825).update({1: "N", 2: (3.0, 8.0, 51.0), 3: "E", 4: (101.0, 41.0, 12.0)})
    photo = BytesIO()
    Image.new("RGB", (600, 400), (90, 120, 200)).save(photo, "JPEG", exif=camera.tobytes())
    sent = {"file": ("photo.jpg", photo.getvalue(), "image/jpeg")}
    assert (await client.put(f"/api/persons/{person['id']}/photo", files=sent)).status_code == 200

    made = await client.post("/api/exports", json={"format": "archive"})
    assert made.status_code == 201, made.text
    archive = Path(made.json()["folder"]) / made.json()["name"]
    with ZipFile(archive) as backup:
        [name] = [n for n in backup.namelist() if n.endswith("/profile/original.jpg")]
        original = backup.read(name)
    with Image.open(BytesIO(original)) as kept:
        assert kept.getexif().get(0x010F) is None
        assert dict(kept.getexif().get_ifd(0x8825)) == {}
    assert b"MadeUpCam" not in original
