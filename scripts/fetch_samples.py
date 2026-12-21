"""Download the public sample policies.

* Lemonade Policy 2.0 renters text (GNU FDL) → samples/source/  (committed; then make_samples.py)
* Allstate AP5 renters policy "Sample Document", published by the Nevada Division of Insurance
  → samples/allstate_ap5_renters.pdf  (NOT committed: copyright unclear, so each user fetches it
  from the regulator's public URL)
"""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Saved AI results are keyed by the PDF's bytes. This is the Allstate file they were made on.
ALLSTATE_SHA256 = "ba61839898a236275d6713121f0aae2f8d10c73aac865a1acf62d3aa6e713af5"
FILES = {
    ROOT
    / "samples/source/lemonade_renters.md": "https://raw.githubusercontent.com/lemonade-hq/policy-2.0/master/renters.md",
    ROOT
    / "samples/source/LEMONADE_LICENSE.md": "https://raw.githubusercontent.com/lemonade-hq/policy-2.0/master/LICENSE.md",
    ROOT
    / "samples/allstate_ap5_renters.pdf": "https://doi.nv.gov/uploadedfiles/doinvgov/_public-documents/Consumers/Home/Allstate/Allstate_AP5.pdf",
}


def main() -> None:
    for dest, url in FILES.items():
        if dest.exists():
            print(f"have  {dest.relative_to(ROOT)}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "policy-report-sample-fetch"})
        with urllib.request.urlopen(req, timeout=60) as r:
            dest.write_bytes(r.read())
        print(f"got   {dest.relative_to(ROOT)}  ({dest.stat().st_size:,} bytes)")
    check_allstate()


def check_allstate() -> None:
    f = ROOT / "samples/allstate_ap5_renters.pdf"
    if f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() != ALLSTATE_SHA256:
        print(
            "note: the Allstate PDF differs from the one the saved AI result was made on (the "
            "regulator may have updated it). It will be analysed fresh: Basic offline, or a new "
            "AI read in Live mode."
        )


if __name__ == "__main__":
    main()
