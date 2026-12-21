"""Duplicate requests for the same document must share one live AI call, not start new ones."""

import threading
import time

from policy_report import config, llm
from policy_report.schemas import PolicyCheckOutput


def test_concurrent_duplicates_make_one_call(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SAVED_DIR", tmp_path)
    monkeypatch.setattr(config, "backend", lambda: "claude_cli")
    calls = []

    def fake_cli(step, output_model, system, content, step_name):
        calls.append(1)
        time.sleep(0.3)  # a slow model call; the duplicates arrive meanwhile
        out = output_model(
            is_insurance_policy=True, policy_type="renters", confidence=0.9, reason="r"
        )
        return out, {"input_tokens": 1, "output_tokens": 1}, 0.01, step.model

    monkeypatch.setattr(llm, "_call_cli", fake_cli)

    results = []

    def request():
        out, stat = llm.structured_call(
            step_name="policy_check", step=config.POLICY_CHECK, output_model=PolicyCheckOutput,
            system="s", content=[{"type": "text", "text": "t"}], doc_sha="ab" * 32,
        )  # fmt: skip
        results.append((out, stat.cached))

    threads = [threading.Thread(target=request) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(calls) == 1, "duplicates must wait for the first call, not start their own"
    assert len(results) == 3 and len({r[0].reason for r in results}) == 1
    assert sorted(r[1] for r in results) == [False, True, True]  # 1 live, 2 reused
