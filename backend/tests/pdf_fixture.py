import sys
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas


def write_pdf(path: Path, title: str):
    pdf = Canvas(str(path))
    for index, text in enumerate(("Methods and evidence", "Reference notes", "Final conclusion"), 1):
        key = f"page-{index}"
        pdf.bookmarkPage(key)
        pdf.addOutlineEntry(text, key)
        pdf.setFont("Helvetica-Bold", 23)
        pdf.drawString(70, 748, title)
        pdf.setFont("Helvetica", 14)
        pdf.drawString(70, 708, text)
        pdf.showPage()
    pdf.save()


if __name__ == "__main__":
    write_pdf(Path(sys.argv[1]), sys.argv[2])
