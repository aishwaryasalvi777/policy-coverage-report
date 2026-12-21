from pathlib import Path

import pytest
from policy_report.pdf_reader import read_pdf
from policy_report.schemas import ExtractedItem

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"


@pytest.fixture(scope="session")
def synthetic_doc():
    return read_pdf(SAMPLES / "synthetic_renters.pdf")


@pytest.fixture(scope="session")
def allstate_doc():
    p = SAMPLES / "allstate_ap5_renters.pdf"
    if not p.exists():
        pytest.skip("run scripts/fetch_samples.py to download the Allstate sample")
    return read_pdf(p)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Tests never call the API or spend money."""
    monkeypatch.setenv("POLICY_REPORT_OFFLINE", "1")


def item(**kw) -> ExtractedItem:
    base = {
        "kind": "exclusion",
        "topic": "flood",
        "title": "t",
        "plain_english": "p",
        "amount": None,
        "deductible": None,
        "page": 1,
        "section": "s",
        "quote": "",
    }
    return ExtractedItem(**(base | kw))
