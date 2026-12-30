"""Profile photos: check an upload, crop it to a square, make avatars.

An upload is trusted only after Pillow has decoded it. Everything the app serves is
re-encoded as WebP without EXIF data, so camera details and GPS never travel on.
"""

import struct
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener
from pydantic import BaseModel, Field

from ancestree.media.limits import MAX_PIXELS, MAX_SIDE, asks_too_much

register_heif_opener()  # iPhone photos (HEIC)
# Refuse "decompression bombs": Pillow itself only warns up to twice this, so _decode checks
# the size first, before any pixels are read.
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
AVATAR_SIZES = (512, 128)
DISPLAY_SIZE = 1600  # the copy the browser crops against

_EXTENSIONS = {
    "JPEG": "jpg",
    "MPO": "jpg",
    "PNG": "png",
    "WEBP": "webp",
    "HEIF": "heic",
    "GIF": "gif",
    "BMP": "bmp",
    "TIFF": "tif",
}
EXTENSIONS = frozenset(_EXTENSIONS.values())  # of a photo as it's kept: original.jpg
# What Pillow may try to read a photo as: no other of its forty formats sees the file. "MPO" is a
# JPEG that holds more than one picture, and is found as one.
_FORMATS = [name for name in _EXTENSIONS if name != "MPO"]


# What Pillow raises for a picture cut short or changed, depending on where.
_UNREADABLE = (
    OSError,
    EOFError,
    KeyError,
    SyntaxError,
    TypeError,
    ValueError,
    struct.error,
)


class PhotoError(ValueError):
    """The upload can't be used as a photo."""


class Crop(BaseModel):
    """The kept square, in percent of the upright photo (react-easy-crop's `croppedArea`)."""

    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)
    width: float = Field(gt=0, le=100)
    height: float = Field(gt=0, le=100)


@dataclass(frozen=True)
class ProcessedPhoto:
    extension: str
    crop: Crop
    avatars: dict[int, bytes]  # size in pixels -> WebP
    display: bytes  # upright WebP, at most DISPLAY_SIZE on each side


def process_photo(data: bytes, crop: Crop | None = None) -> ProcessedPhoto:
    """Decode, turn upright, crop (centred square by default) and encode the avatars."""
    image_format, upright = _decode(data)
    crop = crop or centred_square(*upright.size)
    face = upright.crop(crop_box(upright.size, crop))
    avatars = {
        size: _webp(face.resize((size, size), Image.Resampling.LANCZOS)) for size in AVATAR_SIZES
    }
    display = upright.copy()
    display.thumbnail((DISPLAY_SIZE, DISPLAY_SIZE), Image.Resampling.LANCZOS)
    return ProcessedPhoto(_EXTENSIONS[image_format], crop, avatars, _webp(display))


def process_picture(data: bytes) -> bytes:
    """A picture for a life story: upright, at most DISPLAY_SIZE on each side, WebP
    without EXIF. Only this copy is kept: the story is where it's used."""
    _, upright = _decode(data)
    upright.thumbnail((DISPLAY_SIZE, DISPLAY_SIZE), Image.Resampling.LANCZOS)
    return _webp(upright)


def thumbnail(data: bytes, size: int = 96) -> bytes:
    """A small square of a photo, made again from its pixels: for showing a picture that came
    from elsewhere, such as a relative's computer, never the bytes as they came."""
    _, upright = _decode(data)
    face = upright.crop(crop_box(upright.size, centred_square(*upright.size)))
    return _webp(face.resize((size, size), Image.Resampling.LANCZOS))


def _decode(data: bytes) -> tuple[str, Image.Image]:
    """An upload as an upright image, once Pillow has read it; its format too."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise PhotoError("That file is larger than 20 MB.")
    if asks_too_much(data):
        raise PhotoError("That file isn't a photo AncesTree can read.")
    try:
        with Image.open(BytesIO(data), formats=_FORMATS) as image:
            image_format = image.format or ""
            if image.width * image.height > MAX_PIXELS or max(image.size) > MAX_SIDE:
                raise PhotoError("That photo is too large: use one under 80 megapixels.")
            upright = ImageOps.exif_transpose(image)  # also loads the pixels
    except PhotoError:
        raise
    except UnidentifiedImageError as error:
        raise PhotoError(
            "That file isn't a photo AncesTree can read. "
            "Use a JPEG, PNG, WebP, HEIC, GIF, BMP or TIFF photo."
        ) from error
    except (*_UNREADABLE, Image.DecompressionBombError) as error:
        raise PhotoError("That file isn't a photo AncesTree can read.") from error
    if upright.mode.startswith("I"):
        # An old photo scanned in 16 bits of grey: converted as it is, all of it past the darkest
        # 256th would be white.
        upright = upright.convert("I").point(lambda grey: grey / 256).convert("L")
    return image_format, upright.convert("RGBA" if _has_alpha(upright) else "RGB")


def centred_square(width: int, height: int) -> Crop:
    side = min(width, height)
    return Crop(
        x=(width - side) / 2 / width * 100,
        y=(height - side) / 2 / height * 100,
        width=side / width * 100,
        height=side / height * 100,
    )


def middle(data: bytes) -> Crop:
    """The square in the middle of a photo, for one whose own crop can't be read."""
    return centred_square(*_decode(data)[1].size)


def crop_box(size: tuple[int, int], crop: Crop) -> tuple[int, int, int, int]:
    """The crop in pixels, forced square and kept inside the photo."""
    width, height = size
    left = min(round(crop.x / 100 * width), width - 1)
    top = min(round(crop.y / 100 * height), height - 1)
    side = round(min(crop.width / 100 * width, crop.height / 100 * height))
    side = max(1, min(side, width - left, height - top))
    return left, top, left + side, top + side


def _has_alpha(image: Image.Image) -> bool:
    return image.mode in {"RGBA", "LA", "PA"} or (
        image.mode == "P" and "transparency" in image.info
    )


def _webp(image: Image.Image) -> bytes:
    buffer = BytesIO()
    image.save(buffer, "WEBP", quality=85, method=4)  # no exif= argument: metadata is dropped
    return buffer.getvalue()
