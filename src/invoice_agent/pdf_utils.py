"""Low-level PDF helpers.

Two jobs:
  1. Pull the plain text layer (cheap, deterministic) so we don't pay tokens to
     re-OCR text the PDF already exposes.
  2. Rasterise the page-1 region (the header/barcode block) to PNG so the vision
     model can read the invoice number, which lives inside an embedded image and
     is NOT in the text layer.

We rasterise the whole of page 1 at moderate DPI rather than trying to crop the
exact image bbox: it is more robust to layout changes, and one small PNG is a
negligible token cost for gpt-5-mini vision.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

import pdfplumber


class PdfReadError(RuntimeError):
    """Raised when the PDF cannot be opened or has no usable content."""


def extract_text_layer(pdf_path: str | Path) -> str:
    """Return the concatenated text layer of the PDF.

    Raises PdfReadError on an unreadable / empty PDF so the agent can surface a
    clean error instead of silently producing an empty payload.
    """
    path = Path(pdf_path)
    if not path.exists():
        raise PdfReadError(f"PDF not found: {path}")

    try:
        chunks: list[str] = []
        with pdfplumber.open(path) as pdf:
            if not pdf.pages:
                raise PdfReadError("PDF has no pages.")
            for page in pdf.pages:
                chunks.append(page.extract_text() or "")
        text = "\n".join(chunks).strip()
    except PdfReadError:
        raise
    except Exception as exc:  # pdfminer/pdfplumber raise a grab-bag of errors
        raise PdfReadError(f"Could not read PDF text: {exc}") from exc

    if not text:
        raise PdfReadError("PDF text layer is empty (scanned/secured document?).")
    return text


def render_page_png(pdf_path: str | Path, page_index: int = 0, dpi: int = 150) -> bytes:
    """Rasterise a single page to PNG bytes for vision OCR."""
    path = Path(pdf_path)
    try:
        with pdfplumber.open(path) as pdf:
            if page_index >= len(pdf.pages):
                raise PdfReadError(f"Page {page_index} out of range.")
            page = pdf.pages[page_index]
            im = page.to_image(resolution=dpi)
            buf = io.BytesIO()
            im.original.save(buf, format="PNG")
            return buf.getvalue()
    except PdfReadError:
        raise
    except Exception as exc:
        raise PdfReadError(f"Could not render PDF page to image: {exc}") from exc


def page_png_data_url(pdf_path: str | Path, page_index: int = 0, dpi: int = 150) -> str:
    """Return a base64 data URL for the rendered page (for the vision API)."""
    png = render_page_png(pdf_path, page_index=page_index, dpi=dpi)
    b64 = base64.b64encode(png).decode("ascii")
    return f"data:image/png;base64,{b64}"


def has_embedded_images(pdf_path: str | Path, page_index: int = 0) -> bool:
    """True if the given page contains raster images (where the invoice # hides)."""
    try:
        with pdfplumber.open(Path(pdf_path)) as pdf:
            return bool(pdf.pages[page_index].images)
    except Exception:
        return False
