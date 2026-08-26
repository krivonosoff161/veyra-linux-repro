#!/usr/bin/env python3
"""Build bounded Stage 17 export metadata without copying raw command logs."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

SUBJECT = "26c389e06396f469167c1365853c2793233816db"
TASKS = ("hidden-affine-v5", "reflection-symmetry-v5", "misrepresentation-recovery-v5", "diagonal-negative-control-v5", "held-out-affine-v5")
SOURCE_SHA256 = "24130a490a06a11049e4e790e7d9c7c7dc33fee2b618c81ed4388cc88e88746e"
SOURCE_BLOB = "83efb2646da2fe06effb8abe068bb1a1a2ea6c11"

def canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")

def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def sanitized_log(path: Path) -> list[str]:
    if not path.exists():
        return ["log-unavailable"]
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"(?:[A-Za-z]:)?/(?:[^\s/]+/){1,}[^\s:]+", "<runner-path>", text)
    text = re.sub(r"[A-Za-z]:\\[^\s:]+", "<windows-path>", text)
    return [line[:240] for line in text.splitlines() if line.strip()][-16:] or ["no-output"]

def run_status(args: argparse.Namespace) -> None:
    code = int(args.exit_code)
    args.output.write_bytes(canonical({
        "schema": "veyra.stage17.production-status.v1", "subject_sha": SUBJECT,
        "cargo_exit_code": code,
        "classification": "SUCCESS" if code == 0 else "RUST_OR_TOOLCHAIN_FAILURE",
        "stderr_taxonomy": sanitized_log(args.log),
    }))

def run_build(args: argparse.Namespace) -> None:
    entries = list(args.raw.iterdir())
    if any((not path.is_file()) or path.is_symlink() or path.stat().st_nlink != 1 for path in entries):
        raise SystemExit("raw-member-admission")
    actual = {path.name for path in entries}
    expected = {f"{task}.{kind}.bin" for task in TASKS for kind in ("request", "result", "vor5")}
    if actual != expected:
        raise SystemExit("raw-member-set-mismatch")
    caps = {"request": 1024, "result": 8192, "vor5": 128 * 1024}
    cases = []
    for task in TASKS:
        record = {"task_id": task, "source_ref": "discovery_benchmark_v5.rs:23-73"}
        for kind in ("request", "result", "vor5"):
            name = f"{task}.{kind}.bin"; path = args.raw / name
            if path.is_symlink() or path.stat().st_size > caps[kind]:
                raise SystemExit("raw-member-admission")
            record[kind] = {"member": f"raw/{name}", "bytes": path.stat().st_size, "sha256": digest(path)}
        cases.append(record)
    args.output.write_bytes(canonical({
        "schema": "veyra.stage17.production-export.v1", "subject_sha": SUBJECT,
        "source": {"commit": SUBJECT, "synthesis_v5_blob": SOURCE_BLOB, "synthesis_v5_sha256": SOURCE_SHA256},
        "toolchain": {"rustc": args.rustc_version[:240], "cargo": args.cargo_version[:240], "cargo_lock_sha256": args.cargo_lock_sha256},
        "cases": cases, "raw_member_count": len(expected),
        "sanitization": "raw canonical public protocol bytes only; no logs, source archive, git metadata, environment dump, secrets, or absolute paths",
    }))

def main() -> None:
    parser = argparse.ArgumentParser(); commands = parser.add_subparsers(required=True)
    status = commands.add_parser("status")
    status.add_argument("--exit-code", required=True); status.add_argument("--log", type=Path, required=True); status.add_argument("--output", type=Path, required=True); status.set_defaults(func=run_status)
    build = commands.add_parser("build")
    build.add_argument("--raw", type=Path, required=True); build.add_argument("--rustc-version", required=True); build.add_argument("--cargo-version", required=True); build.add_argument("--cargo-lock-sha256", required=True); build.add_argument("--output", type=Path, required=True); build.set_defaults(func=run_build)
    args = parser.parse_args(); args.func(args)

if __name__ == "__main__":
    main()
