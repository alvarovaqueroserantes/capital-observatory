from __future__ import annotations

import base64
import json
import subprocess
import sys
import io
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "scripts" / "PrivatePdfProbe.py"


def _pdf_with_pages(page_texts: list[str | None]) -> bytes:
    page_count = len(page_texts)
    font_id = page_count + 3
    first_content_id = font_id + 1
    page_objects = []
    content_objects = []
    for index, text in enumerate(page_texts):
        page_id = index + 3
        content_id = first_content_id + index
        page_objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        if text is None:
            page_contents = b""
        else:
            escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            page_contents = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET\n".encode("ascii")
        content_objects.append(
            f"<< /Length {len(page_contents)} >>\nstream\n".encode("ascii")
            + page_contents
            + b"endstream"
        )

    kids = " ".join(f"{index + 3} 0 R" for index in range(page_count))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {page_count} >>".encode("ascii"),
        *page_objects,
        f"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>".encode("ascii"),
        *content_objects,
    ]

    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode("ascii"))
        output.extend(obj)
        output.extend(b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    return bytes(output)


def _minimal_pdf(text: str | None) -> bytes:
    return _pdf_with_pages([text])


def _probe(pdf: bytes) -> dict:
    result = subprocess.run(
        [sys.executable, str(PROBE)],
        input=base64.b64encode(pdf),
        capture_output=True,
        check=True,
        timeout=15,
    )
    return json.loads(result.stdout)


def _encrypt_pdf(pdf: bytes, user_password: str) -> bytes:
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(io.BytesIO(pdf))
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    writer.encrypt(user_password=user_password, owner_password="synthetic-owner-only")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_text_probe_returns_only_aggregate_amendment_cue_metadata() -> None:
    result = _probe(_minimal_pdf("AMENDED REPORT synthetic-fixture"))

    assert result == {
        "state": "text_layer_available",
        "pages": 1,
        "pages_with_text": 1,
        "pages_without_text": 0,
        "pages_ocr_text": 0,
        "ocr_engaged": False,
        "text_characters": len("AMENDED REPORT synthetic-fixture"),
        "amendment_cue_pages": 1,
        "analysis_complete": True,
        "blank_password_attempted": False,
    }
    assert "synthetic-fixture" not in json.dumps(result)


def test_no_text_fixture_is_marked_for_ocr_or_manual_review() -> None:
    result = _probe(_minimal_pdf(None))

    assert result["state"] == "ocr_or_manual_review_required"
    assert result["pages"] == 1
    assert result["pages_with_text"] == 0
    assert result["pages_without_text"] == 1
    assert result["amendment_cue_pages"] == 0
    assert result["analysis_complete"] is True


def test_mixed_text_and_no_text_pages_require_manual_review() -> None:
    result = _probe(_pdf_with_pages(["synthetic report text", None]))

    assert result["state"] == "mixed_text_manual_review"
    assert result["pages"] == 2
    assert result["pages_with_text"] == 1
    assert result["pages_without_text"] == 1
    assert result["analysis_complete"] is True
    assert result["amendment_cue_pages"] == 0


def test_invalid_pdf_errors_are_sanitized() -> None:
    result = _probe(b"%PDF-bad-private-marker")

    assert result["state"] == "pdf_parse_failed"
    assert result["pages_without_text"] == 0
    assert result["analysis_complete"] is False
    assert "private-marker" not in json.dumps(result)


def test_permission_only_encryption_uses_one_empty_password_attempt() -> None:
    pdf = _encrypt_pdf(_minimal_pdf("AMENDED synthetic-only fixture"), user_password="")

    result = _probe(pdf)

    assert result["state"] == "text_layer_available"
    assert result["blank_password_attempted"] is True
    assert result["amendment_cue_pages"] == 1
    assert "synthetic-only" not in json.dumps(result)


def test_non_empty_pdf_password_is_not_guessed() -> None:
    pdf = _encrypt_pdf(_minimal_pdf("synthetic-only fixture"), user_password="not-empty")

    result = _probe(pdf)

    assert result["state"] == "password_required"
    assert result["blank_password_attempted"] is True
    assert result["pages"] == 0
