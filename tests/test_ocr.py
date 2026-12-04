from observatory import ocr


def test_ocr_pdf_pages_counts_with_injected_engine():
    images = {0: b"img0", 1: b"img1"}

    def render(_pdf_bytes, indices):
        return {index: images[index] for index in indices if index in images}

    class Engine:
        def __call__(self, image):
            if image == b"img0":
                return ([[[0, 0], "Hello world", 0.9]], 0.1)
            return ([], 0.1)

    result = ocr.ocr_pdf_pages(b"%PDF-1.4", [0, 1], render=render, engine_factory=lambda: Engine())
    assert result["pages_ocr"] == 1
    assert result["text_characters"] == len("Hello world")


def test_ocr_pdf_pages_with_no_indices_makes_no_calls():
    assert ocr.ocr_pdf_pages(b"%PDF-1.4", []) == {"pages_ocr": 0, "text_characters": 0}


def test_engine_text_handles_tuple_and_empty():
    assert ocr._engine_text(([[[0], "A", 1.0], [[0], "B", 1.0]], 0.1)) == "AB"
    assert ocr._engine_text([]) == ""
    assert ocr._engine_text(None) == ""


def test_available_returns_a_boolean():
    assert isinstance(ocr.available(), bool)
