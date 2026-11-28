"""Apply every seeded defect to a clean tree and confirm the offline suite fails.

Run from a clean checkout of ci-experiment (Linux, macOS or Windows):

    python experiment/scripts/verify_defects.py            # serial
    python experiment/scripts/verify_defects.py --xdist    # pytest -n auto
    python experiment/scripts/verify_defects.py --only M11 M12

Writes experiment/defects/verification.csv with, per defect, how many offline
tests ran and how many failed. Exits 1 if any patch does not apply or leaves
the offline suite green (such a defect cannot tell the CI configs apart).
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFECTS = ROOT / "experiment" / "defects"


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def junit_counts(path: Path) -> tuple[int, list[str]]:
    """(tests run, ids of failed/errored tests) from a pytest JUnit file."""
    ran, failed = 0, []
    for case in ET.parse(path).getroot().iter("testcase"):
        if case.find("skipped") is not None:
            continue
        ran += 1
        if case.find("failure") is not None or case.find("error") is not None:
            failed.append(f"{case.get('classname')}::{case.get('name')}")
    return ran, failed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xdist", action="store_true", help="run pytest with -n auto")
    ap.add_argument("--only", nargs="*", help="defect ids to check (default: all)")
    opts = ap.parse_args()

    if git("diff", "--quiet", "--", "mlbstatsapi").returncode != 0:
        raise SystemExit("mlbstatsapi/ has uncommitted changes; verify from a clean tree")

    patches = sorted((DEFECTS / "real").glob("*.patch")) + sorted((DEFECTS / "mutants").glob("M*.patch"))
    rows, bad = [], []
    for patch in patches:
        defect_id = patch.stem.split("-")[0]
        if opts.only and defect_id not in opts.only:
            continue
        rel = patch.relative_to(ROOT).as_posix()
        row = {"defect_id": defect_id, "patch": rel, "applies": "no",
               "offline_tests_run": "", "offline_tests_failing": "", "first_failing_tests": ""}
        if git("apply", "--check", rel).returncode != 0:
            bad.append(f"{defect_id}: patch does not apply")
            rows.append(row)
            continue
        git("apply", rel)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                xml = Path(tmp) / "junit.xml"
                cmd = [sys.executable, "-m", "pytest", "tests/", "--ignore=tests/external_tests",
                       "-p", "no:cacheprovider", "-q", "--tb=no", f"--junitxml={xml}"]
                if opts.xdist:
                    cmd += ["-n", "auto"]
                subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
                ran, failed = junit_counts(xml) if xml.exists() else (0, [])
        finally:
            git("apply", "-R", rel)
        row.update(applies="yes", offline_tests_run=ran, offline_tests_failing=len(failed),
                   first_failing_tests=" | ".join(sorted(failed)[:3]))
        rows.append(row)
        print(f"{defect_id}: {len(failed)} of {ran} offline tests fail", flush=True)
        if not failed:
            bad.append(f"{defect_id}: offline suite stays green")

    out = DEFECTS / "verification.csv"
    if opts.only and out.exists():  # keep rows for defects not re-checked
        with open(out, newline="", encoding="utf-8") as f:
            kept = [r for r in csv.DictReader(f) if r["defect_id"] not in opts.only]
        rows = sorted(kept + rows, key=lambda r: r["patch"])
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["defect_id"])
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} defects to {out.relative_to(ROOT)}")
    if bad:
        raise SystemExit("unusable defects:\n  " + "\n  ".join(bad))


if __name__ == "__main__":
    main()
