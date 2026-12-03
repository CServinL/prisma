#!/usr/bin/env bash
# Regenerate all architecture diagrams. Run from the repo root:
#   bash docs/dev/diagrams/gen.sh
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
rm -f docs/dev/diagrams/*.html
for f in docs/dev/diagrams/*.py; do
    .venv/bin/python "$f"
done
echo "done"
