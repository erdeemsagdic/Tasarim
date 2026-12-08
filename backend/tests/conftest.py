import sys
from pathlib import Path

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Türkçe karakterli test PDF'leri için bir TrueType yazı tipi (Linux / Windows / macOS)
FONT = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf",
                         "/Library/Fonts/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf")
             if Path(f).exists()), "")


def make_pdf(path: Path, pages: list[str]) -> Path:
    """Türkçe karakter destekli test PDF'i üretir."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        rect = pymupdf.Rect(50, 50, 550, 800)
        if FONT:
            page.insert_textbox(rect, text, fontsize=11, fontname="trfont", fontfile=FONT)
        else:
            page.insert_textbox(rect, text, fontsize=11)
    doc.save(path)
    doc.close()
    return path


@pytest.fixture
def pdf_factory(tmp_path):
    def _make(name: str, pages: list[str]) -> Path:
        return make_pdf(tmp_path / name, pages)
    return _make
