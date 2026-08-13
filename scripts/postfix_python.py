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

SCHEMA = "veyra.stage6.final-python-validation.v2"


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


def sha256_if_file(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--target-sha", required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--elan-executable", type=Path, required=True)
    parser.add_argument("--elan-sha256", required=True)
    parser.add_argument("--elan-archive", type=Path, required=True)
    parser.add_argument("--elan-archive-sha256", required=True)
    parser.add_argument("--lean-executable", type=Path, required=True)
    parser.add_argument("--lean-sha256", required=True)
    parser.add_argument("--lean-archive", type=Path, required=True)
    parser.add_argument("--lean-archive-sha256", required=True)
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    extract_exact_source(args.source, args.work, args.target_sha)
    replacements = standard_replacements(
        args.source, args.work.parent, args.evidence, Path(__file__).parent.parent
    )
    elan_executable = args.elan_executable.resolve()
    elan_archive = args.elan_archive.resolve()
    lean_executable = args.lean_executable.resolve()
    lean_archive = args.lean_archive.resolve()
    replacements[str(elan_executable)] = "<ATTESTED_ELAN>"
    replacements[str(elan_executable).replace("\\", "/")] = "<ATTESTED_ELAN>"
    env = os.environ.copy()
    env.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTHONHASHSEED": "0",
            "PATH": f"{elan_executable.parent}{os.pathsep}{env.get('PATH', '')}",
        }
    )
    commands: list[dict[str, object]] = []

    def run(
        name: str, argv: list[str], display: list[str], timeout: int
    ) -> dict[str, object]:
        row = run_command(name, argv, display, args.work, env, replacements, timeout)
        commands.append(row)
        return row

    def skip(name: str, reason: str) -> dict[str, object]:
        row: dict[str, object] = {
            "name": name,
            "command": [],
            "elapsed_seconds": 0.0,
            "exit_code": None,
            "failing_test_ids": [],
            "first_causal_exception": {
                "first_line": reason,
                "immediate_chain": [reason],
            },
            "stdout_bounded": "",
            "stderr_bounded": reason,
            "sanitized_output_sha256": hashlib.sha256(reason.encode()).hexdigest(),
            "skipped": True,
            "skip_reason": reason,
        }
        commands.append(row)
        return row

    def attest_selector(phase: str) -> dict[str, object]:
        elan_exists = elan_executable.is_file()
        lean_exists = lean_executable.is_file()
        elan_actual = sha256_if_file(elan_executable)
        elan_archive_actual = sha256_if_file(elan_archive)
        lean_actual = sha256_if_file(lean_executable)
        lean_archive_actual = sha256_if_file(lean_archive)
        absolute_elan = run(
            f"{phase}_absolute_elan_identity",
            [str(elan_executable), "--version"],
            ["<ATTESTED_ELAN>", "--version"],
            60,
        )
        pinned_lean = run(
            f"{phase}_absolute_elan_pinned_lean_selector",
            [
                str(elan_executable),
                "run",
                "leanprover/lean4:v4.30.0-rc2",
                "lean",
                "--version",
            ],
            [
                "<ATTESTED_ELAN>",
                "run",
                "leanprover/lean4:v4.30.0-rc2",
                "lean",
                "--version",
            ],
            60,
        )
        child_resolver = run(
            f"{phase}_python_child_resolves_attested_elan",
            [
                sys.executable,
                "-c",
                "import pathlib,shutil,sys; p=shutil.which('elan'); print(p or ''); "
                "raise SystemExit(0 if p and pathlib.Path(p).resolve()==pathlib.Path(sys.argv[1]).resolve() else 1)",
                str(elan_executable),
            ],
            ["python", "-c", "<CHILD_ELAN_RESOLUTION_PROBE>", "<ATTESTED_ELAN>"],
            60,
        )
        path_elan = run(
            f"{phase}_python_child_path_elan_identity",
            ["elan", "--version"],
            ["elan", "--version"],
            60,
        )
        snapshot = {
            "phase": phase,
            "elan_executable_exists": elan_exists,
            "elan_executable_actual_sha256": elan_actual,
            "elan_executable_sha256_matches": elan_actual == args.elan_sha256,
            "elan_archive_actual_sha256": elan_archive_actual,
            "elan_archive_sha256_matches": elan_archive_actual
            == args.elan_archive_sha256,
            "lean_executable_exists": lean_exists,
            "lean_executable_actual_sha256": lean_actual,
            "lean_executable_sha256_matches": lean_actual == args.lean_sha256,
            "lean_archive_actual_sha256": lean_archive_actual,
            "lean_archive_sha256_matches": lean_archive_actual
            == args.lean_archive_sha256,
            "child_path_prefix_is_attested_parent": env["PATH"].split(os.pathsep, 1)[0]
            == str(elan_executable.parent),
            "absolute_elan_exit_code": absolute_elan["exit_code"],
            "pinned_lean_exit_code": pinned_lean["exit_code"],
            "child_resolver_exit_code": child_resolver["exit_code"],
            "path_elan_exit_code": path_elan["exit_code"],
        }
        snapshot["hash_and_path_custody_ok"] = all(
            snapshot[field] is True
            for field in (
                "elan_executable_exists",
                "elan_executable_sha256_matches",
                "elan_archive_sha256_matches",
                "lean_executable_exists",
                "lean_executable_sha256_matches",
                "lean_archive_sha256_matches",
                "child_path_prefix_is_attested_parent",
            )
        )
        snapshot["toolchain_commands_ok"] = all(
            isinstance(snapshot[field], int)
            and not isinstance(snapshot[field], bool)
            and snapshot[field] == 0
            for field in (
                "absolute_elan_exit_code",
                "pinned_lean_exit_code",
                "child_resolver_exit_code",
                "path_elan_exit_code",
            )
        )
        snapshot["overall"] = (
            snapshot["hash_and_path_custody_ok"] and snapshot["toolchain_commands_ok"]
        )
        return snapshot

    python_identity = run(
        "python_identity", [sys.executable, "-VV"], ["python", "-VV"], 60
    )
    pip_identity = run(
        "pip_identity",
        [sys.executable, "-m", "pip", "--version"],
        ["python", "-m", "pip", "--version"],
        60,
    )
    initial_attestation = attest_selector("initial")
    selector_probe = {
        "absolute_executable": "<ATTESTED_ELAN>",
        "elan_executable_expected_sha256": args.elan_sha256,
        "elan_release_url": "https://github.com/leanprover/elan/releases/download/v4.2.3/elan-x86_64-unknown-linux-gnu.tar.gz",
        "elan_archive_expected_sha256": args.elan_archive_sha256,
        "lean_release_url": "https://github.com/leanprover/lean4/releases/download/v4.30.0-rc2/lean-4.30.0-rc2-linux.tar.zst",
        "lean_executable_expected_sha256": args.lean_sha256,
        "lean_archive_expected_sha256": args.lean_archive_sha256,
        "initial": initial_attestation,
    }
    if initial_attestation["overall"]:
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
        git_init = run(
            "ephemeral_git_init",
            ["git", "init", "--quiet"],
            ["git", "init", "--quiet"],
            60,
        )
        git_index = run(
            "ephemeral_git_index", ["git", "add", "--all"], ["git", "add", "--all"], 180
        )
        freeze = run(
            "dependency_inventory",
            [sys.executable, "-m", "pip", "freeze", "--all"],
            ["python", "-m", "pip", "freeze", "--all"],
            60,
        )
    else:
        reason = "SKIPPED: initial selector attestation failed"
        dependencies = skip("tracked_ci_dependency_install", reason)
        package = skip("package_install", reason)
        git_init = skip("ephemeral_git_init", reason)
        git_index = skip("ephemeral_git_index", reason)
        freeze = skip("dependency_inventory", reason)
    setup_ok = all(
        isinstance(row["exit_code"], int)
        and not isinstance(row["exit_code"], bool)
        and row["exit_code"] == 0
        for row in (
            python_identity,
            pip_identity,
            dependencies,
            package,
            git_init,
            git_index,
            freeze,
        )
    )
    package_failed_in_valid_environment = (
        initial_attestation["overall"]
        and isinstance(package["exit_code"], int)
        and not isinstance(package["exit_code"], bool)
        and package["exit_code"] != 0
        and all(
            isinstance(row["exit_code"], int)
            and not isinstance(row["exit_code"], bool)
            and row["exit_code"] == 0
            for row in (
                python_identity,
                pip_identity,
                dependencies,
                git_init,
                git_index,
                freeze,
            )
        )
    )
    if initial_attestation["overall"] and setup_ok:
        pre_validation_attestation = attest_selector("pre_validation")
    else:
        pre_validation_attestation = {
            "phase": "pre_validation",
            "overall": False,
            "skipped": True,
        }
    selector_probe["pre_validation"] = pre_validation_attestation
    if pre_validation_attestation["overall"]:
        collection = run(
            "pytest_collection",
            [sys.executable, "-m", "pytest", "--collect-only", "-q"],
            ["python", "-m", "pytest", "--collect-only", "-q"],
            1_800,
        )
        certificate = run(
            "certificate_entrypoint",
            [sys.executable, "scripts/certify_veyra.py"],
            ["python", "scripts/certify_veyra.py"],
            3_600,
        )
        decomposition = run(
            "certificate_decomposition",
            [
                sys.executable,
                str(Path(__file__).with_name("certificate_probe.py")),
                "--source-root",
                str(args.work),
            ],
            [
                "python",
                "<TECH_REPOSITORY>/scripts/certificate_probe.py",
                "--source-root",
                "<SOURCE_EXPORT>",
            ],
            3_600,
        )
        full_pytest = run(
            "unrestricted_pytest",
            [sys.executable, "-m", "pytest", "-q"],
            ["python", "-m", "pytest", "-q"],
            5_400,
        )
        post_validation_attestation = attest_selector("post_validation")
    else:
        reason = "SKIPPED: setup or pre-validation selector attestation failed"
        collection = skip("pytest_collection", reason)
        certificate = skip("certificate_entrypoint", reason)
        decomposition = skip("certificate_decomposition", reason)
        full_pytest = skip("unrestricted_pytest", reason)
        post_validation_attestation = {
            "phase": "post_validation",
            "overall": False,
            "skipped": True,
        }
    selector_probe["post_validation"] = post_validation_attestation
    selector_ok = all(
        snapshot.get("overall") is True
        for snapshot in (
            initial_attestation,
            pre_validation_attestation,
            post_validation_attestation,
        )
    )
    certificate_ok = (
        selector_ok
        and setup_ok
        and certificate["exit_code"] == 0
        and decomposition["exit_code"] == 0
    )
    pytest_ok = (
        selector_ok
        and setup_ok
        and collection["exit_code"] == 0
        and full_pytest["exit_code"] == 0
    )
    custody_failure = any(
        snapshot.get("hash_and_path_custody_ok") is False
        for snapshot in (
            initial_attestation,
            pre_validation_attestation,
            post_validation_attestation,
        )
        if not snapshot.get("skipped")
    )
    selector_toolchain_failure = any(
        snapshot.get("hash_and_path_custody_ok") is True
        and snapshot.get("toolchain_commands_ok") is False
        for snapshot in (
            initial_attestation,
            pre_validation_attestation,
            post_validation_attestation,
        )
        if not snapshot.get("skipped")
    )
    if custody_failure:
        certificate_class = pytest_class = "WORKFLOW_DEFECT"
        python_verdict = "WORKFLOW_DEFECT"
        verdict_reason = "SELECTOR_CUSTODY_OR_BINDING_FAILED"
    elif selector_toolchain_failure:
        certificate_class = pytest_class = "TOOLCHAIN_FAILURE"
        python_verdict = "TOOLCHAIN_FAILURE"
        verdict_reason = "ATTESTED_SELECTOR_EXECUTION_FAILED"
    elif package_failed_in_valid_environment:
        certificate_class = pytest_class = "PROJECT_DEFECT"
        python_verdict = "PROJECT_DEFECT"
        verdict_reason = "UPSTREAM_PACKAGE_INSTALL_FAILED"
    elif not setup_ok:
        certificate_class = pytest_class = "WORKFLOW_DEFECT"
        python_verdict = "WORKFLOW_DEFECT"
        verdict_reason = "TECHNICAL_SETUP_FAILED"
    elif not selector_ok:
        certificate_class = pytest_class = "UNRESOLVED"
        python_verdict = "UNRESOLVED"
        verdict_reason = "SELECTOR_EVIDENCE_INCOMPLETE"
    else:
        certificate_class = "PASS" if certificate_ok else "PROJECT_DEFECT"
        pytest_class = "PASS" if pytest_ok else "PROJECT_DEFECT"
        python_verdict = "PASS" if certificate_ok and pytest_ok else "PROJECT_DEFECT"
        verdict_reason = (
            "ALL_REQUIRED_CHECKS_PASSED"
            if python_verdict == "PASS"
            else "UPSTREAM_CHECK_FAILED"
        )
    if custody_failure or selector_toolchain_failure:
        failed_phase = next(
            (
                snapshot.get("phase", "selector")
                for snapshot in (
                    initial_attestation,
                    pre_validation_attestation,
                    post_validation_attestation,
                )
                if snapshot.get("overall") is not True
            ),
            "selector",
        )
        primary_failure_command = f"{failed_phase}_selector_attestation"
    elif not setup_ok:
        primary_failure_command = next(
            (
                row["name"]
                for row in (
                    python_identity,
                    pip_identity,
                    dependencies,
                    package,
                    git_init,
                    git_index,
                    freeze,
                )
                if row["exit_code"] != 0
            ),
            "technical_setup",
        )
    elif not selector_ok:
        primary_failure_command = "selector_evidence_incomplete"
    elif certificate["exit_code"] != 0:
        primary_failure_command = certificate["name"]
    elif decomposition["exit_code"] != 0:
        primary_failure_command = decomposition["name"]
    elif full_pytest["exit_code"] != 0:
        primary_failure_command = full_pytest["name"]
    else:
        primary_failure_command = None
    failure_taxonomy = {
        "primary_failure_command": primary_failure_command,
        "primary_classification": python_verdict,
        "selector_custody_classification": "WORKFLOW_DEFECT"
        if custody_failure
        else "PASS",
        "selector_execution_classification": "TOOLCHAIN_FAILURE"
        if selector_toolchain_failure
        else "PASS",
        "technical_setup_classification": (
            "PASS"
            if setup_ok
            else "PROJECT_DEFECT"
            if package_failed_in_valid_environment
            else "WORKFLOW_DEFECT"
        ),
        "upstream_check_classification": (
            "PASS"
            if certificate_ok and pytest_ok
            else "PROJECT_DEFECT"
            if selector_ok and setup_ok
            else "NOT_RUN"
        ),
        "certificate_reported_failure_ids": len(certificate["failing_test_ids"]),
        "decomposition_reported_failure_ids": len(decomposition["failing_test_ids"]),
        "pytest_reported_failure_ids": len(full_pytest["failing_test_ids"]),
        "reported_ids_are_not_claimed_independent_causes": True,
        "first_cause_source": "commands[].first_causal_exception",
    }
    source_status = subprocess.run(
        ["git", "-C", str(args.source), "status", "--porcelain"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout
    if source_status.strip():
        python_verdict = "WORKFLOW_DEFECT"
        verdict_reason = "FETCHED_UPSTREAM_DIRTY_AFTER_VALIDATION"
        certificate_class = pytest_class = "WORKFLOW_DEFECT"
        failure_taxonomy["primary_failure_command"] = "source_clean_state"
        failure_taxonomy["primary_classification"] = "WORKFLOW_DEFECT"
        failure_taxonomy["technical_setup_classification"] = "WORKFLOW_DEFECT"
    payload = {
        "schema": SCHEMA,
        "target_sha": args.target_sha,
        "workflow_sha": args.workflow_sha,
        "run_id": str(args.run_id),
        "selector_probe": selector_probe,
        "failure_taxonomy": failure_taxonomy,
        "commands": commands,
        "results": {
            "certificate_entrypoint": {
                "status": "PASS" if certificate_ok else "FAIL",
                "classification": certificate_class,
                "historical_failure_closed": certificate_ok,
            },
            "certificate_decomposition": {
                "status": "PASS" if decomposition["exit_code"] == 0 else "FAIL"
            },
            "pytest_collection": {
                "status": "PASS" if collection["exit_code"] == 0 else "FAIL"
            },
            "unrestricted_python_pytest": {
                "status": "PASS" if pytest_ok else "FAIL",
                "classification": pytest_class,
                "historical_failure_closed": pytest_ok,
            },
        },
        "source_dirty_after": bool(source_status.strip()),
        "python_verdict": python_verdict,
        "verdict_reason": verdict_reason,
        "overall": "PASS"
        if python_verdict == "PASS"
        and selector_ok
        and certificate_ok
        and pytest_ok
        and not source_status.strip()
        else "FAIL",
    }
    report = args.evidence / "POST_FIX_PYTHON_VALIDATION.json"
    report.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    environment = {
        "schema": "veyra.stage6.post-fix-python-environment.v1",
        "target_sha": args.target_sha,
        "workflow_sha": args.workflow_sha,
        "run_id": str(args.run_id),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version,
        "requirements_sha256": hashlib.sha256(
            (args.work / "requirements" / "ci-py311.txt").read_bytes()
        ).hexdigest(),
        "source_dirty_after": bool(source_status.strip()),
    }
    (args.evidence / "RUN_ENVIRONMENT_POST_FIX_PYTHON.json").write_text(
        json.dumps(environment, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0 if payload["overall"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
