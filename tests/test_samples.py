"""The bundled samples must keep working offline, and rebuilding them must never lose results."""

import hashlib
import subprocess
import sys

import pytest
from conftest import ROOT, SAMPLES
from policy_report import extractor, qa
from policy_report.api import QUESTIONS
from policy_report.pdf_reader import read_pdf
from policy_report.verifier import verify_items

AI_SAMPLES = ["synthetic_renters.pdf", "lemonade_renters_2.0.pdf", "allstate_ap5_renters.pdf"]


@pytest.mark.parametrize("name", AI_SAMPLES)
def test_every_ai_sample_has_saved_results_that_still_verify(name):
    """Saved AI results are keyed by the PDF's bytes: if a sample changes, this fails loudly
    instead of Offline mode quietly falling back to Basic."""
    path = SAMPLES / name
    if not path.exists():
        pytest.skip("run scripts/fetch_samples.py to download this sample")
    doc = read_pdf(path)
    if not extractor.has_saved(doc):
        pytest.fail(
            f"{name} has no saved AI result under its current bytes ({doc.sha256[:12]}). "
            "If the PDF was rebuilt, run scripts/rekey_saved.py <old_hash> <pdf>."
        )
    out, _ = extractor.extract(doc)
    items, dropped = verify_items(out.items, doc)
    assert items and not dropped, f"{len(dropped)} saved item(s) no longer verify"
    for q in QUESTIONS:
        assert qa.has_saved_answer(q, items, doc.sha256), f"no saved answer for: {q}"


def test_make_samples_never_overwrites_existing_pdfs():
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in SAMPLES.glob("*.pdf")}
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "make_samples.py")],
        check=True, capture_output=True, cwd=ROOT,
    )  # fmt: skip
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in SAMPLES.glob("*.pdf")}
    assert before == after, "make_samples.py changed an existing sample (it would orphan saved AI)"
