#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

TARGET_SHA = "d86008efe115c90fa8c5b41b7ab0255f57421639"
LIMIT_MB = 6000.0


def output_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def projected_mb(text: str) -> float | None:
    patterns = re.findall(
        r"After this operation,\s*([0-9.]+)\s*([kMGT]?B)", text
    )
    if not patterns:
        return None
    value, unit = patterns[-1]
    factor = {"kB": 1 / 1024, "MB": 1, "GB": 1024, "TB": 1024 * 1024}
    return float(value) * factor.get(unit, 1)


def run(command: list[str], cwd: Path, timeout: int) -> dict[str, object]:
    started = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            cwd=cwd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "command": command,
            "status": "failed",
            "classification": "environment_failure",
            "reason": "timeout",
            "timeout_seconds": timeout,
        }
    return {
        "command": command,
        "status": "passed" if proc.returncode == 0 else "failed",
        "classification": "passed" if proc.returncode == 0 else "test_failure",
        "exit_code": proc.returncode,
        "duration_seconds": round(time.monotonic() - started, 3),
        "stdout_sha256": output_hash(proc.stdout),
        "stderr_sha256": output_hash(proc.stderr),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-exit", type=int, required=True)
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    plan = args.plan.read_text(encoding="utf-8", errors="replace")
    estimate = projected_mb(plan)
    preflight = {
        "upstream_sha": TARGET_SHA,
        "projected_install_mb": estimate,
        "limit_mb": LIMIT_MB,
        "plan_exit_code": args.plan_exit,
        "plan_output_sha256": output_hash(plan),
    }
    (args.evidence / "SAGE_INSTALL_PREFLIGHT.json").write_text(
        json.dumps(preflight, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    if args.plan_exit != 0 or estimate is None:
        status = "SAGE_ENVIRONMENT_FAILURE"
        classification = "environment_failure"
    elif estimate > LIMIT_MB:
        status = "SAGE_RESOURCE_GATE"
        classification = "environment_failure"
    elif not shutil_which("sage"):
        status = "SAGE_INSTALL_REQUIRED"
        classification = "environment_failure"
    else:
        status = "READY"
        classification = "passed"

    rows: list[dict[str, object]] = []
    if status == "READY":
        documented = [
            ("make_help", ["make", "help"], 120),
            ("sage_smoke", ["make", "sage-smoke"], 900),
            ("sage_doctest", ["make", "sage-doctest"], 1200),
            ("hygiene", ["make", "hygiene"], 600),
        ]
        for name, command, timeout in documented:
            rows.append({"name": name, **run(command, args.work, timeout)})

    payload = {
        "upstream_sha": TARGET_SHA,
        "status": status,
        "classification": classification,
        "sage_version": (
            subprocess.run(
                ["sage", "--version"],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            ).stdout.strip()
            if shutil_which("sage")
            else None
        ),
        "make_version": subprocess.run(
            ["make", "--version"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        ).stdout.splitlines()[0],
        "results": rows,
        "raw_logs_uploaded": False,
    }
    (args.evidence / "SAGE_MAKE_REPORT.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0


def shutil_which(name: str) -> str | None:
    from shutil import which

    return which(name)


if __name__ == "__main__":
    raise SystemExit(main())
