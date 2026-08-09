#!/usr/bin/env bash
set -euo pipefail

expected_remote="https://github.com/Justsomebuddy/veyra.git"
expected_sha="d86008efe115c90fa8c5b41b7ab0255f57421639"
source_dir="${1:?source directory required}"
identity_json="${2:?identity output required}"

test ! -e "$source_dir"
mkdir -p "$source_dir"
git -C "$source_dir" init --quiet
git -C "$source_dir" remote add origin "$expected_remote"
git -C "$source_dir" fetch --quiet --depth=1 origin "$expected_sha"
git -C "$source_dir" checkout --quiet --detach FETCH_HEAD

actual_remote="$(git -C "$source_dir" remote get-url origin)"
actual_sha="$(git -C "$source_dir" rev-parse HEAD)"
dirty="$(git -C "$source_dir" status --porcelain)"

test "$actual_remote" = "$expected_remote"
test "$actual_sha" = "$expected_sha"
test -z "$dirty"

SOURCE_DIR="$source_dir" IDENTITY_JSON="$identity_json" \
EXPECTED_REMOTE="$expected_remote" EXPECTED_SHA="$expected_sha" \
ACTUAL_REMOTE="$actual_remote" ACTUAL_SHA="$actual_sha" python3 - <<'PY'
import json
import os
import subprocess
from pathlib import Path

source = Path(os.environ["SOURCE_DIR"])
payload = {
    "expected_remote": os.environ["EXPECTED_REMOTE"],
    "actual_remote": os.environ["ACTUAL_REMOTE"],
    "expected_sha": os.environ["EXPECTED_SHA"],
    "actual_sha": os.environ["ACTUAL_SHA"],
    "dirty": False,
    "commit_timestamp": subprocess.run(
        ["git", "-C", str(source), "show", "-s", "--format=%cI", "HEAD"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout.strip(),
}
Path(os.environ["IDENTITY_JSON"]).write_text(
    json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
PY
