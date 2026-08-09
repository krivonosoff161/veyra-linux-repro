#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

TARGET_SHA = "d86008efe115c90fa8c5b41b7ab0255f57421639"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def counts(text: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for value, label in re.findall(
        r"(\d+)\s+(passed|failed|skipped|error|errors|xfailed|xpassed)", text
    ):
        key = "errors" if label in {"error", "errors"} else label
        found[key] = found.get(key, 0) + int(value)
    return found


def classify(name: str, output: str, default: str) -> str:
    portability_markers = (
        "No module named 'fcntl'",
        "has no attribute 'O_DIRECTORY'",
        "has no attribute 'O_CLOEXEC'",
        "has no attribute 'O_NOFOLLOW'",
    )
    if any(marker in output for marker in portability_markers):
        return "portability_failure"
    if name == "p3n6_manifest":
        return "manifest_failure"
    return default


def run_one(
    name: str,
    command: list[str],
    cwd: Path,
    env: dict[str, str],
    timeout: int,
    failure_class: str,
) -> tuple[dict[str, object], str]:
    started = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        stdout = error.stdout if isinstance(error.stdout, str) else ""
        stderr = error.stderr if isinstance(error.stderr, str) else ""
        return (
            {
                "name": name,
                "status": "failed",
                "classification": "environment_failure",
                "reason": "timeout",
                "timeout_seconds": timeout,
                "duration_seconds": round(time.monotonic() - started, 3),
                "stdout_sha256": digest(stdout),
                "stderr_sha256": digest(stderr),
            },
            stdout + "\n" + stderr,
        )
    output = proc.stdout + "\n" + proc.stderr
    return (
        {
            "name": name,
            "command": command,
            "status": "passed" if proc.returncode == 0 else "failed",
            "exit_code": proc.returncode,
            "classification": (
                "passed"
                if proc.returncode == 0
                else classify(name, output, failure_class)
            ),
            "duration_seconds": round(time.monotonic() - started, 3),
            "pytest_counts": counts(output),
            "stdout_sha256": digest(proc.stdout),
            "stderr_sha256": digest(proc.stderr),
        },
        output,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--workflow-sha", required=True)
    args = parser.parse_args()

    args.evidence.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=False)
    archive = subprocess.Popen(
        ["git", "-C", str(args.source), "archive", TARGET_SHA],
        stdout=subprocess.PIPE,
    )
    assert archive.stdout is not None
    extract = subprocess.run(
        ["tar", "-x", "-C", str(args.work)],
        stdin=archive.stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    archive.stdout.close()
    archive_code = archive.wait()
    if archive_code or extract.returncode:
        raise SystemExit("clean source export failed")

    env = dict(
        os.environ,
        PYTHONPATH=str(args.work),
        PYTHONDONTWRITEBYTECODE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        PYTHONHASHSEED="0",
    )
    commands = [
        (
            "dependency_install",
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--no-cache-dir",
                ".[dev]",
            ],
            900,
            "environment_failure",
        ),
        (
            "package_build",
            [sys.executable, "-m", "build"],
            600,
            "compilation_failure",
        ),
        (
            "ruff",
            [sys.executable, "-m", "ruff", "check", "--no-cache", "."],
            600,
            "test_failure",
        ),
        (
            "readme_focused",
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "tests/test_axiom_kernel.py",
                "tests/test_approx_resonance.py",
            ],
            900,
            "test_failure",
        ),
        (
            "full_pytest",
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
            ],
            3000,
            "test_failure",
        ),
        (
            "certificate_entrypoint",
            [sys.executable, "scripts/certify_veyra.py"],
            1500,
            "test_failure",
        ),
        (
            "r8_replay",
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "tests/test_layer_theorem_contracts.py",
                "tests/test_layer_theorem_contract_executable_binding.py",
            ],
            1200,
            "test_failure",
        ),
        (
            "p2s_replay",
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "tests/test_status_promotion_p2s.py",
                "tests/test_status_promotion_p2s_adversarial.py",
            ],
            1200,
            "test_failure",
        ),
        (
            "p3n6_manifest",
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "tests/test_prime_power_unbounded_p3n6_fifth_repair.py::test_canonical_manifest_root_is_reproducible",
            ],
            600,
            "manifest_failure",
        ),
    ]

    results: list[dict[str, object]] = []
    install_ok = True
    manifest_output = ""
    for name, command, timeout, failure_class in commands:
        if name != "dependency_install" and not install_ok:
            results.append(
                {
                    "name": name,
                    "status": "skipped",
                    "classification": "environment_failure",
                    "reason": "dependency_install_failed",
                }
            )
            continue
        row, output = run_one(
            name, command, args.work, env, timeout, failure_class
        )
        results.append(row)
        if name == "dependency_install":
            install_ok = row["status"] == "passed"
        if name == "p3n6_manifest":
            manifest_output = output

    freeze = subprocess.run(
        [sys.executable, "-m", "pip", "freeze", "--all"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    environment = {
        "upstream_sha": TARGET_SHA,
        "workflow_sha": args.workflow_sha,
        "runner_os": os.environ.get("RUNNER_OS"),
        "runner_arch": os.environ.get("RUNNER_ARCH"),
        "image_os": platform.platform(),
        "python": sys.version,
        "python_executable": sys.executable,
        "pip": subprocess.run(
            [sys.executable, "-m", "pip", "--version"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        ).stdout.strip(),
        "dependency_contract": "UNPINNED_RANGES_NO_HASH_LOCK",
        "installed_packages": sorted(
            line for line in freeze.stdout.splitlines() if line.strip()
        ),
        "source_checkout_modified": False,
    }
    (args.evidence / "RUN_ENVIRONMENT.json").write_text(
        json.dumps(environment, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (args.evidence / "PYTEST_SUMMARY.json").write_text(
        json.dumps(
            {"upstream_sha": TARGET_SHA, "results": results},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    manifest = {
        "upstream_sha": TARGET_SHA,
        "result": next(row for row in results if row["name"] == "p3n6_manifest"),
        "declared_manifest_root": (
            re.search(
                r'^P3N6_MANIFEST_ROOT_V1 = "([0-9a-f]{64})"$',
                (
                    args.work
                    / "tests/test_prime_power_unbounded_p3n6_fifth_repair.py"
                ).read_text(encoding="utf-8"),
                re.M,
            ).group(1)
        ),
        "recomputation_assertion_passed": next(
            row for row in results if row["name"] == "p3n6_manifest"
        )["status"]
        == "passed",
        "raw_output_uploaded": False,
    }
    (args.evidence / "MANIFEST_RECOMPUTATION.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
