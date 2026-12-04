"""Read a private House PTR PDF from stdin and emit only aggregate row metadata."""

from __future__ import annotations

import base64
import binascii
import io
import json
import sys

MAX_PDF_BYTES = 100 * 1024 * 1024


def _empty(state: str) -> dict:
    return {"state": state, "rows": 0, "by_type": {}, "with_amount_range": 0}


def main() -> int:
    encoded = bytearray()
    try:
        encoded = bytearray(sys.stdin.buffer.read(((MAX_PDF_BYTES + 2) // 3) * 4 + 8))
        if not encoded:
            result = _empty("invalid_input")
        else:
            from pypdf import PdfReader
            from observatory.house_ptr import parse_ptr_rows, summarize

            pdf_bytes = base64.b64decode(encoded, validate=True)
            reader = PdfReader(io.BytesIO(pdf_bytes), strict=True)
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
            summary = summarize(parse_ptr_rows(text))
            result = {"state": "rows_parsed", **summary}
    except (binascii.Error, ValueError):
        result = _empty("invalid_input")
    except Exception:
        result = _empty("row_parse_failed")
    finally:
        if encoded:
            encoded[:] = b"\0" * len(encoded)
    sys.stdout.write(json.dumps(result, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
