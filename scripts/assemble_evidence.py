#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

TARGET_SHA = "d86008efe115c90fa8c5b41b7ab0255f57421639"


def read_json(root: Path, name: str) -> dict[str, object] | None:
    matches = list(root.rglob(name))
    if len(matches) != 1:
        return None
    return json.loads(matches[0].read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--collected", type=Path, required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--python-result", required=True)
    parser.add_argument("--lean-result", required=True)
    parser.add_argument("--rust-result", required=True)
    parser.add_argument("--sage-result", required=True)
    args = parser.parse_args()

    required = [
        "RUN_ENVIRONMENT.json",
        "PYTEST_SUMMARY.json",
        "LEAN_DECLARATION_INVENTORY.json",
        "RUST_PARITY_REPORT.json",
        "MANIFEST_RECOMPUTATION.json",
    ]
    artifact_status = {
        name: "present" if len(list(args.collected.rglob(name))) == 1 else "missing"
        for name in required
    }
    python = read_json(args.collected, "PYTEST_SUMMARY.json") or {}
    lean = read_json(args.collected, "LEAN_DECLARATION_INVENTORY.json") or {}
    rust = read_json(args.collected, "RUST_PARITY_REPORT.json") or {}
    manifest = read_json(args.collected, "MANIFEST_RECOMPUTATION.json") or {}
    sage = read_json(args.collected, "SAGE_MAKE_REPORT.json") or {}

    job_results = {
        "identity-and-python": args.python_result,
        "lean": args.lean_result,
        "rust": args.rust_result,
        "sage-and-make": args.sage_result,
    }
    lines = [
        "# Linux Reproducibility Report",
        "",
        f"Upstream SHA: `{TARGET_SHA}`",
        f"Technical repository workflow SHA: `{args.workflow_sha}`",
        f"GitHub Actions run ID: `{args.run_id}`",
        "",
        "This is an unmodified baseline. Failed jobs remain failed evidence.",
        "",
        "## Job outcomes",
        "",
        "| Job | GitHub result |",
        "|---|---|",
        *(f"| {name} | {value} |" for name, value in job_results.items()),
        "",
        "## Required artifacts",
        "",
        "| File | Status |",
        "|---|---|",
        *(f"| {name} | {value} |" for name, value in artifact_status.items()),
        "",
        "## Python commands",
        "",
        "| Command contour | Status | Classification | Exit |",
        "|---|---|---|---:|",
    ]
    for row in python.get("results", []):
        lines.append(
            f"| {row.get('name')} | {row.get('status')} | "
            f"{row.get('classification')} | {row.get('exit_code', '')} |"
        )
    lines.extend(
        [
            "",
            "## Lean",
            "",
            f"- status: `{lean.get('status', 'MISSING')}`",
            f"- source declarations indexed: `{lean.get('declaration_count', 0)}`",
            f"- compiled success: `{lean.get('compiled_success_count', 0)}`",
            f"- compiled failure: `{lean.get('compiled_failure_count', 0)}`",
            "",
            "## Rust",
            "",
            f"- status: `{rust.get('status', 'MISSING')}`",
            f"- classification: `{rust.get('classification', 'missing')}`",
            f"- native tests executed: `{rust.get('native_tests_executed', False)}`",
            f"- integrated in VAM crate: `{rust.get('quantified_module_integrated_in_vam_crate', False)}`",
            "",
            "## Manifest",
            "",
            f"- status: `{(manifest.get('result') or {}).get('status', 'MISSING')}`",
            f"- classification: `{(manifest.get('result') or {}).get('classification', 'missing')}`",
            f"- declared root: `{manifest.get('declared_manifest_root', 'MISSING')}`",
            f"- recomputation assertion passed: `{manifest.get('recomputation_assertion_passed', False)}`",
            "",
            "## Sage/make",
            "",
            f"- status: `{sage.get('status', 'MISSING')}`",
            f"- classification: `{sage.get('classification', 'missing')}`",
            "",
            "No theorem or novelty status is promoted by this report.",
            "",
        ]
    )
    report = args.collected / "LINUX_REPRODUCIBILITY_REPORT.md"
    report.write_text("\n".join(lines), encoding="utf-8")

    checksum = args.collected / "ARTIFACT_SHA256SUMS.txt"
    rows: list[str] = []
    for path in sorted(
        item
        for item in args.collected.rglob("*")
        if item.is_file() and item != checksum
    ):
        rows.append(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  "
            f"{path.relative_to(args.collected).as_posix()}"
        )
    checksum.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
