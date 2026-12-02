"""Median timings per pipeline, from results/runs.csv.

    python experiment/scripts/summarize_runs.py [--by-branch]

Look at: the n column. A median over one or two runs is not reliable.
CI-D rows are split by testmon_db: "seeded" runs recorded the database in the
job, "cached" runs restored it, so their whole-run times are not comparable.
"""

from __future__ import annotations

import argparse
import csv
import statistics
from collections import defaultdict
from pathlib import Path

METRICS = ["wall_clock_s", "wall_clock_excl_seed_s", "test_s", "ttff_s", "queue_s"]


def spread(values: list[float]) -> dict[str, str]:
    if not values:
        return {"n": "0", "median": "", "min": "", "max": "", "iqr": ""}
    q = statistics.quantiles(values, n=4, method="inclusive") if len(values) > 1 else [values[0]] * 3
    return {"n": str(len(values)), "median": f"{statistics.median(values):.1f}",
            "min": f"{min(values):.0f}", "max": f"{max(values):.0f}", "iqr": f"{q[2] - q[0]:.1f}"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="experiment/results/runs.csv")
    ap.add_argument("--out", default="experiment/results/timing_summary.csv")
    ap.add_argument("--by-branch", action="store_true", help="one row per branch instead of per branch group")
    opts = ap.parse_args()

    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    with open(opts.runs, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            branch = row["branch"]
            db = ""
            if row["config"] == "D-selective":
                db = "seeded" if row.get("seed_s") else "cached"
            groups[(row["config"], branch if opts.by_branch else branch.split("/")[0], db)].append(row)

    fields = ["config", "branch_group", "testmon_db", "runs", "failed_runs"]
    fields += [f"{m}_{k}" for m in METRICS for k in ("n", "median", "min", "max", "iqr")]
    out_rows = []
    for (config, group, db), rows in sorted(groups.items()):
        out = {"config": config, "branch_group": group, "testmon_db": db, "runs": len(rows),
               "failed_runs": sum(r["conclusion"] == "failure" for r in rows)}
        for m in METRICS:
            values = [float(r[m]) for r in rows if r.get(m)]
            out.update({f"{m}_{k}": v for k, v in spread(values).items()})
        out_rows.append(out)

    path = Path(opts.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)
    print(f"wrote {len(out_rows)} rows to {path}")
    for r in out_rows:
        print(f"  {r['config']:<18} {r['branch_group']:<14} {r['testmon_db']:<7} runs={r['runs']:<3} "
              f"wall median={r['wall_clock_s_median'] or '-':>6}s  test median={r['test_s_median'] or '-':>6}s")


if __name__ == "__main__":
    main()
