#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

REPORTS = (
    "POST_FIX_PYTHON_VALIDATION.json",
    "RUN_ENVIRONMENT_POST_FIX_PYTHON.json",
    "POST_FIX_RUST_VALIDATION.json",
    "RUN_ENVIRONMENT_POST_FIX_RUST.json",
    "PATCH_MANIFEST.json",
)
IDENTITIES = (
    "UPSTREAM_IDENTITY_POST_FIX_PYTHON.json",
    "UPSTREAM_IDENTITY_POST_FIX_RUST.json",
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--collected", type=Path, required=True)
    parser.add_argument("--target-sha", required=True)
    parser.add_argument("--patch-commit", required=True)
    parser.add_argument("--patch-tree", required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    args.collected.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    payloads: dict[str, dict[str, object]] = {}
    for name in REPORTS:
        matches = list(args.inputs.rglob(name))
        if len(matches) != 1:
            errors.append(f"{name}: expected exactly one file, found {len(matches)}")
            continue
        data = json.loads(matches[0].read_text(encoding="utf-8"))
        if data.get("target_sha") != args.target_sha:
            errors.append(f"{name}: target_sha mismatch")
        if data.get("workflow_sha") != args.workflow_sha:
            errors.append(f"{name}: workflow_sha mismatch")
        if str(data.get("run_id")) != str(args.run_id):
            errors.append(f"{name}: run_id mismatch")
        if data.get("source_dirty_after") is True:
            errors.append(f"{name}: fetched upstream became dirty")
        payloads[name] = data
        shutil.copy2(matches[0], args.collected / name)
    for name in IDENTITIES:
        matches = list(args.inputs.rglob(name))
        if len(matches) != 1:
            errors.append(f"{name}: expected exactly one file, found {len(matches)}")
            continue
        data = json.loads(matches[0].read_text(encoding="utf-8"))
        if data.get("actual_sha") != args.target_sha or data.get("expected_sha") != args.target_sha:
            errors.append(f"{name}: upstream SHA mismatch")
        if data.get("dirty") is not False:
            errors.append(f"{name}: upstream checkout dirty")
        shutil.copy2(matches[0], args.collected / name)
    if errors:
        (args.collected / "POST_FIX_ASSEMBLY_ERRORS.json").write_text(
            json.dumps(errors, indent=2) + "\n", encoding="utf-8"
        )
        return 2
    patch = payloads["PATCH_MANIFEST.json"]
    if patch.get("declared_local_patch_commit") != args.patch_commit:
        errors.append("patch commit mismatch")
    if patch.get("expected_patch_tree") != args.patch_tree or patch.get("actual_patch_tree") != args.patch_tree:
        errors.append("patch tree mismatch")
    if patch.get("tree_verified") is not True:
        errors.append("patch tree not verified")
    python = payloads["POST_FIX_PYTHON_VALIDATION.json"]
    rust = payloads["POST_FIX_RUST_VALIDATION.json"]
    if python.get("overall") != "PASS":
        errors.append("Python producer did not pass")
    if rust.get("overall") != "PASS":
        errors.append("Rust producer did not pass")
    if rust.get("decision") != "CONFIRMED_AND_REPAIRED":
        errors.append("Rust decision is not CONFIRMED_AND_REPAIRED")
    if errors:
        (args.collected / "POST_FIX_ASSEMBLY_ERRORS.json").write_text(
            json.dumps(errors, indent=2) + "\n", encoding="utf-8"
        )
        return 2
    py_results = python["results"]
    rs_results = rust["results"]
    lines = [
        "# Stage 6 post-fix Linux validation",
        "",
        f"- upstream SHA: `{args.target_sha}`",
        f"- technical workflow SHA: `{args.workflow_sha}`",
        f"- run ID: `{args.run_id}`",
        f"- local patch commit: `{args.patch_commit}`",
        f"- verified patch tree: `{args.patch_tree}`",
        "- evidence status: `COMPLETE / PASS`",
        "- decision: `CONFIRMED_AND_REPAIRED`",
        "",
        "## Python workflow-defect closure",
        "",
        f"- certificate entrypoint: `{py_results['certificate_entrypoint']['status']}`",
        f"- certificate decomposition: `{py_results['certificate_decomposition']['status']}`",
        f"- pytest collection: `{py_results['pytest_collection']['status']}`",
        f"- unrestricted pytest: `{py_results['unrestricted_python_pytest']['status']}`",
        "",
        "## Rust defect and repair",
        "",
        f"- current-upstream defect reproduction: `{rs_results['current_upstream_defect']['status']}` (two independent clean exports)",
        f"- repair validation: `{rs_results['rust_repair']['status']}`",
        f"- 11 focused targets: `{rs_results['focused_11_targets']['status']}`",
        f"- full all-targets: `{rs_results['full_all_targets']['status']}`",
        f"- Rust 1.95 gate: `{rs_results['rust_1_95_gate']['status']}`",
        f"- declared MSRV gate: `{rs_results['declared_msrv_gate']['status']}`",
        f"- order independence: `{rs_results['order_independence']['status']}`",
        "",
        "Exact commands, exit codes, bounded sanitized outputs, first causal exceptions, and environment versions are in the producer JSON files.",
        "No upstream commit, push, PR, issue, comment, or source archive was produced by the workflow.",
        "",
    ]
    (args.collected / "POST_FIX_LINUX_REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    hashes: list[str] = []
    for path in sorted(args.collected.iterdir(), key=lambda item: item.name):
        if path.is_file() and path.name != "ARTIFACT_SHA256SUMS.txt":
            hashes.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}")
    (args.collected / "ARTIFACT_SHA256SUMS.txt").write_text("\n".join(hashes) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
