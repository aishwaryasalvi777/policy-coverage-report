"""Re-key saved AI results after a sample PDF was rebuilt (its bytes changed, so its hash did).

Saved results are named after the SHA-256 of the PDF's bytes. A rebuilt PDF has the same text but
different bytes, which silently orphans its saved results. This tool moves them to the new hash,
but ONLY after proving they still apply:
  * every saved extraction item must still verify against the new PDF (0 dropped, same count), and
  * every saved Q&A answer must have been made from exactly the items the new PDF verifies to.
Anything that fails these checks is left alone and reported.

usage: uv run python scripts/rekey_saved.py <old_sha_prefix> <pdf>
       e.g. uv run python scripts/rekey_saved.py c836cd8bb9f7 samples/synthetic_renters.pdf
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from policy_report import config, llm, qa
from policy_report.pdf_reader import read_pdf
from policy_report.schemas import ExtractionOutput
from policy_report.verifier import verify_items

STEPS = {"policy_check": config.POLICY_CHECK, "extraction": config.EXTRACTION, "qa": config.QA}


def main(old_prefix: str, pdf: Path) -> int:
    new_sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    if new_sha[:12] == old_prefix:
        print("Hash unchanged: nothing to do.")
        return 0
    files = sorted(config.SAVED_DIR.glob(f"{old_prefix}_*.json"))
    if not files:
        print(f"No saved results under {old_prefix}.")
        return 1

    # 1. prove the saved extraction still verifies against the new bytes
    doc = read_pdf(pdf)
    items = None
    for f in files:
        d = json.loads(f.read_text())
        if d["step"] == "extraction":
            out = ExtractionOutput.model_validate(d["output"])
            items, dropped = verify_items(out.items, doc)
            if dropped or len(items) != len(out.items):
                print(f"STOP: {len(dropped)} saved item(s) no longer verify against the new PDF.")
                return 2
            print(f"extraction: all {len(items)} saved items verify against the new PDF")

    # 2. re-key each file
    moved = skipped = 0
    for f in files:
        d = json.loads(f.read_text())
        step = STEPS[d["step"]]
        extra = d["extra_key"]
        if d["step"] == "qa":
            fp = extra.split("|items:")[-1]
            if items is None or qa.items_fingerprint(items) != fp:
                print(f"skip  {f.name}: answer was made from different items")
                skipped += 1
                continue
        new_key = llm.cache_key(new_sha, step, extra)
        d["key"] = new_key
        dest = config.SAVED_DIR / f"{new_key}.json"
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False))
        tmp.replace(dest)
        f.unlink()
        moved += 1
    print(f"re-keyed {moved} file(s) {old_prefix} → {new_sha[:12]}; skipped {skipped}")
    return 0 if skipped == 0 else 3


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
