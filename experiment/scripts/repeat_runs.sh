#!/usr/bin/env bash
# Starts every pipeline N more times on one branch, for median timings.
#   repeat_runs.sh <owner>/<repo> <branch> [N]
# Look at: needs the GitHub CLI logged in with write access.
set -euo pipefail

repo=${1:?usage: repeat_runs.sh <owner>/<repo> <branch> [N]}
ref=${2:?usage: repeat_runs.sh <owner>/<repo> <branch> [N]}
n=${3:-5}

for round in $(seq 1 "$n"); do
  for wf in ci-a-baseline.yml ci-b-cached-parallel.yml ci-b1-cached.yml \
            ci-b2-parallel.yml ci-c-staged.yml ci-d-selective.yml; do
    gh workflow run "$wf" --repo "$repo" --ref "$ref"
  done
  echo "round $round/$n started on $ref"
  if [ "$round" -lt "$n" ]; then sleep "${REPEAT_DELAY:-30}"; fi
done
