"""A plain PDF from text, for a note an assistant proposes."""
import io
from pathlib import Path

import reportlab
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from core.text import t

_FONTS = Path(reportlab.__file__).parent / "fonts"


def _fonts():
    if "Vera" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("Vera", str(_FONTS / "Vera.ttf")))
        pdfmetrics.registerFont(TTFont("Vera-Bold", str(_FONTS / "VeraBd.ttf")))


def pdf(title: str, text: str, author: str) -> bytes:
    _fonts()
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=LETTER)
    page.setTitle(title)
    width, y = LETTER[0] - 144, 720

    def line(content, font="Vera", size=10, gap=15):
        nonlocal y
        for piece in simpleSplit(content, font, size, width) or [""]:
            if y < 72:
                page.showPage()
                y = 720
            page.setFont(font, size)
            page.drawString(72, y, piece)
            y -= gap
    line(title, "Vera-Bold", 14, 22)
    line(t("note_proposed_by_machine", author=author), "Vera", 9, 22)
    for paragraph in text.splitlines():
        line(paragraph)
    page.save()
    return buffer.getvalue()
