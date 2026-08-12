#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

TARGET = "742dae6a43a1e81d673332c32e006d84dbf2ae82"
REQUIRED = (
    "PYTHON_CAUSAL_DIAGNOSTIC.json",
    "RUN_ENVIRONMENT_DIAGNOSTIC_PYTHON.json",
    "RUST_CAUSAL_DIAGNOSTIC.json",
    "RUN_ENVIRONMENT_DIAGNOSTIC_RUST.json",
)
IDENTITIES = (
    "UPSTREAM_IDENTITY_DIAGNOSTIC_PYTHON.json",
    "UPSTREAM_IDENTITY_DIAGNOSTIC_RUST.json",
)
EXPECTED_DIAGNOSES = {
    "certificate_entrypoint",
    "unrestricted_python_pytest",
    "rust_full_all_targets",
    "rust_11_focused_targets",
}
ALLOWED = {
    "PROJECT_DEFECT",
    "WORKFLOW_DEFECT",
    "TOOLCHAIN_FAILURE",
    "ENVIRONMENT_FAILURE",
    "EXPECTED_NEGATIVE_RESULT",
    "CROSS_LANGUAGE_DRIFT",
    "PROOF_GAP",
    "UNKNOWN",
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--collected", type=Path, required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    args.collected.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    payloads: dict[str, dict[str, object]] = {}
    for name in REQUIRED:
        matches = list(args.inputs.rglob(name))
        if len(matches) != 1:
            errors.append(f"{name}: expected exactly one file, found {len(matches)}")
            continue
        data = json.loads(matches[0].read_text())
        if data.get("target_sha") != TARGET:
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
        data = json.loads(matches[0].read_text())
        if data.get("actual_sha") != TARGET or data.get("expected_sha") != TARGET or data.get("dirty") is not False:
            errors.append(f"{name}: upstream identity mismatch")
        shutil.copy2(matches[0], args.collected / name)
    if errors:
        (args.collected / "DIAGNOSTIC_ASSEMBLY_ERRORS.json").write_text(json.dumps(errors, indent=2) + "\n")
        return 2

    python_diagnoses = payloads["PYTHON_CAUSAL_DIAGNOSTIC.json"]["diagnoses"]
    rust_diagnoses = payloads["RUST_CAUSAL_DIAGNOSTIC.json"]["diagnoses"]
    diagnoses = python_diagnoses | rust_diagnoses
    if set(diagnoses) != EXPECTED_DIAGNOSES:
        errors.append(f"diagnostic keys mismatch: {sorted(diagnoses)}")
    for name, row in diagnoses.items():
        if row.get("classification") not in ALLOWED:
            errors.append(f"{name}: invalid classification")
    if errors:
        (args.collected / "DIAGNOSTIC_ASSEMBLY_ERRORS.json").write_text(json.dumps(errors, indent=2) + "\n")
        return 2
    lines = [
        "# Stage 6 targeted Linux causal diagnostic",
        "",
        f"- upstream SHA: `{TARGET}`",
        f"- workflow SHA: `{args.workflow_sha}`",
        f"- run ID: `{args.run_id}`",
        "- evidence status: `COMPLETE`",
        "",
        "## Provisional machine classifications",
        "",
    ]
    for name, row in diagnoses.items():
        lines.append(f"- `{name}`: `{row['classification']}` — {row['reason']}")
    lines.extend(
        (
            "",
            "These classifications are diagnostic outputs, not an upstream repair or theorem judgment.",
            "Exact commands, exit codes, bounded sanitized logs, failing IDs, and immediate causal chains are in the JSON reports.",
            "",
        )
    )
    (args.collected / "DIAGNOSTIC_REPORT.md").write_text("\n".join(lines))
    hashes: list[str] = []
    for path in sorted(args.collected.iterdir(), key=lambda item: item.name):
        if path.is_file() and path.name != "ARTIFACT_SHA256SUMS.txt":
            hashes.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}")
    (args.collected / "ARTIFACT_SHA256SUMS.txt").write_text("\n".join(hashes) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
