"""Generate synthetic, zero-PII demo materials for local smoke tests and examples."""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
import pymupdf


ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = ROOT / "examples" / "demo_materials"


def build_lecture_pdf(path: Path) -> None:
    doc = pymupdf.open()
    pages = [
        (
            "Lecture 01: Faraday's Law & Lenz's Law\n\n"
            "1. Magnetic Flux: Phi_B = integral(B . dA)\n"
            "2. Induced EMF: E = -d(Phi_B)/dt\n"
            "3. Physical meaning: induced current opposes flux change.\n"
        ),
        (
            "Lecture 01 (Page 2): Motional EMF & Eddy Currents\n\n"
            "Conducting rod moving perpendicular to uniform B field:\n"
            "E = B * L * v\n"
            "Energy conservation matches mechanical work against magnetic drag.\n"
        ),
        (
            "Lecture 01 (Page 3): Self-Inductance & Energy\n\n"
            "Magnetic field energy stored in an inductor:\n"
            "U_L = 0.5 * L * I^2\n"
            "Magnetic energy density: u_m = B^2 / (2 * mu_0).\n"
        ),
    ]
    for content in pages:
        page = doc.new_page(width=595, height=842)
        page.insert_text((54, 72), content, fontsize=13)
    doc.save(path)


def build_scanned_pdf(path: Path) -> None:
    """Render rasterized pages with zero embedded text layer to exercise Vision OCR."""
    src = pymupdf.open()
    p1 = src.new_page(width=595, height=420)
    p1.insert_text(
        (48, 80),
        "Practice Problem 1 (Scanned Fixture)\n"
        "Keyword: Faraday Conservation Demo\n"
        "Compute the induced electromotive force when B(t) = B0 * cos(omega * t).",
        fontsize=15,
    )
    p2 = src.new_page(width=595, height=420)
    p2.insert_text(
        (48, 80),
        "Practice Problem 2 (Scanned Fixture)\n"
        "Verify Lenz rule direction for a loop leaving a solenoid.",
        fontsize=15,
    )

    scanned = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=200, alpha=False)
        out_page = scanned.new_page(width=page.rect.width, height=page.rect.height)
        out_page.insert_image(out_page.rect, stream=pix.tobytes("png"))
    scanned.save(path)


def build_pptx(path: Path) -> None:
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Electromagnetism Quick Review"
    s1.placeholders[1].text = "Key Equations:\n- Gauss's Law\n- Faraday's Law\n- Ampere-Maxwell Law"

    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Field Energy Comparison"
    table_shape = s2.shapes.add_table(3, 2, 914400, 1800000, 7315200, 1800000)
    rows = [("Domain", "Energy Density"), ("Electric", "0.5 * eps0 * E^2"), ("Magnetic", "B^2 / (2 * mu0)")]
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            table_shape.table.cell(r_idx, c_idx).text = val
    prs.save(path)


def build_markdown(path: Path) -> None:
    path.write_text(
        "# Study Notes: Electromagnetism\n\n"
        "## Core Principle\n"
        "Faraday's law links changing magnetic flux to an induced EMF.\n"
        "Sign convention: see [[Lecture 01 Summary]] (links are kept as plain text).\n\n"
        "## Checklist\n"
        "- Derive U_L = 0.5 * L * I^2\n"
        "- Double-check units on scanned problem sheets with view_pdf_page\n",
        encoding="utf-8",
    )


def main(target: Path = DEMO_DIR) -> None:
    lectures = target / "course" / "lectures"
    exams = target / "course" / "exams"
    notes = target / "notes"
    lectures.mkdir(parents=True, exist_ok=True)
    exams.mkdir(parents=True, exist_ok=True)
    notes.mkdir(parents=True, exist_ok=True)

    build_lecture_pdf(lectures / "01_electromagnetism.pdf")
    build_scanned_pdf(exams / "01_scanned_practice.pdf")
    build_pptx(target / "course" / "summary_slides.pptx")
    build_markdown(notes / "study_notes.md")
    print(f"Generated synthetic demo materials under {target}")


if __name__ == "__main__":
    main()
