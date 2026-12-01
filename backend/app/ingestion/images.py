"""Pictures (PNG, JPEG): screenshots of escalation matrices, photos of procedures, diagrams.

The picture is read with Tesseract OCR (with a confidence score, low values flagged for review)
and kept as the preview image. Phone photos are turned upright first (EXIF orientation).
"""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.ingestion.imagesize import MAX_IMAGE_PIXELS
from app.ingestion.ocr import ocr_image
from app.ingestion.text import normalize_text
from app.ingestion.types import ExtractedPage, ParseLimits, ParseResult

PREVIEW_MAX_SIDE = 2000              # preview image, longest side in pixels


def _preview(image: Image.Image) -> bytes:
    image = image.convert("RGB")
    image.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE))
    buf = io.BytesIO()
    image.save(buf, format="WEBP", quality=80, method=4)
    return buf.getvalue()


def parse_image(data: bytes, limits: ParseLimits) -> ParseResult:
    try:
        image = Image.open(io.BytesIO(data))
    except (UnidentifiedImageError, Image.DecompressionBombError):
        raise ValueError("The picture could not be read.") from None
    if image.format not in ("PNG", "JPEG", "MPO"):  # MPO: phone JPEGs with a multi-picture header
        raise ValueError("not a PNG or JPEG image")
    if image.width * image.height > MAX_IMAGE_PIXELS:
        raise ValueError(f"the image is larger than {MAX_IMAGE_PIXELS // 1_000_000} million pixels")
    try:
        image.load()
    except (OSError, SyntaxError):  # truncated or corrupt data
        raise ValueError("The picture is damaged and could not be read.") from None
    image = ImageOps.exif_transpose(image) or image
    if image.mode in ("RGBA", "LA", "P"):  # transparent screenshots: text on white, not on black
        rgba = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    text, conf = ocr_image(image, limits.ocr_languages)
    page = ExtractedPage(index=1, kind="page", label="Image", text=normalize_text(text), method="ocr",
                         ocr_confidence=conf, image=_preview(image))
    return ParseResult([page.finalize()])
