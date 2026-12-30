"""What reading a photo may ask of this computer, however small its file.

A photo may come from a relative's computer or a backup, and one made to do it can keep Pillow
busy for hours, or have it set aside more memory than there is. Each limit is far past any
camera's photo, and is asked before Pillow reads the picture. Pillow 13 has mended what the last
two were for; they stay, as a file made to do that is never opened at all.
"""

MAX_PIXELS = 80_000_000
# The longest side: a JPEG's own limit. A BMP of 1 KB that says it's millions of pixels wide and
# one tall is under MAX_PIXELS, but has Pillow set aside hundreds of rows of that width.
MAX_SIDE = 65_535
# A camera's details say what they are once, as they start. Pillow 12.3 copied all that's left of
# them each time it's said again: 20 MB of nothing else would take it hours (CVE-2026-96643).
_REPEATED = b"Exif\x00\x00" * 3
# A GIF's comments, in bytes with each one's start: Pillow 12.3 copied them all again for every
# 255 bytes more, so 20 MB would take it minutes (CVE-2026-112401).
_MAX_COMMENTS = 1 << 20


def asks_too_much(data: bytes) -> bool:
    """Whether a photo's file would keep Pillow busy far longer than its picture could."""
    return _REPEATED in data or _comments(data) > _MAX_COMMENTS


def _comments(data: bytes) -> int:
    """How many bytes of comments a GIF has before its first picture, which is all that's read."""
    if data[:4] != b"GIF8" or len(data) < 13:
        return 0
    at = 13 + (3 << (data[10] & 7) + 1 if data[10] & 0x80 else 0)  # past its colours
    found = 0
    while data[at : at + 1] == b"!":  # an extension: its kind, then its parts, each with its size
        comment = data[at + 1 : at + 2] == b"\xfe"
        at += 2
        while at < len(data):
            size = data[at] + 1
            at += size
            found += size if comment else 0
            if size == 1:  # the last part, empty
                break
    return found
