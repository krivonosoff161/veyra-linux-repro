#!/usr/bin/env bash
set -euo pipefail

expected_remote="https://github.com/Justsomebuddy/veyra.git"
expected_sha="${TARGET_SHA:?TARGET_SHA is required}"
expected_problem_blob="${PROBLEM_BLOB:?PROBLEM_BLOB is required}"
workflow_sha="${GITHUB_SHA:?GITHUB_SHA is required}"
run_id="${GITHUB_RUN_ID:?GITHUB_RUN_ID is required}"
problem_file="vam/native/tests/observer_worker_replay.rs"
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
actual_problem_blob="$(git -C "$source_dir" rev-parse "HEAD:$problem_file")"

test "$actual_remote" = "$expected_remote"
test "$actual_sha" = "$expected_sha"
test -z "$dirty"
test "$actual_problem_blob" = "$expected_problem_blob"

SOURCE_DIR="$source_dir" IDENTITY_JSON="$identity_json" \
EXPECTED_REMOTE="$expected_remote" EXPECTED_SHA="$expected_sha" \
ACTUAL_REMOTE="$actual_remote" ACTUAL_SHA="$actual_sha" \
ACTUAL_PROBLEM_BLOB="$actual_problem_blob" WORKFLOW_SHA="$workflow_sha" \
RUN_ID="$run_id" python3 - <<'PY'
import json
import os
import subprocess
from pathlib import Path

source = Path(os.environ["SOURCE_DIR"])
payload = {
    "schema": "veyra.stage6.upstream-identity.v2",
    "expected_remote": os.environ["EXPECTED_REMOTE"],
    "actual_remote": os.environ["ACTUAL_REMOTE"],
    "expected_sha": os.environ["EXPECTED_SHA"],
    "actual_sha": os.environ["ACTUAL_SHA"],
    "problem_file": "vam/native/tests/observer_worker_replay.rs",
    "problem_blob": os.environ["ACTUAL_PROBLEM_BLOB"],
    "workflow_sha": os.environ["WORKFLOW_SHA"],
    "run_id": os.environ["RUN_ID"],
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
