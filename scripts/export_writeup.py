"""Export docs/WRITEUP.md to a PDF (the written submission).

Uses the PDF library the project already depends on (PyMuPDF) plus the `markdown` package, which is
a one-off tool, not a project dependency:

    uv run --with markdown python scripts/export_writeup.py [--pt 10] [--margin 50]

Prints the page count (the brief allows up to 4) and how many clickable links the PDF has.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import markdown
import pymupdf

ROOT = Path(__file__).resolve().parents[1]

CSS = """
body { font-family: sans-serif; font-size: %(pt)spt; line-height: 1.32; color: #111; }
h1 { font-size: 19pt; margin: 0 0 4pt 0; }
h2 { font-size: 13pt; margin: 11pt 0 3pt 0; color: #1a3a6b; }
p { margin: 0 0 5pt 0; }
ul, ol { margin: 0 0 5pt 0; }
li { margin-bottom: 2pt; }
a { color: #1a56b0; }
table { border-collapse: collapse; margin: 4pt 0 6pt 0; }
th { background-color: #e8edf5; text-align: left; font-size: %(small)spt; padding: 3pt 5pt; border: 1px solid #99a; }
td { font-size: %(small)spt; padding: 3pt 5pt; border: 1px solid #99a; vertical-align: top; }
"""


def build(md_path: Path, out: Path, pt: float, margin: float) -> int:
    html = markdown.markdown(md_path.read_text(), extensions=["tables", "sane_lists"])
    css = CSS % {"pt": pt, "small": round(pt - 1.2, 1)}
    story = pymupdf.Story(html=f"<html><body>{html}</body></html>", user_css=css)
    page = pymupdf.paper_rect("letter")
    where = page + (margin, margin, -margin, -margin - 8)
    writer = pymupdf.DocumentWriter(str(out))
    more, pages = True, 0
    links: list[tuple[int, pymupdf.Rect, str]] = []  # (page index, box, url): the writer does not
    # turn <a href> into clickable PDF links by itself, so record each link word's box and add them after.

    def record(pos) -> None:
        if pos.href:
            links.append((pos.page_index, pymupdf.Rect(pos.rect), pos.href))

    while more:
        dev = writer.begin_page(page)
        more, _ = story.place(where)
        story.element_positions(record, {"page_index": pages})
        story.draw(dev)
        writer.end_page()
        pages += 1
    writer.close()
    doc = pymupdf.open(out)
    merged: list[tuple[int, pymupdf.Rect, str]] = []
    for pi, rect, href in links:  # one box per line of a link, not one per word
        last = merged[-1] if merged else None
        if (
            last
            and last[0] == pi
            and last[2] == href
            and abs(last[1].y0 - rect.y0) < 1
            and rect.x0 - last[1].x1 < 6
        ):
            merged[-1] = (pi, last[1] | rect, href)
        else:
            merged.append((pi, rect, href))
    for pi, rect, href in merged:
        doc[pi].insert_link({"kind": pymupdf.LINK_URI, "from": rect, "uri": href})
    for p in doc:  # page numbers
        p.insert_text((page.width / 2 - 22, page.height - 22), f"Page {p.number + 1} of {len(doc)}",
                      fontsize=7.5, color=(0.45, 0.45, 0.45))  # fmt: skip
    doc.set_metadata(
        {"title": "Policy Coverage Report: case study write-up", "author": "Aishvarya Salvi"}
    )
    doc.saveIncr()
    return pages


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pt", type=float, default=10.0)
    ap.add_argument("--margin", type=float, default=50.0)
    ap.add_argument("--out", default=str(ROOT / "docs" / "Policy-Coverage-Report-Writeup.pdf"))
    a = ap.parse_args()
    n = build(ROOT / "docs" / "WRITEUP.md", Path(a.out), a.pt, a.margin)
    n_links = sum(len(p.get_links()) for p in pymupdf.open(a.out))
    print(f"{a.out}: {n} page(s) at {a.pt}pt, margin {a.margin}pt, {n_links} clickable link(s)")
