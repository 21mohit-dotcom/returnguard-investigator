#!/usr/bin/env bash
# The checks that GitHub runs on every push, except the two that start Docker containers.
#   scripts/check.sh quick   style and types only, a few seconds
#   scripts/check.sh         everything (needs Postgres: docker compose up --detach --wait db)
set -euo pipefail
cd "$(dirname "$0")/.."

uv run ruff check .
uv run ruff format --check .
uv run mypy
[ "${1:-}" = quick ] && exit

uv run pytest -q --cov --cov-fail-under=85
# Everything below has a database of its own, so three can run at once. They start a few seconds
# apart, because all of them set up the same database users.
{
  echo "evaluation.run --check"
  echo "evaluation.rehearsal"
  echo "evaluation.checks --check"
  echo "evaluation.learning rules-v2 --check"
  echo "evaluation.learning precedents-v3 --check"
  sed -n 's/.*{ split: \(.*\), versions: \(.*\) }/evaluation.compare \2 --split \1 --check/p' \
    .github/workflows/ci.yml
} | nl | xargs -P 3 -L 1 bash -c '
  sleep $(( $0 < 4 ? $0 * 8 : 0 ))
  EVAL_DB_NAME="check_$0_eval" uv run python -m "$@" >"/tmp/check-$0.txt" 2>&1 &&
    echo "ok      $*" || { echo "FAILED  $*, see /tmp/check-$0.txt"; exit 1; }'
uv run python -m evaluation.reviewers --check >/dev/null
echo "All checks passed."
