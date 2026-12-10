#!/usr/bin/env bash
set -eu
if [ "$#" -ne 3 ]; then
  echo "Usage: check-remote.sh WORKTREE REMOTE BRANCH" >&2
  exit 2
fi
cd -- "$1"
remote=$2
ref=refs/heads/$3
git check-ref-format "$ref"
git remote get-url -- "$remote" >/dev/null
head=$(git rev-parse --verify HEAD)
changes=$(git status --porcelain=v1 -uall --ignore-submodules=none)
if [ -n "$changes" ]; then
  echo "Local changes present" >&2
  exit 1
fi
line=$(git ls-remote --exit-code --heads -- "$remote" "$ref")
tip=${line%%$'\t'*}
git --no-replace-objects merge-base --is-ancestor "$head" "$tip" || {
  echo "Remote ancestry unverified" >&2
  exit 1
}
printf 'HEAD=%s %s/%s=%s\n' "$head" "$remote" "$3" "$tip"
