#!/usr/bin/env bash
# deps_graph.sh -- one-shot Python module dependency graph for the backend.
#
# Generates a visualization of which modules in acp-dashboard/ import which
# other modules. Useful as a diagnostic when refactoring or hunting a circular
# import. Not a CI gate -- run it on demand.
#
# Usage:
#   ./scripts/deps_graph.sh              # writes deps_graph.svg in repo root
#   ./scripts/deps_graph.sh out.dot      # writes raw graphviz DOT instead
#
# Requires: pip install pydeps (auto-installed if missing). graphviz `dot`
# is optional -- without it you'll get DOT format output which you can render
# elsewhere (e.g. https://dreampuf.github.io/GraphvizOnline/).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-${REPO_ROOT}/deps_graph.svg}"
TARGET="${REPO_ROOT}/acp-dashboard/app.py"

if [[ ! -f "$TARGET" ]]; then
  echo "FATAL: $TARGET not found." >&2
  exit 2
fi

if ! command -v pydeps >/dev/null 2>&1; then
  echo "pydeps not installed. Installing..."
  python3 -m pip install --quiet --user pydeps
fi

if ! command -v dot >/dev/null 2>&1 && [[ "$OUT" == *.svg || "$OUT" == *.png ]]; then
  echo "WARNING: graphviz 'dot' not on PATH. Switching output to ${OUT%.*}.dot"
  OUT="${OUT%.*}.dot"
fi

echo "Generating dependency graph for $TARGET"
echo "Output: $OUT"

pydeps "$TARGET" \
  --max-bacon=3 \
  --cluster \
  --rmprefix=acp-dashboard. \
  -o "$OUT" \
  --no-show \
  --noise-level=10

echo "Done. Open $OUT to inspect."
