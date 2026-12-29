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
uv run python -m evaluation.run --check
uv run python -m evaluation.rehearsal
sed -n 's/.*{ split: \(.*\), versions: \(.*\) }/\1 \2/p' .github/workflows/ci.yml |
  while read -r split old new; do
    uv run python -m evaluation.compare "$old" "$new" --split "$split" --check </dev/null
  done
uv run python -m evaluation.checks --check
echo "All checks passed."
