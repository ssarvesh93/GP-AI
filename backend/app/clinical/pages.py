"""Turns a scanned report or photo into pictures that an AI model can read."""
import io
import threading

import pypdfium2 as pdfium
from PIL import Image, ImageOps

MAX_PAGES, LONG_EDGE = 6, 1568  # larger pictures cost more and are scaled down by the AI services anyway
Image.MAX_IMAGE_PIXELS = 80_000_000
_one_at_a_time = threading.Lock()  # the PDF library must not run in two threads


class UnreadableFile(Exception):
    pass


def _jpeg(picture: Image.Image) -> bytes:
    """A fresh copy without the camera's hidden details, such as the place where the photo was taken."""
    picture = ImageOps.exif_transpose(picture).convert("RGB")
    picture.thumbnail((LONG_EDGE, LONG_EDGE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=85)
    return out.getvalue()


def pictures(data: bytes, mime: str) -> tuple[list[bytes], int]:
    """Returns the pictures and the number of pages in the file."""
    try:
        if mime != "application/pdf":
            with Image.open(io.BytesIO(data)) as im:
                return [_jpeg(im)], 1
        with _one_at_a_time:
            pdf = pdfium.PdfDocument(data)
            try:
                out = []
                for i in range(min(len(pdf), MAX_PAGES)):
                    page = pdf[i]
                    scale = min(LONG_EDGE / max(page.get_size()), 6)
                    out.append(_jpeg(page.render(scale=scale).to_pil()))
                return out, len(pdf)
            finally:
                pdf.close()
    except (pdfium.PdfiumError, Image.DecompressionBombError, OSError, ValueError, ZeroDivisionError):
        raise UnreadableFile from None
