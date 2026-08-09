#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

TARGET_SHA = "d86008efe115c90fa8c5b41b7ab0255f57421639"
TOOLCHAIN = "leanprover/lean4:v4.30.0-rc2"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_order(root: Path) -> list[str]:
    lean_root = root / "proofs/lean"
    files = {path.stem: path for path in lean_root.glob("*.lean")}
    dependencies: dict[str, set[str]] = {}
    for name, path in files.items():
        imports = set(
            re.findall(
                r"^import\s+(\S+)", path.read_text(encoding="utf-8"), re.M
            )
        )
        dependencies[name] = {item for item in imports if item in files}
    order: list[str] = []
    pending = dict(dependencies)
    while pending:
        ready = sorted(name for name, needed in pending.items() if needed <= set(order))
        if not ready:
            raise RuntimeError(f"local Lean import cycle: {sorted(pending)}")
        for name in ready:
            order.append(name)
            del pending[name]
    return order


def classify(log: str) -> str:
    proof_markers = (
        "unsolved goals",
        "tactic execution failed",
        "declaration has metavariables",
        "failed to synthesize",
    )
    lowered = log.lower()
    if any(marker in lowered for marker in proof_markers):
        return "proof_failure"
    return "compilation_failure"


def contract_sources(root: Path) -> list[str]:
    sources: list[str] = []
    candidates = [root / "README.md", *sorted((root / "src/core").glob("*.py"))]
    for path in candidates:
        if TOOLCHAIN in path.read_text(encoding="utf-8", errors="replace"):
            sources.append(path.relative_to(root).as_posix())
    return sources


def registry_rows(root: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    registry = root / "docs/reference/theorem-registry-formal-evidence.md"
    for line in registry.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| `") or "proofs/lean/" not in line:
            continue
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if len(cells) != 5:
            continue
        formal_id, kind, publication, dependencies, location = cells
        if re.fullmatch(r"proofs/lean/[^:]+:\d+", location):
            rows.append(
                {
                    "formal_id": formal_id,
                    "kind": kind,
                    "publication_status": publication,
                    "dependencies": dependencies,
                    "location": location,
                }
            )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    olean = args.evidence / "olean"
    olean.mkdir(exist_ok=True)

    sources = contract_sources(args.source)
    native_declaration = [
        path.relative_to(args.source).as_posix()
        for path in (
            args.source / "lean-toolchain",
            args.source / "lakefile.lean",
            args.source / "lakefile.toml",
        )
        if path.exists()
    ]
    if not sources:
        payload = {
            "upstream_sha": TARGET_SHA,
            "toolchain": TOOLCHAIN,
            "status": "TOOLCHAIN_CONTRACT_FAILURE",
            "classification": "toolchain_contract_failure",
            "contract_sources": [],
            "project_native_declaration": native_declaration,
            "source_present": True,
            "compiled_success": False,
            "declarations": [],
        }
        (args.evidence / "LEAN_DECLARATION_INVENTORY.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return 0

    pull = subprocess.run(
        ["docker", "pull", TOOLCHAIN],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if pull.returncode:
        payload = {
            "upstream_sha": TARGET_SHA,
            "toolchain": TOOLCHAIN,
            "status": "ENVIRONMENT_FAILURE",
            "classification": "environment_failure",
            "contract_sources": sources,
            "project_native_declaration": native_declaration,
            "source_present": True,
            "compiled_success": False,
            "docker_pull_stdout_sha256": hashlib.sha256(pull.stdout.encode()).hexdigest(),
            "docker_pull_stderr_sha256": hashlib.sha256(pull.stderr.encode()).hexdigest(),
            "declarations": [],
        }
        (args.evidence / "LEAN_DECLARATION_INVENTORY.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return 0

    inspect = subprocess.run(
        ["docker", "image", "inspect", TOOLCHAIN, "--format", "{{json .RepoDigests}}"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    version = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", TOOLCHAIN, "lean", "--version"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if version.returncode or "4.30.0-rc2" not in version.stdout:
        payload = {
            "upstream_sha": TARGET_SHA,
            "toolchain": TOOLCHAIN,
            "status": "TOOLCHAIN_CONTRACT_FAILURE",
            "classification": "toolchain_contract_failure",
            "contract_sources": sources,
            "project_native_declaration": native_declaration,
            "source_present": True,
            "compiled_success": False,
            "lean_version": version.stdout.strip(),
            "lean_version_stderr_sha256": hashlib.sha256(
                version.stderr.encode()
            ).hexdigest(),
            "declarations": [],
        }
        (args.evidence / "LEAN_DECLARATION_INVENTORY.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        for path in olean.glob("*"):
            path.unlink()
        olean.rmdir()
        return 0
    file_results: dict[str, dict[str, object]] = {}
    source_mount = f"{args.source.resolve()}:/work:ro"
    evidence_mount = f"{args.evidence.resolve()}:/evidence"
    for module in local_order(args.source):
        filename = f"{module}.lean"
        command = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            source_mount,
            "-v",
            evidence_mount,
            "-e",
            "LEAN_PATH=/evidence/olean:/work/proofs/lean",
            TOOLCHAIN,
            "lean",
            "-DwarningAsError=true",
            "-o",
            f"/evidence/olean/{module}.olean",
            f"/work/proofs/lean/{filename}",
        ]
        proc = subprocess.run(
            command,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        log = proc.stdout + "\n" + proc.stderr
        file_results[filename] = {
            "exit_code": proc.returncode,
            "status": "passed" if proc.returncode == 0 else "failed",
            "classification": "passed" if proc.returncode == 0 else classify(log),
            "log_sha256": hashlib.sha256(log.encode()).hexdigest(),
        }

    declarations: list[dict[str, object]] = []
    for row in registry_rows(args.source):
        match = re.fullmatch(r"proofs/lean/([^:]+):(\d+)", row["location"])
        assert match is not None
        filename = match.group(1)
        source = args.source / "proofs/lean" / filename
        result = file_results.get(
            filename,
            {
                "exit_code": None,
                "status": "failed",
                "classification": "compilation_failure",
            },
        )
        declarations.append(
            {
                **row,
                "source_present": source.exists(),
                "compiled_success": result["status"] == "passed",
                "source_sha256": sha256(source) if source.exists() else None,
                **result,
            }
        )

    failed = sum(not bool(row["compiled_success"]) for row in declarations)
    payload = {
        "upstream_sha": TARGET_SHA,
        "toolchain": TOOLCHAIN,
        "contract_sources": sources,
        "project_native_declaration": native_declaration,
        "docker_image_repo_digests": (
            json.loads(inspect.stdout) if inspect.returncode == 0 else []
        ),
        "lean_version": version.stdout.strip(),
        "source_file_count": len(file_results),
        "declaration_count": len(declarations),
        "compiled_success_count": len(declarations) - failed,
        "compiled_failure_count": failed,
        "status": "COMPILED_SUCCESS" if failed == 0 else "COMPILED_FAILURE",
        "classification": "passed" if failed == 0 else "compilation_failure",
        "declarations": declarations,
        "raw_logs_uploaded": False,
    }
    (args.evidence / "LEAN_DECLARATION_INVENTORY.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    for path in olean.glob("*"):
        path.unlink()
    olean.rmdir()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
