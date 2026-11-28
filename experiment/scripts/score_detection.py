"""Which pipelines caught which seeded defects.

    python experiment/scripts/score_detection.py --repo <owner>/python-mlb-statsapi

Look at: only offline tests count, so a flaky live test never counts as a
catch. A defect run more than once counts only if every run caught it.
"""

from __future__ import annotations

import argparse
import csv
import subprocess
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def junit_counts(files: list[Path]) -> dict[str, int]:
    c = {"tests_run": 0, "offline_run": 0, "offline_failed": 0, "live_failed": 0}
    for path in files:
        for case in ET.parse(path).getroot().iter("testcase"):
            if case.find("skipped") is not None:
                continue
            live = "external_tests" in (case.get("classname") or "") + (case.get("file") or "")
            failed = case.find("failure") is not None or case.find("error") is not None
            c["tests_run"] += 1
            c["offline_run"] += not live
            c["offline_failed"] += failed and not live
            c["live_failed"] += failed and live
    return c


def testmon_db(run_dir: Path) -> str:
    for path in run_dir.rglob("selection.txt"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("testmon_db="):
                return line.split("=", 1)[1]
    return ""


def defect_sort_key(defect_id: str) -> tuple[str, int]:
    prefix = defect_id.rstrip("0123456789")
    return prefix, int(defect_id[len(prefix):] or 0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="owner/name of the fork")
    ap.add_argument("--runs", default="experiment/results/runs.csv")
    ap.add_argument("--artifacts", default="experiment/results/artifacts",
                    help="download cache (git-ignored); delete it to re-download")
    opts = ap.parse_args()

    with open(opts.runs, newline="", encoding="utf-8") as f:
        runs = [r for r in csv.DictReader(f) if r["branch"].startswith("defect/")]

    rows = []
    for run in runs:
        run_dir = Path(opts.artifacts) / run["run_id"]
        if not run_dir.exists():
            got = subprocess.run(
                ["gh", "run", "download", run["run_id"], "--repo", opts.repo, "--dir", str(run_dir)],
                capture_output=True, text=True,
            )
            if got.returncode != 0:
                print(f"run {run['run_id']}: no artifact ({got.stderr.strip().splitlines()[-1:] or ''})")
        counts = junit_counts(sorted(run_dir.rglob("junit-*.xml"))) if run_dir.exists() else {}
        rows.append({
            "defect_id": run["branch"].split("/", 1)[1],
            "config": run["config"],
            "run_id": run["run_id"],
            "event": run["event"],
            "conclusion": run["conclusion"],
            "detected": int(counts.get("offline_failed", 0) > 0) if counts else "",
            **{k: counts.get(k, "") for k in ("tests_run", "offline_run", "offline_failed", "live_failed")},
            "testmon_db": testmon_db(run_dir) if run_dir.exists() else "",
            "test_s": run.get("test_s", ""),
            "ttff_s": run.get("ttff_s", ""),
        })

    out_dir = Path(opts.runs).parent
    rows.sort(key=lambda r: (defect_sort_key(r["defect_id"]), r["config"], r["run_id"]))
    with open(out_dir / "detection.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["defect_id"])
        w.writeheader()
        w.writerows(rows)

    cell: dict[tuple[str, str], list[int]] = defaultdict(list)
    for r in rows:
        if r["detected"] != "":
            cell[(r["defect_id"], r["config"])].append(r["detected"])
    configs = sorted({c for _, c in cell})
    defects = sorted({d for d, _ in cell}, key=defect_sort_key)
    with open(out_dir / "detection_matrix.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["defect_id", *configs])
        for d in defects:
            w.writerow([d, *[min(cell[(d, c)]) if (d, c) in cell else "" for c in configs]])
        w.writerow(["DETECTED", *[sum(min(cell[(d, c)]) for d in defects if (d, c) in cell) for c in configs]])
        w.writerow(["RUN", *[sum((d, c) in cell for d in defects) for c in configs]])
    print(f"scored {len(rows)} runs: {len(defects)} defects x {len(configs)} configs -> {out_dir}/detection_matrix.csv")
    for c in configs:
        caught = sum(min(cell[(d, c)]) for d in defects if (d, c) in cell)
        print(f"  {c:<18} caught {caught} of {sum((d, c) in cell for d in defects)}")


if __name__ == "__main__":
    main()
