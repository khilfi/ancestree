import asyncio
import struct
import tracemalloc
import zlib
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, TiffImagePlugin

from ancestree.media.metadata import without_metadata
from ancestree.media.photos import (
    AVATAR_SIZES,
    MAX_UPLOAD_BYTES,
    Crop,
    PhotoError,
    crop_box,
    process_photo,
)
from ancestree.services.context import Context, NotFoundError
from ancestree.services.photos import shown
from ancestree.storage import files


def photo(
    size: tuple[int, int], *, fmt: str = "JPEG", mode: str = "RGB", orientation: int = 0
) -> bytes:
    image = Image.new(mode, size, (200, 60, 60, 128) if mode == "RGBA" else (200, 60, 60))
    exif = Image.Exif()
    exif[0x0110] = "Camera model"
    if orientation:
        exif[0x0112] = orientation
    buffer = BytesIO()
    image.save(buffer, fmt, **({"exif": exif.tobytes()} if fmt == "JPEG" else {}))
    return buffer.getvalue()


def opened(data: bytes) -> Image.Image:
    return Image.open(BytesIO(data))


def test_avatars_are_square_webp_with_no_camera_data() -> None:
    processed = process_photo(photo((400, 300)))

    assert processed.extension == "jpg"
    for size in AVATAR_SIZES:
        avatar = opened(processed.avatars[size])
        assert avatar.format == "WEBP"
        assert avatar.size == (size, size)
        assert not avatar.getexif()


def test_the_camera_orientation_is_applied() -> None:
    # Orientation 6: the camera was turned; the upright photo is portrait.
    display = opened(process_photo(photo((400, 200), orientation=6)).display)

    assert display.size == (200, 400)


@pytest.mark.parametrize("fmt", ["TIFF", "PNG"])
def test_an_old_photo_scanned_in_16_bits_of_grey_isnt_white(fmt: str) -> None:
    # Light above, 234 of 255; dark below, 78.
    greys = struct.pack("<H", 60_000) * (300 * 150) + struct.pack("<H", 20_000) * (300 * 150)
    scan = Image.frombytes("I;16", (300, 300), greys)
    buffer = BytesIO()
    scan.save(buffer, fmt)

    display = opened(process_photo(buffer.getvalue()).display).convert("L")

    assert display.getpixel((150, 50)) == pytest.approx(234, abs=3)
    assert display.getpixel((150, 250)) == pytest.approx(78, abs=3)


def test_without_a_crop_the_centre_square_is_used() -> None:
    crop = process_photo(photo((400, 200))).crop

    assert (crop.x, crop.y, crop.width, crop.height) == (25, 0, 50, 100)


def test_a_crop_is_kept_square_and_inside_the_photo() -> None:
    assert crop_box((100, 100), Crop(x=90, y=90, width=50, height=50)) == (90, 90, 100, 100)
    assert crop_box((400, 200), Crop(x=0, y=0, width=50, height=100)) == (0, 0, 200, 200)


def test_transparent_pngs_stay_transparent() -> None:
    processed = process_photo(photo((64, 64), fmt="PNG", mode="RGBA"))

    assert opened(processed.avatars[128]).mode == "RGBA"


@pytest.mark.parametrize("data", [b"not a photo at all", b"%PDF-1.7 a document"])
def test_files_that_are_not_photos_are_refused(data: bytes) -> None:
    with pytest.raises(PhotoError, match="isn't a photo"):
        process_photo(data)


def test_a_picture_cut_short_or_changed_is_refused_with_a_sentence() -> None:
    """Pillow raises more than one kind of error for these, a ValueError among them."""
    header = b"IHDR" + bytes(5)  # a PNG's first part, shorter than any
    short = b"\x89PNG\r\n\x1a\n" + (5).to_bytes(4, "big") + header
    whole = short + zlib.crc32(header).to_bytes(4, "big")
    with pytest.raises(PhotoError, match="isn't a photo AncesTree can read"):
        process_photo(whole)


def test_files_over_the_size_limit_are_refused() -> None:
    with pytest.raises(PhotoError, match="larger than 20 MB"):
        process_photo(b"\0" * (MAX_UPLOAD_BYTES + 1))


def test_a_photo_over_80_megapixels_is_refused_before_it_is_decoded() -> None:
    """Pillow only warns up to twice its limit: a small file of 100 megapixels would still be
    decoded, gigabytes of it. Its size is read first, and it's refused."""
    buffer = BytesIO()
    Image.new("1", (10_000, 10_000)).save(buffer, "PNG")  # 100 MP, a few kilobytes
    with pytest.warns(Image.DecompressionBombWarning), pytest.raises(PhotoError, match="80 mega"):
        process_photo(buffer.getvalue())


def never_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    """From here on, a photo that reaches Pillow fails the test: what a crafted one costs there
    is Pillow's to say, and a time would depend on how busy the computer is."""

    def opens(*_: Any, **__: Any) -> Any:
        pytest.fail("Pillow was given the photo to read")

    monkeypatch.setattr(Image, "open", opens)


@pytest.mark.parametrize("fmt", ["PNG", "WEBP", "JPEG"])
def test_details_that_start_over_and_over_never_reach_pillow(
    fmt: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name a camera's details begin with, said 130,000 times: Pillow 12.3 copied what's
    left each time, so a photo of 1.6 MB took half a minute, and one of 20 MB would take hours
    (CVE-2026-96643). A relative's photo comes in by itself, so it would hold up the family."""
    again = b"Exif\0\0" * 130_000
    buffer = BytesIO()
    if fmt == "JPEG":  # 64 KB in each of its segments
        Image.new("RGB", (64, 64)).save(buffer, fmt)
        plain, segment = buffer.getvalue(), again[:65_532]
        told = b"\xff\xe1" + struct.pack(">H", len(segment) + 2) + segment
        data = plain[:2] + told * 12 + plain[2:]
    else:
        Image.new("RGB", (64, 64)).save(buffer, fmt, exif=again)
        data = buffer.getvalue()

    never_opened(monkeypatch)
    with pytest.raises(PhotoError, match="isn't a photo"):
        process_photo(data)
    # One kept from before, or brought back by a backup, is left as it is, unread.
    kept = tmp_path / "people" / "someone" / "profile" / f"original.{fmt.lower()}"
    kept.parent.mkdir(parents=True)
    kept.write_bytes(data)
    assert files.clean_photos(tmp_path) == 0
    assert kept.read_bytes() == data


def test_a_photo_said_to_be_impossibly_wide_is_refused() -> None:
    """A BMP of 1 KB, 70,000 pixels wide and one tall, is under 80 megapixels; but its one
    instruction, "255 rows up", has Pillow set aside 255 rows of whatever width it says
    (CVE-2026-96638): at 80 million wide, 20 GB."""
    skip, start = b"\0\x02\x00\xff", 14 + 40 + 1024
    head = struct.pack("<IiiHHIIiiII", 40, 70_000, 1, 1, 8, 1, len(skip), 0, 0, 256, 0)
    named = b"BM" + struct.pack("<IHHI", start + len(skip), 0, 0, start)
    with pytest.raises(PhotoError, match="too large"):
        process_photo(named + head + bytes(1024) + skip)


def tiff(pages: int = 1, named_again: int = 0) -> bytes:
    """A TIFF of tiny pages, or of one whose `named_again` details all name the same megabyte."""
    megabyte = bytes(1 << 20) if named_again else b""
    count = 8 + named_again
    size = 2 + 12 * count + 4 + 4  # each page: its directory, the next's place, and its pixel
    data = bytearray(b"II*\0" + struct.pack("<I", 8))
    for page in range(1, pages + 1):
        after = 8 + page * size
        picture = [(256, 4, 1, 1), (257, 4, 1, 1), (258, 3, 1, 8), (259, 3, 1, 1), (262, 3, 1, 1)]
        picture += [(273, 4, 1, after - 4), (278, 4, 1, 1), (279, 4, 1, 1)]
        again = [(40_000 + i, 7, len(megabyte), after) for i in range(named_again)]
        data += struct.pack("<H", count)
        data += b"".join(struct.pack("<HHII", *entry) for entry in picture + again)
        data += struct.pack("<I", after if page < pages else 0) + b"\x80\0\0\0"
    return bytes(data) + megabyte


def test_a_tiff_s_pages_are_never_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pillow looks each page up among all before it: 60,000 tiny ones, 2.5 MB, took it 17
    seconds. All that matters is that there's another, so the first alone is kept."""
    pages: list[object] = []
    directory = TiffImagePlugin.ImageFileDirectory_v2
    load = directory.load

    def loads(self: Any, fp: Any) -> None:
        pages.append(self)
        load(self, fp)

    monkeypatch.setattr(directory, "load", loads)
    assert process_photo(tiff(pages=500)).extension == "tif"
    kept = without_metadata(tiff(pages=500), "tif")
    assert len(pages) < 20  # a few looks at the first page and the second, and no further
    assert getattr(opened(kept), "n_frames", 1) == 1


def test_details_naming_the_same_megabyte_over_and_over_are_read_no_further() -> None:
    """Pillow 12.3 copied the megabyte for each detail that names it (CVE-2026-128066): a TIFF
    of 1 MB with 900 took 1.8 GB, and one of 5,000 would take more than most computers have."""
    tracemalloc.start()
    try:
        with pytest.warns(UserWarning, match="larger than file"):
            process_photo(tiff(named_again=900))
        assert tracemalloc.get_traced_memory()[1] < 200_000_000
    finally:
        tracemalloc.stop()


def test_a_gif_of_nothing_but_comments_never_reaches_pillow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pillow 12.3 copied a GIF's comments all again for each 255 bytes more: 8 MB took it half
    a minute (CVE-2026-112401). An ordinary comment is no matter."""
    buffer = BytesIO()
    Image.new("P", (64, 64)).save(buffer, "GIF")
    plain = buffer.getvalue()
    start = 13 + (3 << (plain[10] & 7) + 1 if plain[10] & 0x80 else 0)  # past its colours

    def with_comments(comments: bytes) -> bytes:
        return plain[:start] + comments + plain[start:]

    assert process_photo(with_comments(b"!\xfe\x09a holiday\0")).extension == "gif"
    never_opened(monkeypatch)
    long = b"!\xfe" + (b"\xff" + b"a" * 255) * 8_000 + b"\0"
    for comments in (long, b"!\xfe\x01a\0" * 700_000):  # one of 2 MB, or many tiny ones
        with pytest.raises(PhotoError, match="isn't a photo"):
            process_photo(with_comments(comments))


def test_only_a_photo_s_own_formats_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pillow reads over forty formats, some with holes found since; a file that isn't one of
    AncesTree's never reaches the others, and is told what to use instead."""
    buffer = BytesIO()
    Image.new("RGB", (64, 64)).save(buffer, "PPM")
    read: list[str] = []
    factory, accept = Image.OPEN["PPM"]

    def opens(*file: Any) -> Any:
        read.append("PPM")
        return factory(*file)

    monkeypatch.setitem(Image.OPEN, "PPM", (opens, accept))
    with pytest.raises(PhotoError, match="Use a JPEG, PNG, WebP, HEIC, GIF, BMP or TIFF photo"):
        process_photo(buffer.getvalue())
    assert read == []


@pytest.mark.parametrize("damage", ["empty", "blank", "cut short", "gone"])
def test_a_picture_made_from_a_photo_is_made_again_when_its_damaged(
    tmp_path: Path, damage: str
) -> None:
    """A power cut left it blank, and blank it stayed, with the photo itself beside it."""
    who = "0192a000-0000-7000-8000-000000000001"
    ctx = Context(None, "neo4j", tmp_path)  # type: ignore[arg-type]
    crop = Crop(x=0, y=0, width=50, height=50)
    original = photo((400, 400))
    files.store_photo(tmp_path, who, original, process_photo(original, crop))
    profile = files.person_dir(tmp_path, who) / "profile"
    before = {path.name: path.read_bytes() for path in profile.iterdir()}
    stamps = {path.name: path.stat().st_mtime_ns for path in profile.iterdir()}

    for name in ("display.webp", "avatar-128.webp"):
        left = {"empty": b"", "blank": bytes(len(before[name])), "cut short": before[name][:-9]}
        if damage == "gone":
            (profile / name).unlink()
        else:
            (profile / name).write_bytes(left[damage])
    for name in ("avatar-512.webp", "display.webp"):
        assert asyncio.run(shown(ctx, who, name)) == profile / name

    assert {path.name: path.read_bytes() for path in profile.iterdir()} == before
    # What was whole is left alone: written again, it would go to everyone.
    whole = ("original.jpg", "crop.json", "avatar-512.webp")
    assert all((profile / name).stat().st_mtime_ns == stamps[name] for name in whole)


def test_a_damaged_picture_beside_a_damaged_photo_is_shown_as_it_is(tmp_path: Path) -> None:
    who = "0192a000-0000-7000-8000-000000000001"
    ctx = Context(None, "neo4j", tmp_path)  # type: ignore[arg-type]
    original = photo((400, 400))
    files.store_photo(tmp_path, who, original, process_photo(original))
    profile = files.person_dir(tmp_path, who) / "profile"
    (profile / "original.jpg").write_bytes(b"")
    (profile / "display.webp").write_bytes(b"")
    assert asyncio.run(shown(ctx, who, "display.webp")).read_bytes() == b""
    with pytest.raises(NotFoundError):
        asyncio.run(shown(ctx, "0192a000-0000-7000-8000-000000000002", "display.webp"))
