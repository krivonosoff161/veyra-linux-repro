#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import io
import importlib.util
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path

TARGET = "742dae6a43a1e81d673332c32e006d84dbf2ae82"
HISTORICAL_RUN_ID = "31624454422"
HISTORICAL_WORKFLOW_SHA = "9d0ffa9ded650d8b0fa2706914da406087a1f09b"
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
MAX_LOG_CHARS = 32_000
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def extract_exact_source(source: Path, work: Path) -> None:
    archive = subprocess.run(
        ["git", "-C", str(source), "archive", "--format=tar", TARGET],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout
    work.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as handle:
        handle.extractall(work, filter="data")


def sanitize(value: str, replacements: dict[str, str]) -> str:
    text = ANSI.sub("", value.replace("\r\n", "\n"))
    for raw, label in sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True):
        if raw:
            text = text.replace(raw, label).replace(raw.replace("\\", "/"), label)
    text = re.sub(r"/home/runner/work/_temp/[^\s:'\"]+", "<RUNNER_TEMP>", text)
    text = re.sub(r"/home/runner/work/[^\s:'\"]+", "<RUNNER_WORK>", text)
    text = re.sub(r"/home/runner/[^\s:'\"]+", "<RUNNER_HOME>", text)
    text = re.sub(r"(?i)(authorization:\s*bearer\s+)[^\s]+", r"\1<REDACTED>", text)
    text = re.sub(r"(?i)(github_token|token|secret|password)=\S+", r"\1=<REDACTED>", text)
    if len(text) <= MAX_LOG_CHARS:
        return text
    omitted = len(text) - MAX_LOG_CHARS
    return text[:22_000] + f"\n<TRUNCATED {omitted} CHARACTERS>\n" + text[-10_000:]


def causal_chain(text: str) -> dict[str, object]:
    lines = text.splitlines()
    patterns = (
        r"Traceback \(most recent call last\)",
        r"ERROR collecting ",
        r"ModuleNotFoundError:",
        r"ImportError:",
        r"FileNotFoundError:",
        r"AssertionError",
        r"^E\s+",
        r"^FAILED ",
    )
    for index, line in enumerate(lines):
        if any(re.search(pattern, line) for pattern in patterns):
            return {"first_line": line[:1000], "immediate_chain": lines[index : index + 16]}
    return {"first_line": None, "immediate_chain": []}


def pytest_ids(text: str) -> list[str]:
    found: list[str] = []
    patterns = (
        r"(?:FAILED|ERROR)\s+([^\s]+(?:\s+-\s+[^\n]+)?)",
        r"ERROR collecting\s+([^\s]+)",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            item = match.group(1).strip().split(" - ", 1)[0]
            if item not in found:
                found.append(item)
    return found[:50]


def certificate_ids(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"(?m)^(?:FAIL|ERROR)\s+([A-Za-z0-9_.-]+)\b", text)))


def run_command(
    name: str,
    command: list[str],
    display: list[str],
    cwd: Path,
    env: dict[str, str],
    replacements: dict[str, str],
    timeout: int,
) -> dict[str, object]:
    started = time.time()
    try:
        process = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
        exit_code = process.returncode
        stdout = sanitize(process.stdout, replacements)
        stderr = sanitize(process.stderr, replacements)
    except subprocess.TimeoutExpired as exc:
        exit_code = 124
        stdout = sanitize(exc.stdout or "", replacements)
        stderr = sanitize((exc.stderr or "") + "\nTimeoutExpired", replacements)
    combined = stdout + "\n" + stderr
    return {
        "name": name,
        "command": display,
        "exit_code": exit_code,
        "elapsed_seconds": round(time.time() - started, 3),
        "stdout_bounded": stdout,
        "stderr_bounded": stderr,
        "sanitized_output_sha256": hashlib.sha256(combined.encode()).hexdigest(),
        "first_causal_exception": causal_chain(combined),
        "failing_test_ids": pytest_ids(combined),
        "failing_certificate_ids": certificate_ids(combined),
    }


def choose_pytest_focus(record: dict[str, object]) -> str | None:
    for item in record["failing_test_ids"]:
        value = str(item)
        if value.startswith("tests/"):
            return value
    return None


def capability_markers(source_root: Path, test_id: str | None) -> list[str]:
    if not test_id:
        return []
    path_text = test_id.split("::", 1)[0]
    path = Path(path_text)
    spec = importlib.util.spec_from_file_location("stage6_diagnostic_conftest", source_root / "tests" / "conftest.py")
    if spec is None or spec.loader is None:
        return []
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return list(module.capability_markers_for(path))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    extract_exact_source(args.source, args.work)

    env = os.environ.copy()
    env.update({"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0"})
    replacements = {
        str(args.source.resolve()): "<FETCHED_UPSTREAM>",
        str(args.work.resolve()): "<SOURCE_EXPORT>",
        str(args.evidence.resolve()): "<EVIDENCE>",
        os.environ.get("RUNNER_TEMP", ""): "<RUNNER_TEMP>",
        os.environ.get("GITHUB_WORKSPACE", ""): "<TECH_REPOSITORY>",
    }
    commands: list[dict[str, object]] = []

    install = run_command(
        "primary_dependency_install",
        [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "--no-deps", "-r", "requirements/ci-py311.txt"],
        ["python", "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "--no-deps", "-r", "requirements/ci-py311.txt"],
        args.work,
        env,
        replacements,
        900,
    )
    commands.append(install)
    package_install = run_command(
        "primary_package_install",
        [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "--no-build-isolation", "--no-deps", "."],
        ["python", "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "--no-build-isolation", "--no-deps", "."],
        args.work,
        env,
        replacements,
        600,
    )
    commands.append(package_install)
    git_init = run_command(
        "ephemeral_git_metadata_init",
        ["git", "init", "--quiet"],
        ["git", "init", "--quiet"],
        args.work,
        env,
        replacements,
        60,
    )
    commands.append(git_init)
    git_index = run_command(
        "ephemeral_git_metadata_index",
        ["git", "add", "--all"],
        ["git", "add", "--all"],
        args.work,
        env,
        replacements,
        120,
    )
    commands.append(git_index)

    certificate: dict[str, object] | None = None
    collect: dict[str, object] | None = None
    first_failure: dict[str, object] | None = None
    focused: dict[str, object] | None = None
    if install["exit_code"] == 0 and package_install["exit_code"] == 0 and git_init["exit_code"] == 0 and git_index["exit_code"] == 0:
        certificate = run_command(
            "certificate_entrypoint_minimal",
            [sys.executable, "scripts/certify_veyra.py"],
            ["python", "scripts/certify_veyra.py"],
            args.work,
            env,
            replacements,
            900,
        )
        commands.append(certificate)
        if certificate["exit_code"] != 0:
            certificate_probe = run_command(
                "certificate_individual_producer_probe",
                [sys.executable, str(Path(__file__).with_name("certificate_probe.py")), "--source-root", str(args.work)],
                ["python", "<TECH_REPOSITORY>/scripts/certificate_probe.py", "--source-root", "<SOURCE_EXPORT>"],
                args.work,
                env,
                replacements,
                1200,
            )
            commands.append(certificate_probe)
            certificate["individual_probe_failing_ids"] = certificate_probe["failing_certificate_ids"]
        collect = run_command(
            "unrestricted_pytest_collect_only",
            [sys.executable, "-m", "pytest", "--collect-only", "-q", "--tb=short"],
            ["python", "-m", "pytest", "--collect-only", "-q", "--tb=short"],
            args.work,
            env,
            replacements,
            900,
        )
        commands.append(collect)
        if collect["exit_code"] == 0:
            first_failure = run_command(
                "unrestricted_pytest_first_failure",
                [sys.executable, "-m", "pytest", "-q", "--tb=short", "--maxfail=1"],
                ["python", "-m", "pytest", "-q", "--tb=short", "--maxfail=1"],
                args.work,
                env,
                replacements,
                1800,
            )
            commands.append(first_failure)
            focus = choose_pytest_focus(first_failure)
        else:
            focus = choose_pytest_focus(collect)
        if focus:
            focused = run_command(
                "unrestricted_pytest_exact_focus",
                [sys.executable, "-m", "pytest", "-q", "--tb=short", focus],
                ["python", "-m", "pytest", "-q", "--tb=short", focus],
                args.work,
                env,
                replacements,
                900,
            )
            commands.append(focused)

    control_dir = args.work.parent / "python-control"
    control_python = control_dir / "bin" / "python"
    control_rows: list[dict[str, object]] = []
    if install["exit_code"] == 0:
        venv = run_command(
            "pinned_control_create_venv",
            [sys.executable, "-m", "venv", str(control_dir)],
            ["python", "-m", "venv", "<PINNED_CONTROL_ENV>"],
            args.work,
            env,
            replacements | {str(control_dir.resolve()): "<PINNED_CONTROL_ENV>"},
            180,
        )
        commands.append(venv)
        control_rows.append(venv)
        control_replacements = replacements | {str(control_dir.resolve()): "<PINNED_CONTROL_ENV>"}
        if venv["exit_code"] == 0:
            pinned = run_command(
                "pinned_control_install",
                [str(control_python), "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "-r", "requirements/ci-py311.txt"],
                ["<PINNED_CONTROL_PYTHON>", "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "-r", "requirements/ci-py311.txt"],
                args.work,
                env,
                control_replacements,
                900,
            )
            package = run_command(
                "pinned_control_package",
                [str(control_python), "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "--no-deps", "."],
                ["<PINNED_CONTROL_PYTHON>", "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "--no-deps", "."],
                args.work,
                env,
                control_replacements,
                600,
            )
            commands.extend((pinned, package))
            control_rows.extend((pinned, package))
            if pinned["exit_code"] == 0 and package["exit_code"] == 0:
                control_cert = run_command(
                    "pinned_control_certificate",
                    [str(control_python), "scripts/certify_veyra.py"],
                    ["<PINNED_CONTROL_PYTHON>", "scripts/certify_veyra.py"],
                    args.work,
                    env,
                    control_replacements,
                    900,
                )
                commands.append(control_cert)
                control_rows.append(control_cert)
                if control_cert["exit_code"] != 0:
                    control_probe = run_command(
                        "pinned_control_certificate_probe",
                        [str(control_python), str(Path(__file__).with_name("certificate_probe.py")), "--source-root", str(args.work)],
                        ["<PINNED_CONTROL_PYTHON>", "<TECH_REPOSITORY>/scripts/certificate_probe.py", "--source-root", "<SOURCE_EXPORT>"],
                        args.work,
                        env,
                        control_replacements,
                        1200,
                    )
                    commands.append(control_probe)
                    control_rows.append(control_probe)
                    control_cert["individual_probe_failing_ids"] = control_probe["failing_certificate_ids"]
                control_collect = run_command(
                    "pinned_control_pytest_collect",
                    [str(control_python), "-m", "pytest", "--collect-only", "-q", "--tb=short"],
                    ["<PINNED_CONTROL_PYTHON>", "-m", "pytest", "--collect-only", "-q", "--tb=short"],
                    args.work,
                    env,
                    control_replacements,
                    900,
                )
                commands.append(control_collect)
                control_rows.append(control_collect)
                if control_collect["exit_code"] == 0:
                    control_first = run_command(
                        "pinned_control_pytest_first_failure",
                        [str(control_python), "-m", "pytest", "-q", "--tb=short", "--maxfail=1"],
                        ["<PINNED_CONTROL_PYTHON>", "-m", "pytest", "-q", "--tb=short", "--maxfail=1"],
                        args.work,
                        env,
                        control_replacements,
                        1800,
                    )
                    commands.append(control_first)
                    control_rows.append(control_first)

    freeze = subprocess.run(
        [sys.executable, "-m", "pip", "freeze", "--all"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    pinned_freeze = None
    if control_python.exists():
        result = subprocess.run(
            [str(control_python), "-m", "pip", "freeze", "--all"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        pinned_freeze = result.stdout.splitlines()

    control_cert = next((row for row in control_rows if row["name"] == "pinned_control_certificate"), None)
    control_collect = next((row for row in control_rows if row["name"] == "pinned_control_pytest_collect"), None)
    control_first = next((row for row in control_rows if row["name"] == "pinned_control_pytest_first_failure"), None)
    if certificate is None:
        certificate_class, certificate_reason = "ENVIRONMENT_FAILURE", "primary dependency installation did not complete"
    elif certificate["exit_code"] == 0:
        certificate_class, certificate_reason = "ENVIRONMENT_FAILURE", "historical failure did not reproduce in the primary diagnostic environment"
    elif control_cert and control_cert["exit_code"] == 0:
        certificate_class, certificate_reason = "WORKFLOW_DEFECT", "primary dependency resolution failed while the tracked pinned Python control passed"
    elif control_cert and (
        certificate.get("individual_probe_failing_ids") or certificate["failing_certificate_ids"]
    ) and (
        certificate.get("individual_probe_failing_ids") or certificate["failing_certificate_ids"]
    ) == (
        control_cert.get("individual_probe_failing_ids") or control_cert["failing_certificate_ids"]
    ):
        certificate_class, certificate_reason = "PROJECT_DEFECT", "same failing certificate IDs reproduced under primary and tracked pinned environments"
    else:
        certificate_class, certificate_reason = "UNKNOWN", "negative reproduced but the pinned control did not discriminate its cause"

    pytest_primary = collect if collect and collect["exit_code"] != 0 else first_failure
    primary_focus = choose_pytest_focus(pytest_primary) if pytest_primary else None
    required_markers = capability_markers(args.work, primary_focus)
    if pytest_primary is None:
        pytest_class, pytest_reason = "ENVIRONMENT_FAILURE", "primary dependency installation did not complete"
    elif pytest_primary["exit_code"] == 0:
        pytest_class, pytest_reason = "ENVIRONMENT_FAILURE", "historical unrestricted-pytest failure did not reproduce before suite completion"
    elif required_markers:
        pytest_class, pytest_reason = "EXPECTED_NEGATIVE_RESULT", f"first failing test requires unavailable capability markers: {required_markers}"
    elif collect and collect["exit_code"] != 0 and control_collect and control_collect["exit_code"] == 0:
        pytest_class, pytest_reason = "WORKFLOW_DEFECT", "primary collection failed while tracked pinned Python collection passed"
    elif collect and collect["exit_code"] != 0 and control_collect and control_collect["exit_code"] != 0:
        pytest_class, pytest_reason = "PROJECT_DEFECT", "same exact source failed collection in both primary and tracked pinned environments"
    elif first_failure and first_failure["exit_code"] != 0 and control_first and control_first["exit_code"] == 0:
        pytest_class, pytest_reason = "WORKFLOW_DEFECT", "primary execution failed while the tracked pinned Python control passed through its first-failure gate"
    elif first_failure and control_first and first_failure["failing_test_ids"] == control_first["failing_test_ids"]:
        pytest_class, pytest_reason = "PROJECT_DEFECT", "the same first failing pytest IDs reproduced in primary and tracked pinned environments"
    else:
        pytest_class, pytest_reason = "UNKNOWN", "first execution failure was isolated but needs causal review of its capability contract"
    assert certificate_class in ALLOWED and pytest_class in ALLOWED

    source_dirty = subprocess.run(
        ["git", "-C", str(args.source), "status", "--porcelain"],
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    payload = {
        "schema": "veyra.stage6.targeted-python-diagnostic.v1",
        "target_sha": TARGET,
        "workflow_sha": args.workflow_sha,
        "run_id": args.run_id,
        "historical_run_id": HISTORICAL_RUN_ID,
        "historical_workflow_sha": HISTORICAL_WORKFLOW_SHA,
        "source_dirty_after": bool(source_dirty),
        "historical_negative_commands": {
            "certificate_entrypoint": ["python", "scripts/certify_veyra.py"],
            "unrestricted_pytest": ["python", "-m", "pytest", "-q"],
        },
        "commands": commands,
        "diagnoses": {
            "certificate_entrypoint": {"classification": certificate_class, "reason": certificate_reason},
            "unrestricted_python_pytest": {"classification": pytest_class, "reason": pytest_reason},
        },
        "unrestricted_pytest_first_focus": primary_focus,
        "unrestricted_pytest_required_capability_markers": required_markers,
    }
    environment = {
        "schema": "veyra.stage6.targeted-python-environment.v1",
        "target_sha": TARGET,
        "workflow_sha": args.workflow_sha,
        "run_id": args.run_id,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version,
        "primary_dependency_freeze": freeze.stdout.splitlines(),
        "pinned_control_dependency_freeze": pinned_freeze,
    }
    (args.evidence / "PYTHON_CAUSAL_DIAGNOSTIC.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    (args.evidence / "RUN_ENVIRONMENT_DIAGNOSTIC_PYTHON.json").write_text(json.dumps(environment, indent=2, sort_keys=True) + "\n")
    return 0 if not source_dirty else 2


if __name__ == "__main__":
    raise SystemExit(main())
