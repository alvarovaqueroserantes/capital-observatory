"""Read a private PDF from stdin and emit only non-identifying extraction metadata."""

from __future__ import annotations

import base64
import binascii
import io
import json
import re
import sys


MAX_PDF_BYTES = 100 * 1024 * 1024
MAX_PAGES = 250
MAX_TEXT_CHARS = 5_000_000
# Lexical page cue for review only; this does not extract or confirm amendment lineage.
AMENDMENT_CUE = re.compile(r"\b(amend(?:ed|ment)?|correct(?:ed|ion)?|supersed(?:e|ed|ing))\b", re.IGNORECASE)


def _result(
    state: str,
    *,
    pages: int = 0,
    pages_with_text: int = 0,
    pages_without_text: int = 0,
    pages_ocr_text: int = 0,
    ocr_engaged: bool = False,
    text_characters: int = 0,
    amendment_cue_pages: int = 0,
    analysis_complete: bool = False,
    blank_password_attempted: bool = False,
) -> dict[str, int | str | bool]:
    return {
        "state": state,
        "pages": pages,
        "pages_with_text": pages_with_text,
        "pages_without_text": pages_without_text,
        "pages_ocr_text": pages_ocr_text,
        "ocr_engaged": ocr_engaged,
        "text_characters": text_characters,
        "amendment_cue_pages": amendment_cue_pages,
        "analysis_complete": analysis_complete,
        "blank_password_attempted": blank_password_attempted,
    }


def probe_pdf(pdf_bytes: bytes | bytearray) -> dict[str, int | str | bool]:
    if len(pdf_bytes) < 5 or len(pdf_bytes) > MAX_PDF_BYTES or not pdf_bytes.startswith(b"%PDF-"):
        return _result("invalid_or_oversized_pdf")

    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes), strict=True)
        blank_password_attempted = False
        if reader.is_encrypted:
            # A single empty-password check supports publicly readable PDFs that
            # carry permission-only encryption; no password guessing is allowed.
            blank_password_attempted = True
            if not reader.decrypt(""):
                return _result("password_required", blank_password_attempted=True)
        pages = len(reader.pages)
        if pages < 1 or pages > MAX_PAGES:
            return _result("page_limit_exceeded", pages=pages)

        pages_with_text = 0
        pages_without_text = 0
        text_characters = 0
        amendment_cue_pages = 0
        no_text_indices = []
        for index, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            if text:
                pages_with_text += 1
            else:
                pages_without_text += 1
                no_text_indices.append(index)
            text_characters += len(text)
            if text_characters > MAX_TEXT_CHARS:
                return _result(
                    "text_limit_exceeded",
                    pages=pages,
                    pages_with_text=pages_with_text,
                    pages_without_text=pages_without_text,
                    text_characters=text_characters,
                    amendment_cue_pages=amendment_cue_pages,
                    analysis_complete=False,
                )
            if AMENDMENT_CUE.search(text):
                amendment_cue_pages += 1

        pages_ocr_text = 0
        ocr_engaged = False
        if no_text_indices:
            try:
                from observatory import ocr as _ocr

                if _ocr.available():
                    ocr_engaged = True
                    outcome = _ocr.ocr_pdf_pages(pdf_bytes, no_text_indices)
                    pages_ocr_text = int(outcome.get("pages_ocr", 0))
                    text_characters += int(outcome.get("text_characters", 0))
            except Exception:
                # OCR is a best-effort enhancement; never fail the probe on it.
                pages_ocr_text = 0

        if pages_without_text == 0:
            state = "text_layer_available"
        elif pages_with_text == 0:
            state = "ocr_or_manual_review_required"
        else:
            state = "mixed_text_manual_review"
        return _result(
            state,
            pages=pages,
            pages_with_text=pages_with_text,
            pages_without_text=pages_without_text,
            pages_ocr_text=pages_ocr_text,
            ocr_engaged=ocr_engaged,
            text_characters=text_characters,
            amendment_cue_pages=amendment_cue_pages,
            analysis_complete=True,
            blank_password_attempted=blank_password_attempted,
        )
    except ImportError:
        return _result("pypdf_dependency_missing")
    except Exception:
        # Exception text can contain source text or other identifying metadata.
        return _result("pdf_parse_failed")


def main() -> int:
    encoded = bytearray()
    pdf_bytes: bytearray | None = None
    try:
        encoded = bytearray(sys.stdin.buffer.read(((MAX_PDF_BYTES + 2) // 3) * 4 + 8))
        if not encoded or len(encoded) > ((MAX_PDF_BYTES + 2) // 3) * 4:
            result = _result("input_limit_exceeded")
        else:
            decoded = base64.b64decode(encoded, validate=True)
            pdf_bytes = bytearray(decoded)
            del decoded
            result = probe_pdf(pdf_bytes)
    except (binascii.Error, ValueError):
        result = _result("invalid_input")
    finally:
        # Best effort only: BytesIO, pypdf, and Python may retain copies. This
        # one-document child process exiting is the primary memory cleanup boundary.
        if pdf_bytes is not None:
            pdf_bytes[:] = b"\0" * len(pdf_bytes)
        if encoded:
            encoded[:] = b"\0" * len(encoded)

    sys.stdout.write(json.dumps(result, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
