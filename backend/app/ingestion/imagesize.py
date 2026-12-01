"""Size of a PNG or JPEG picture from its header, without decoding it and without Pillow.

The API checks uploads with it: the API image has no Pillow (only the worker parses pictures).
"""

import struct

MAX_IMAGE_PIXELS = 50_000_000        # refused above this (e.g. 7000 x 7000), at upload and here
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
_JPEG_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def image_size(data: bytes, file_type: str) -> tuple[int, int]:
    """Width and height from the file header, without decoding; ValueError if not that format."""
    if file_type == "png":
        if data[:8] != PNG_MAGIC or data[12:16] != b"IHDR" or len(data) < 24:
            raise ValueError("not a PNG image")
        return struct.unpack(">II", data[16:24])
    if data[:3] != JPEG_MAGIC:
        raise ValueError("not a JPEG image")
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            raise ValueError("not a JPEG image")
        marker = data[i + 1]
        if marker == 0xFF:          # fill byte
            i += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:  # markers without a length
            i += 2
            continue
        length = struct.unpack(">H", data[i + 2: i + 4])[0]
        if marker in _JPEG_SOF:
            if i + 9 > len(data):
                break
            height, width = struct.unpack(">HH", data[i + 5: i + 9])
            return width, height
        if marker == 0xDA or length < 2:  # image data starts before any frame header: invalid
            break
        i += 2 + length
    raise ValueError("not a JPEG image")
