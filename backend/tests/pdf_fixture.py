import json
import sys
from pathlib import Path
from textwrap import wrap

from reportlab.pdfgen.canvas import Canvas


def write_pdf(path: Path, title: str, pages: int = 3):
    pdf = Canvas(str(path))
    headings = ["Methods and evidence", "Reference notes", "Final conclusion"]
    for index in range(1, pages + 1):
        text = headings[index - 1] if index <= len(headings) else f"Reading sample {index}"
        key = f"page-{index}"
        pdf.bookmarkPage(key)
        pdf.addOutlineEntry(text, key, level=1 if index == 2 else 0)
        pdf.setFont("Helvetica-Bold", 23)
        pdf.drawString(70, 748, title)
        pdf.setFont("Helvetica", 14)
        pdf.drawString(70, 708, text)
        pdf.showPage()
    pdf.save()


def write_text_pdf(path: Path, pages: list[str], font: str = "Helvetica"):
    pdf = Canvas(str(path))
    for text in pages:
        pdf.setFont(font, 12)
        lines = wrap(text, 90, break_long_words=False, break_on_hyphens=False)
        for offset, line in enumerate(lines):
            pdf.drawString(72, 720 - 16 * offset, line)
        pdf.showPage()
    pdf.save()


if __name__ == "__main__":
    if sys.argv[2] == "--cross-page":
        fixture = json.loads(Path(__file__).with_name("cross_page_holdout.json").read_text(encoding="utf-8"))
        write_text_pdf(Path(sys.argv[1]), fixture["documents"]["en"])
    else:
        write_pdf(Path(sys.argv[1]), sys.argv[2], *map(int, sys.argv[3:]))
