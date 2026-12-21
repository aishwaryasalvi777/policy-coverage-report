"""Pre-load the saved AI reports for the bundled samples, so a fresh server's "Your reports" list
is not empty. Offline only: reads saved results, never calls any AI. Safe to run on every start."""

from __future__ import annotations

from policy_report import config, pipeline

SAMPLES = ["lemonade_renters_2.0.pdf", "allstate_ap5_renters.pdf", "synthetic_renters.pdf"]


def main() -> None:
    config.FORCE_OFFLINE.set(True)
    for name in SAMPLES:
        path = config.SAMPLES_DIR / name
        if not path.exists():
            print(f"skip {name}: not downloaded")
            continue
        ev = pipeline.run_to_end(path, engine="ai")
        print(f"{name:<28} {ev.get('type')}")


if __name__ == "__main__":
    main()
