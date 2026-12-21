"""Build the sample PDFs in samples/ (builds only missing ones; --force rebuilds, see main()).

  synthetic_renters.pdf        fictional policy with a known answer key   (labelled synthetic)
  lemonade_renters_2.0.pdf     Lemonade Policy 2.0, rendered from samples/source/lemonade_renters.md
                               (GNU Free Documentation License — see samples/source/LEMONADE_LICENSE.md)
  not_a_policy_menu.pdf        hard case: no insurance wording → refused by the free keyword check
  not_a_policy_flyer.pdf       hard case: insurance *marketing* → passes keywords, refused by the AI check
  invalid_scanned.pdf          hard case: image only, no text layer → refused before any AI call

The Allstate AP5 sample policy is downloaded separately by scripts/fetch_samples.py.
"""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).parent))
from samples_content import FLYER_HTML, MENU_HTML, SYNTHETIC_POLICY_HTML

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
CSS = """
body { font-family: sans-serif; font-size: 10pt; line-height: 1.35; }
h1 { font-size: 16pt; margin-bottom: 4pt; }
h2 { font-size: 12.5pt; margin-top: 12pt; }
h3 { font-size: 11pt; margin-top: 8pt; }
p, li { margin: 3pt 0; }
.banner { font-size: 8pt; color: #a00; font-weight: bold; }
"""


def html_to_pdf(body: str, out: Path, footer: str | None = None) -> None:
    story = pymupdf.Story(html=f"<html><body>{body}</body></html>", user_css=CSS)
    writer = pymupdf.DocumentWriter(str(out))
    mediabox = pymupdf.paper_rect("letter")
    where = mediabox + (54, 54, -54, -60)
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    # page numbers (and an optional footer) so citations have something to point at
    doc = pymupdf.open(out)
    for p in doc:
        text = f"Page {p.number + 1} of {doc.page_count}" + (f"  ·  {footer}" if footer else "")
        p.insert_text((54, mediabox.height - 30), text, fontsize=7, color=(0.4, 0.4, 0.4))
    doc.saveIncr()


def md_to_html(md: str) -> str:
    """Just enough Markdown for the Lemonade policy: headings, bullets, bold, links, images."""
    out, in_list = [], False
    for raw in md.splitlines():
        line = raw.strip()
        line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)  # images
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)  # links -> text
        line = line.replace("\\.", ".")
        esc = html.escape(line)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
        if re.match(r"^[*-]\s+", line):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{re.sub(r'^[*-]\s+', '', esc)}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        m = re.match(r"^(#{1,6})\s+(.*)", esc)
        if m:
            level = min(len(m.group(1)), 3)
            out.append(f"<h{level}>{m.group(2)}</h{level}>")
        elif esc:
            out.append(f"<p>{esc}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def make_scanned(out: Path) -> None:
    """Render a policy-like page to an image and save a PDF containing only that image."""
    src = pymupdf.open()
    page = src.new_page(width=612, height=792)
    page.insert_textbox(
        pymupdf.Rect(54, 54, 558, 738),
        "RENTERS POLICY — SCANNED COPY (SYNTHETIC)\n\nSection 4. Exclusions\nWe do not cover loss "
        "caused by flood, surface water, earthquake or earth movement...\n\n(This page is an image "
        "with no text layer, to test the 'can't read a scan' path.)",
        fontsize=12,
    )
    pix = page.get_pixmap(dpi=110)
    img = pymupdf.open()
    ip = img.new_page(width=612, height=792)
    ip.insert_image(ip.rect, stream=pix.tobytes("png"))
    img.save(out)


def main() -> None:
    """Builds only the sample PDFs that are missing; never overwrites an existing one.

    Rebuilding a PDF changes its bytes (PDF timestamps), and saved AI results are keyed by the
    file's bytes, so a rebuilt sample silently loses its saved AI result. Use --force to rebuild
    anyway; then run scripts/rekey_saved.py (or re-run the AI) to reattach the saved results.
    """
    force = "--force" in sys.argv
    SAMPLES.mkdir(exist_ok=True)

    def want(name: str) -> bool:
        if (SAMPLES / name).exists() and not force:
            print(f"have  {name}")
            return False
        return True

    if want("synthetic_renters.pdf"):
        html_to_pdf(
            SYNTHETIC_POLICY_HTML,
            SAMPLES / "synthetic_renters.pdf",
            footer="SYNTHETIC SAMPLE — not a real policy",
        )
    if want("lemonade_renters_2.0.pdf"):
        lem = SAMPLES / "source" / "lemonade_renters.md"
        if lem.exists():
            note = (
                "<p class='banner'>Lemonade Policy 2.0 (sample renters policy), © Lemonade Inc. "
                "2018, GNU Free Documentation License. Rendered to PDF for this prototype.</p>"
            )
            html_to_pdf(
                note + md_to_html(lem.read_text()),
                SAMPLES / "lemonade_renters_2.0.pdf",
                footer="Lemonade Policy 2.0 (GFDL)",
            )
        else:
            print("skip lemonade: run scripts/fetch_samples.py first")
    if want("not_a_policy_menu.pdf"):
        html_to_pdf(MENU_HTML, SAMPLES / "not_a_policy_menu.pdf")
    if want("not_a_policy_flyer.pdf"):
        html_to_pdf(FLYER_HTML, SAMPLES / "not_a_policy_flyer.pdf")
    if want("invalid_scanned.pdf"):
        make_scanned(SAMPLES / "invalid_scanned.pdf")
    for p in sorted(SAMPLES.glob("*.pdf")):
        print(f"{p.name:<32} {pymupdf.open(p).page_count} page(s)")


if __name__ == "__main__":
    main()
