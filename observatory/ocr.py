"""Optional OCR fallback for scanned documents (pip-only, no external binaries).

Renders PDF pages with PyMuPDF and reads them with RapidOCR (ONNX, multilingual).
It returns **aggregate counts only** (pages recovered, characters), never the
recognized text, so it is safe inside the private/local House pipeline. Both
dependencies are optional (`.[private-ocr]`); when absent, ``available()`` is
False and callers fall back to manual review.
"""

from __future__ import annotations

RENDER_DPI = 200


class OcrUnavailable(RuntimeError):
    """Raised when the OCR engine or PDF renderer is not installed."""


def _pdf_module():
    try:
        import pymupdf  # type: ignore

        return pymupdf
    except ImportError:
        import fitz  # type: ignore

        return fitz


def available() -> bool:
    try:
        _pdf_module()
        import rapidocr_onnxruntime  # noqa: F401
    except Exception:
        return False
    return True


def _render_pdf_pages(pdf_bytes, page_indices):
    fitz = _pdf_module()
    document = fitz.open(stream=bytes(pdf_bytes), filetype="pdf")
    images = {}
    try:
        for index in page_indices:
            page = document.load_page(index)
            pixmap = page.get_pixmap(dpi=RENDER_DPI)
            images[index] = pixmap.tobytes("png")
    finally:
        document.close()
    return images


def _default_engine():
    from rapidocr_onnxruntime import RapidOCR  # type: ignore

    return RapidOCR()


def _engine_text(result) -> str:
    lines = result[0] if isinstance(result, tuple) else result
    if not lines:
        return ""
    return "".join(str(item[1]) for item in lines if len(item) > 1 and item[1])


def ocr_pdf_pages(pdf_bytes, page_indices, *, render=None, engine_factory=None) -> dict:
    """OCR the given 0-based page indices; return aggregate counts only."""
    indices = list(page_indices)
    if not indices:
        return {"pages_ocr": 0, "text_characters": 0}
    render = render or _render_pdf_pages
    engine = (engine_factory or _default_engine)()
    images = render(pdf_bytes, indices)
    pages_ocr = 0
    characters = 0
    for index in indices:
        image = images.get(index)
        if not image:
            continue
        text = _engine_text(engine(image))
        if text.strip():
            pages_ocr += 1
        characters += len(text)
    return {"pages_ocr": pages_ocr, "text_characters": characters}
