#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import re
import subprocess
import tarfile
import time
import tomllib
from pathlib import Path

TARGET = "742dae6a43a1e81d673332c32e006d84dbf2ae82"
HISTORICAL_RUN_ID = "31624454422"
HISTORICAL_WORKFLOW_SHA = "9d0ffa9ded650d8b0fa2706914da406087a1f09b"
MAX_LOG_CHARS = 32_000
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
FOCUSED_TARGETS = (
    "observer_synthesis_v2",
    "observer_worker_replay",
    "observer_benchmark_suite",
    "observer_surprise",
    "grammar_registry_v3",
    "observer_pipeline_replay_v3",
    "observer_synthesis_v3_core",
    "observer_worker_replay_v2",
    "observer_worker_v2",
    "observer_worker_v3",
    "transport_dsl_v3",
)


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
    if len(text) <= MAX_LOG_CHARS:
        return text
    omitted = len(text) - MAX_LOG_CHARS
    return text[:22_000] + f"\n<TRUNCATED {omitted} CHARACTERS>\n" + text[-10_000:]


def rust_ids(text: str, target: str | None) -> list[str]:
    found: list[str] = []
    for match in re.finditer(r"(?m)^test\s+([^\s]+)\s+\.\.\.\s+FAILED$", text):
        item = f"{target}::{match.group(1)}" if target else match.group(1)
        if item not in found:
            found.append(item)
    for match in re.finditer(r"(?m)^\s{4}([^\s]+)$", text):
        candidate = match.group(1)
        if "::" in candidate:
            item = f"{target}::{candidate}" if target and not candidate.startswith(target + "::") else candidate
            if item not in found:
                found.append(item)
    return found[:100]


def causal_chain(text: str) -> dict[str, object]:
    lines = text.splitlines()
    patterns = (r"thread '.+' panicked at", r"panicked at", r"Caused by:", r"error: test failed", r"error\[")
    for index, line in enumerate(lines):
        if any(re.search(pattern, line) for pattern in patterns):
            return {"first_line": line[:1000], "immediate_chain": lines[index : index + 18]}
    return {"first_line": None, "immediate_chain": []}


def run_command(
    name: str,
    command: list[str],
    display: list[str],
    cwd: Path,
    env: dict[str, str],
    replacements: dict[str, str],
    timeout: int,
    target: str | None = None,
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
        "failing_test_ids": rust_ids(combined, target),
    }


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
    crate = args.work / "vam" / "native"
    target_dir = Path(os.environ["RUNNER_TEMP"]) / "diagnostic-cargo-target"
    env = os.environ.copy()
    env["CARGO_TARGET_DIR"] = str(target_dir)
    env["RUST_BACKTRACE"] = "1"
    replacements = {
        str(args.source.resolve()): "<FETCHED_UPSTREAM>",
        str(args.work.resolve()): "<SOURCE_EXPORT>",
        str(target_dir.resolve()): "<CARGO_TARGET_DIR>",
        str(args.evidence.resolve()): "<EVIDENCE>",
        os.environ.get("RUNNER_TEMP", ""): "<RUNNER_TEMP>",
        os.environ.get("GITHUB_WORKSPACE", ""): "<TECH_REPOSITORY>",
    }
    commands: list[dict[str, object]] = []
    version_rows = [
        run_command("rustc_version", ["rustup", "run", "1.95.0", "rustc", "-Vv"], ["rustup", "run", "1.95.0", "rustc", "-Vv"], crate, env, replacements, 60),
        run_command("cargo_version", ["rustup", "run", "1.95.0", "cargo", "-Vv"], ["rustup", "run", "1.95.0", "cargo", "-Vv"], crate, env, replacements, 60),
    ]
    commands.extend(version_rows)

    toolchain = tomllib.loads((crate / "rust-toolchain.toml").read_text())
    cargo_toml = tomllib.loads((crate / "Cargo.toml").read_text())
    contract_ok = toolchain.get("toolchain", {}).get("channel") == "1.95.0" and str(cargo_toml.get("package", {}).get("rust-version")) == "1.83"
    compile_only = run_command(
        "all_targets_compile_only",
        ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--all-targets", "--no-run"],
        ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--all-targets", "--no-run"],
        crate,
        env,
        replacements,
        1800,
    )
    commands.append(compile_only)

    target_rows: list[dict[str, object]] = []
    exact_rows: list[dict[str, object]] = []
    default_target_exact_rows: list[dict[str, object]] = []
    if compile_only["exit_code"] == 0:
        for target in FOCUSED_TARGETS:
            row = run_command(
                f"focused_target_{target}",
                ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--test", target],
                ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--test", target],
                crate,
                env,
                replacements,
                900,
                target,
            )
            target_rows.append(row)
            commands.append(row)
            for failing in row["failing_test_ids"][:8]:
                function = str(failing).split("::", 1)[1]
                exact = run_command(
                    f"exact_failure_{target}_{function}",
                    ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--test", target, function, "--", "--exact", "--nocapture", "--test-threads=1"],
                    ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--test", target, function, "--", "--exact", "--nocapture", "--test-threads=1"],
                    crate,
                    env,
                    replacements,
                    600,
                    target,
                )
                exact_rows.append(exact)
                commands.append(exact)
                if exact["exit_code"] != 0:
                    default_env = env.copy()
                    default_env.pop("CARGO_TARGET_DIR", None)
                    default_exact = run_command(
                        f"default_target_exact_control_{target}_{function}",
                        ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--test", target, function, "--", "--exact", "--nocapture", "--test-threads=1"],
                        ["env", "-u", "CARGO_TARGET_DIR", "rustup", "run", "1.95.0", "cargo", "test", "--locked", "--test", target, function, "--", "--exact", "--nocapture", "--test-threads=1"],
                        crate,
                        default_env,
                        replacements,
                        900,
                        target,
                    )
                    default_target_exact_rows.append(default_exact)
                    commands.append(default_exact)

    focused_command = ["rustup", "run", "1.95.0", "cargo", "test", "--locked"]
    focused_display = focused_command.copy()
    for target in FOCUSED_TARGETS:
        focused_command.extend(("--test", target))
        focused_display.extend(("--test", target))
    focused_group = run_command(
        "focused_11_exact_group_after_minima",
        focused_command,
        focused_display,
        crate,
        env,
        replacements,
        1800,
    )
    commands.append(focused_group)

    full_all = run_command(
        "full_all_targets_exact_after_minima",
        ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--all-targets"],
        ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--all-targets"],
        crate,
        env,
        replacements,
        2400,
    )
    commands.append(full_all)
    default_env = env.copy()
    default_env.pop("CARGO_TARGET_DIR", None)
    declared_control = run_command(
        "upstream_declared_default_control",
        ["rustup", "run", "1.95.0", "cargo", "test", "--locked"],
        ["rustup", "run", "1.95.0", "cargo", "test", "--locked"],
        crate,
        default_env,
        replacements,
        2400,
    )
    commands.append(declared_control)

    individual_failures = [row for row in target_rows if row["exit_code"] != 0]
    toolchain_ready = contract_ok and all(row["exit_code"] == 0 for row in version_rows)
    if not toolchain_ready:
        focused_class, focused_reason = "TOOLCHAIN_FAILURE", "declared Rust 1.95.0 toolchain was unavailable or did not identify itself successfully"
    elif focused_group["exit_code"] == 0:
        focused_class, focused_reason = "ENVIRONMENT_FAILURE", "historical grouped failure did not reproduce after isolated target execution"
    elif any(row["exit_code"] == 0 for row in default_target_exact_rows):
        focused_class, focused_reason = "WORKFLOW_DEFECT", "an exact failure under external CARGO_TARGET_DIR passed with the upstream-default target directory"
    elif individual_failures and any(row["exit_code"] != 0 for row in exact_rows):
        focused_class, focused_reason = "PROJECT_DEFECT", "at least one exact Rust test function fails in isolation under the declared toolchain"
    elif not individual_failures:
        focused_class, focused_reason = "WORKFLOW_DEFECT", "all 11 targets pass independently but the grouped invocation fails"
    else:
        focused_class, focused_reason = "UNKNOWN", "target-level failure reproduced but exact function evidence did not discriminate project and environment"

    if not toolchain_ready:
        all_class, all_reason = "TOOLCHAIN_FAILURE", "declared Rust 1.95.0 toolchain was unavailable or did not identify itself successfully"
    elif full_all["exit_code"] == 0:
        all_class, all_reason = "ENVIRONMENT_FAILURE", "historical all-targets failure did not reproduce"
    elif any(row["exit_code"] == 0 for row in default_target_exact_rows):
        all_class, all_reason = "WORKFLOW_DEFECT", "the shared exact failing test passes under the upstream-default target directory"
    elif individual_failures and {str(item).split("::", 1)[-1] for item in full_all["failing_test_ids"]} & {
        str(item).split("::", 1)[-1] for row in individual_failures for item in row["failing_test_ids"]
    }:
        all_class, all_reason = "PROJECT_DEFECT", "all-targets and isolated target evidence share an exact failing test ID"
    elif declared_control["exit_code"] == 0:
        all_class, all_reason = "PROJECT_DEFECT", "a target included only by the owner-required all-targets surface fails while the upstream default surface passes"
    else:
        all_class, all_reason = "UNKNOWN", "all-targets failure reproduced but the immediate cause needs manual review"

    lock = tomllib.loads((crate / "Cargo.lock").read_text())
    dependencies = sorted(
        ({"name": row.get("name"), "version": row.get("version"), "source": row.get("source")} for row in lock.get("package", [])),
        key=lambda row: (str(row["name"]), str(row["version"])),
    )
    source_dirty = subprocess.run(
        ["git", "-C", str(args.source), "status", "--porcelain"],
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    payload = {
        "schema": "veyra.stage6.targeted-rust-diagnostic.v1",
        "target_sha": TARGET,
        "workflow_sha": args.workflow_sha,
        "run_id": args.run_id,
        "historical_run_id": HISTORICAL_RUN_ID,
        "historical_workflow_sha": HISTORICAL_WORKFLOW_SHA,
        "source_dirty_after": bool(source_dirty),
        "toolchain_contract_ok": contract_ok,
        "historical_negative_commands": {
            "rust_full_all_targets": ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--all-targets"],
            "focused_11_targets": focused_display,
        },
        "commands": commands,
        "diagnoses": {
            "rust_full_all_targets": {"classification": all_class, "reason": all_reason},
            "rust_11_focused_targets": {"classification": focused_class, "reason": focused_reason},
        },
    }
    environment = {
        "schema": "veyra.stage6.targeted-rust-environment.v1",
        "target_sha": TARGET,
        "workflow_sha": args.workflow_sha,
        "run_id": args.run_id,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "declared_toolchain": toolchain.get("toolchain", {}).get("channel"),
        "declared_msrv": cargo_toml.get("package", {}).get("rust-version"),
        "cargo_lock_sha256": hashlib.sha256((crate / "Cargo.lock").read_bytes()).hexdigest(),
        "locked_dependencies": dependencies,
        "version_commands": version_rows,
    }
    (args.evidence / "RUST_CAUSAL_DIAGNOSTIC.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    (args.evidence / "RUN_ENVIRONMENT_DIAGNOSTIC_RUST.json").write_text(json.dumps(environment, indent=2, sort_keys=True) + "\n")
    return 0 if contract_ok and not source_dirty else 2


if __name__ == "__main__":
    raise SystemExit(main())
