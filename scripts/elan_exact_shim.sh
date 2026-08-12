#!/usr/bin/env bash
set -euo pipefail

test "${1:-}" = "run"
test "${2:-}" = "leanprover/lean4:v4.30.0-rc2"
test "${3:-}" = "lean"
test -n "${VEYRA_EXACT_LEAN_BIN:-}"
shift 3
exec "$VEYRA_EXACT_LEAN_BIN" "$@"
