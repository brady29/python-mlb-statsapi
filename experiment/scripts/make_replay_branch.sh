#!/usr/bin/env bash
# Builds replay/last-N: the last N commits before v1.1.1, each with the
# experiment files added.
#   make_replay_branch.sh 30          build locally
#   make_replay_branch.sh 30 --push   push one commit at a time
# Look at: --push starts every pipeline once per commit (N x 6 runs).
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
n=${1:-10}
push=${2:-}
base=ci-experiment
tag=v1.1.1
branch="replay/last-$n"

mapfile -t commits < <(git rev-list --no-merges --topo-order --reverse -n "$n" "$tag" | tr -d '\r')
[ "${#commits[@]}" -eq "$n" ] || { echo "only ${#commits[@]} commits available" >&2; exit 1; }

tmp_index=$(mktemp)
trap 'rm -f "$tmp_index"' EXIT

parent=$(git rev-parse "${commits[0]}^")   # upstream parent
start=$parent
i=0
for c in "${commits[@]}"; do
  i=$((i + 1))
  tree=$(
    export GIT_INDEX_FILE="$tmp_index"
    git read-tree "$c"
    git rm -q -r --cached --ignore-unmatch \
      .github/workflows/claude.yml .github/workflows/claude-code-review.yml \
      .github/workflows/docs.yml experiment >/dev/null
    git read-tree --prefix=experiment/ "$base:experiment"
    for wf in $(git ls-tree --name-only "$base:.github/workflows" | grep -E '^(ci-|experiment-)'); do
      git update-index --add --cacheinfo "100644,$(git rev-parse "$base:.github/workflows/$wf"),.github/workflows/$wf"
    done
    git write-tree
  )
  parent=$(
    GIT_AUTHOR_NAME=$(git log -1 --format=%an "$c") \
    GIT_AUTHOR_EMAIL=$(git log -1 --format=%ae "$c") \
    GIT_AUTHOR_DATE=$(git log -1 --format=%aI "$c") \
    GIT_COMMITTER_NAME="CIS4150 replay" \
    GIT_COMMITTER_EMAIL="replay@invalid" \
    GIT_COMMITTER_DATE=$(git log -1 --format=%cI "$c") \
    git commit-tree "$tree" -p "$parent" \
      -m "replay $i/$n: $(git log -1 --format='%h %s' "$c")"
  )
  echo "$i/$n $(git rev-parse --short "$parent") <- $(git log -1 --format='%h %s' "$c")"
done
git branch -q -f "$branch" "$parent"
echo "built $branch ($n commits on top of $(git rev-parse --short "$start"))"

if [ "$push" = "--push" ]; then
  first=1
  for sha in $(git rev-list --reverse "$start..$branch"); do
    if [ "$first" = 1 ]; then
      git push -q -f origin "$sha:refs/heads/$branch"; first=0
    else
      git push -q origin "$sha:refs/heads/$branch"
    fi
    echo "pushed $(git rev-parse --short "$sha")"
    sleep "${REPLAY_DELAY:-20}"
  done
fi
