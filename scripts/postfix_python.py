#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tarfile
from pathlib import Path

from postfix_common import run_command, standard_replacements

SCHEMA = "veyra.stage6.post-fix-python.v1"


def extract_exact_source(source: Path, work: Path, target_sha: str) -> None:
    work.mkdir(parents=True, exist_ok=False)
    archive = work.parent / f"{work.name}.tar"
    with archive.open("wb") as stream:
        completed = subprocess.run(
            ["git", "-C", str(source), "archive", "--format=tar", target_sha],
            stdout=stream,
            stderr=subprocess.PIPE,
            check=False,
        )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode(errors="replace"))
    with tarfile.open(archive) as bundle:
        bundle.extractall(work, filter="data")
    archive.unlink()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--target-sha", required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    extract_exact_source(args.source, args.work, args.target_sha)
    replacements = standard_replacements(args.source, args.work.parent, args.evidence, Path(__file__).parent.parent)
    env = os.environ.copy()
    env.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTHONHASHSEED": "0",
        }
    )
    commands: list[dict[str, object]] = []

    def run(name: str, argv: list[str], display: list[str], timeout: int) -> dict[str, object]:
        row = run_command(name, argv, display, args.work, env, replacements, timeout)
        commands.append(row)
        return row

    python_identity = run("python_identity", [sys.executable, "-VV"], ["python", "-VV"], 60)
    pip_identity = run(
        "pip_identity",
        [sys.executable, "-m", "pip", "--version"],
        ["python", "-m", "pip", "--version"],
        60,
    )
    lean_identity = run(
        "lean_selector_identity",
        ["elan", "run", "leanprover/lean4:v4.30.0-rc2", "lean", "--version"],
        ["elan", "run", "leanprover/lean4:v4.30.0-rc2", "lean", "--version"],
        60,
    )
    dependencies = run(
        "tracked_ci_dependency_install",
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-input",
            "--no-cache-dir",
            "--no-deps",
            "-r",
            "requirements/ci-py311.txt",
        ],
        [
            "python",
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-input",
            "--no-cache-dir",
            "--no-deps",
            "-r",
            "requirements/ci-py311.txt",
        ],
        900,
    )
    package = run(
        "package_install",
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-input",
            "--no-cache-dir",
            "--no-build-isolation",
            "--no-deps",
            ".",
        ],
        [
            "python",
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-input",
            "--no-cache-dir",
            "--no-build-isolation",
            "--no-deps",
            ".",
        ],
        600,
    )
    git_init = run("ephemeral_git_init", ["git", "init", "--quiet"], ["git", "init", "--quiet"], 60)
    git_index = run("ephemeral_git_index", ["git", "add", "--all"], ["git", "add", "--all"], 180)
    freeze = run(
        "dependency_inventory",
        [sys.executable, "-m", "pip", "freeze", "--all"],
        ["python", "-m", "pip", "freeze", "--all"],
        60,
    )
    setup_ok = all(
        row["exit_code"] == 0
        for row in (python_identity, pip_identity, lean_identity, dependencies, package, git_init, git_index, freeze)
    )
    certificate = run(
        "certificate_entrypoint",
        [sys.executable, "scripts/certify_veyra.py"],
        ["python", "scripts/certify_veyra.py"],
        3_600,
    )
    decomposition = run(
        "certificate_decomposition",
        [sys.executable, str(Path(__file__).with_name("certificate_probe.py")), "--source-root", str(args.work)],
        ["python", "<TECH_REPOSITORY>/scripts/certificate_probe.py", "--source-root", "<SOURCE_EXPORT>"],
        3_600,
    )
    collection = run(
        "pytest_collection",
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        ["python", "-m", "pytest", "--collect-only", "-q"],
        1_800,
    )
    full_pytest = run(
        "unrestricted_pytest",
        [sys.executable, "-m", "pytest", "-q"],
        ["python", "-m", "pytest", "-q"],
        5_400,
    )
    certificate_ok = setup_ok and certificate["exit_code"] == 0 and decomposition["exit_code"] == 0
    pytest_ok = setup_ok and collection["exit_code"] == 0 and full_pytest["exit_code"] == 0
    if not setup_ok:
        certificate_class = pytest_class = (
            "TOOLCHAIN_FAILURE" if lean_identity["exit_code"] != 0 else "ENVIRONMENT_FAILURE"
        )
    else:
        certificate_class = "WORKFLOW_DEFECT" if certificate_ok else "PROJECT_DEFECT"
        pytest_class = "WORKFLOW_DEFECT" if pytest_ok else "PROJECT_DEFECT"
    source_status = subprocess.run(
        ["git", "-C", str(args.source), "status", "--porcelain"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout
    payload = {
        "schema": SCHEMA,
        "target_sha": args.target_sha,
        "workflow_sha": args.workflow_sha,
        "run_id": str(args.run_id),
        "commands": commands,
        "results": {
            "certificate_entrypoint": {
                "status": "PASS" if certificate_ok else "FAIL",
                "classification": certificate_class,
                "historical_failure_closed": certificate_ok,
            },
            "certificate_decomposition": {"status": "PASS" if decomposition["exit_code"] == 0 else "FAIL"},
            "pytest_collection": {"status": "PASS" if collection["exit_code"] == 0 else "FAIL"},
            "unrestricted_python_pytest": {
                "status": "PASS" if pytest_ok else "FAIL",
                "classification": pytest_class,
                "historical_failure_closed": pytest_ok,
            },
        },
        "source_dirty_after": bool(source_status.strip()),
        "overall": "PASS" if certificate_ok and pytest_ok and not source_status.strip() else "FAIL",
    }
    report = args.evidence / "POST_FIX_PYTHON_VALIDATION.json"
    report.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    environment = {
        "schema": "veyra.stage6.post-fix-python-environment.v1",
        "target_sha": args.target_sha,
        "workflow_sha": args.workflow_sha,
        "run_id": str(args.run_id),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version,
        "requirements_sha256": hashlib.sha256((args.work / "requirements" / "ci-py311.txt").read_bytes()).hexdigest(),
        "source_dirty_after": bool(source_status.strip()),
    }
    (args.evidence / "RUN_ENVIRONMENT_POST_FIX_PYTHON.json").write_text(
        json.dumps(environment, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0 if payload["overall"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
