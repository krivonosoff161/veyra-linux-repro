#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import tarfile
import tomllib
from pathlib import Path

from postfix_common import git_blob_sha1, run_command, standard_replacements

SCHEMA = "veyra.stage6.final-rust-validation.v2"
PROBLEM_FILE = Path("vam/native/tests/observer_worker_replay.rs")
PROBLEM_TEST = "wall_timeout_kills_the_owned_descendant_group"
PROBLEM_ID = f"observer_worker_replay::{PROBLEM_TEST}"
REGRESSION_TEST = "worker_test_target_dir_honors_external_cargo_target_dir"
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
CAUSAL_CATEGORY_KEYS = (
    "environment_failure",
    "toolchain_contract_failure",
    "compilation_failure",
    "test_failure",
    "proof_failure",
    "manifest_failure",
    "portability_failure",
    "workflow_evidence_binding_failure",
)


def causal_categories(*failed: str) -> dict[str, str]:
    unknown = set(failed) - set(CAUSAL_CATEGORY_KEYS)
    if unknown:
        raise ValueError(f"unknown causal categories: {sorted(unknown)}")
    return {name: "FAIL" if name in failed else "PASS" for name in CAUSAL_CATEGORY_KEYS}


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


def replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise RuntimeError(f"patch anchor count mismatch: {old!r}")
    return text.replace(old, new, 1)


def apply_repair(
    root: Path, expected_input_blob: str, expected_output_blob: str
) -> dict[str, str]:
    path = root / PROBLEM_FILE
    before = path.read_bytes()
    before_blob = git_blob_sha1(before)
    if before_blob != expected_input_blob:
        raise RuntimeError(f"input blob mismatch: {before_blob}")
    text = before.decode("utf-8")
    text = replace_once(text, "use std::path::Path;", "use std::path::{Path, PathBuf};")
    anchor = """fn legacy_child_process_lock() -> MutexGuard<'static, ()> {
    static LOCK: OnceLock<Mutex<()>> = OnceLock::new();
    LOCK.get_or_init(|| Mutex::new(())).lock().unwrap()
}
"""
    insertion = (
        anchor
        + """
fn worker_test_target_dir(cargo_target_dir: Option<std::ffi::OsString>) -> PathBuf {
    cargo_target_dir
        .map(PathBuf::from)
        .unwrap_or_else(|| Path::new(env!("CARGO_MANIFEST_DIR")).join("target"))
}

#[test]
fn worker_test_target_dir_honors_external_cargo_target_dir() {
    let external = PathBuf::from("external-cargo-target");
    assert_eq!(
        worker_test_target_dir(Some(external.clone().into_os_string())),
        external
    );
}
"""
    )
    text = replace_once(text, anchor, insertion)
    text = replace_once(
        text,
        '    let target = Path::new(env!("CARGO_MANIFEST_DIR")).join("target");',
        '    let target = worker_test_target_dir(std::env::var_os("CARGO_TARGET_DIR"));\n'
        "    fs::create_dir_all(&target).unwrap();",
    )
    after = text.encode("utf-8")
    after_blob = git_blob_sha1(after)
    if after_blob != expected_output_blob:
        raise RuntimeError(f"output blob mismatch: {after_blob}")
    path.write_bytes(after)
    return {"input_blob": before_blob, "output_blob": after_blob}


def exact_command() -> list[str]:
    return [
        "rustup",
        "run",
        "1.95.0",
        "cargo",
        "test",
        "--locked",
        "--test",
        "observer_worker_replay",
        PROBLEM_TEST,
        "--",
        "--exact",
        "--nocapture",
        "--test-threads=1",
    ]


def write_environment(
    evidence: Path,
    crate: Path,
    target_sha: str,
    workflow_sha: str,
    run_id: str,
    source_dirty_after: bool,
) -> None:
    toolchain = tomllib.loads(
        (crate / "rust-toolchain.toml").read_text(encoding="utf-8")
    )
    cargo_toml = tomllib.loads((crate / "Cargo.toml").read_text(encoding="utf-8"))
    environment = {
        "schema": "veyra.stage6.post-fix-rust-environment.v1",
        "target_sha": target_sha,
        "workflow_sha": workflow_sha,
        "run_id": str(run_id),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cargo_lock_sha256": hashlib.sha256(
            (crate / "Cargo.lock").read_bytes()
        ).hexdigest(),
        "declared_toolchain": toolchain.get("toolchain", {}).get("channel"),
        "declared_msrv": cargo_toml.get("package", {}).get("rust-version"),
        "source_dirty_after": source_dirty_after,
    }
    (evidence / "RUN_ENVIRONMENT_POST_FIX_RUST.json").write_text(
        json.dumps(environment, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--target-sha", required=True)
    parser.add_argument("--patch-parent", required=True)
    parser.add_argument("--patch-commit", required=True)
    parser.add_argument("--patch-tree", required=True)
    parser.add_argument("--input-blob", required=True)
    parser.add_argument("--output-blob", required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    args.work.mkdir(parents=True, exist_ok=True)
    replacements = standard_replacements(
        args.source, args.work, args.evidence, Path(__file__).parent.parent
    )
    env = os.environ.copy()
    commands: list[dict[str, object]] = []

    def run(
        name: str,
        argv: list[str],
        display: list[str],
        cwd: Path,
        command_env: dict[str, str],
        timeout: int,
        target: str | None = None,
    ) -> dict[str, object]:
        row = run_command(
            name, argv, display, cwd, command_env, replacements, timeout, target
        )
        commands.append(row)
        return row

    baseline_roots: list[Path] = []
    reproductions: list[dict[str, object]] = []
    for index in (1, 2):
        root = args.work / f"baseline-{index}"
        external = args.work / f"baseline-cargo-target-{index}"
        extract_exact_source(args.source, root, args.target_sha)
        baseline_roots.append(root)
        crate = root / "vam" / "native"
        manifest_target = crate / "target"
        external_pre = external.exists()
        manifest_pre = manifest_target.exists()
        run_env = env.copy()
        run_env["CARGO_TARGET_DIR"] = str(external)
        display = ["env", "CARGO_TARGET_DIR=<FRESH_EXTERNAL_TARGET>", *exact_command()]
        row = run(
            f"baseline_exact_reproduction_{index}",
            exact_command(),
            display,
            crate,
            run_env,
            1_800,
            "observer_worker_replay",
        )
        combined = f"{row['stdout_bounded']}\n{row['stderr_bounded']}"
        reproduced = (
            not external_pre
            and not manifest_pre
            and row["exit_code"] != 0
            and PROBLEM_TEST in combined
            and ("No such file or directory" in combined or "os error 2" in combined)
        )
        if reproduced and PROBLEM_ID not in row["failing_test_ids"]:
            row["failing_test_ids"] = sorted({*row["failing_test_ids"], PROBLEM_ID})
        reproductions.append(
            {
                "index": index,
                "reproduced": reproduced,
                "external_target_existed_before": external_pre,
                "manifest_local_target_existed_before": manifest_pre,
                "manifest_local_target_exists_after": manifest_target.exists(),
                "normalized_enoent_path": f"<WORK_ROOT>/baseline-{index}/vam/native/target/observer-worker-timeout-<PID>.sh",
                "command_name": row["name"],
            }
        )

    control_root = baseline_roots[1]
    control_crate = control_root / "vam" / "native"
    control_manifest_target = control_crate / "target"
    control_manifest_target.mkdir(parents=True, exist_ok=False)
    control_env = env.copy()
    control_env["CARGO_TARGET_DIR"] = str(args.work / "baseline-cargo-target-2")
    order_control = run(
        "baseline_order_dependence_control_after_manifest_target_creation",
        exact_command(),
        ["env", "CARGO_TARGET_DIR=<SAME_EXTERNAL_TARGET>", *exact_command()],
        control_crate,
        control_env,
        900,
        "observer_worker_replay",
    )
    defect_confirmed = (
        all(row["reproduced"] for row in reproductions)
        and order_control["exit_code"] == 0
    )
    if not defect_confirmed:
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
            "reproductions": reproductions,
            "order_dependence_control": {
                "manifest_target_created_after_failure": True,
                "status": "PASS" if order_control["exit_code"] == 0 else "FAIL",
            },
            "patch": None,
            "repair_clean_state": None,
            "repair_command_order": [],
            "results": {
                "current_upstream_defect": {
                    "status": "NOT_REPRODUCED_CURRENT_SHA",
                    "classification": "EXPECTED_NEGATIVE_RESULT",
                }
            },
            "production_semantics_changed": False,
            "source_dirty_after": bool(source_status.strip()),
            "failure_taxonomy": {
                "primary_classification": "EXPECTED_NEGATIVE_RESULT",
                "primary_causal_category": "test_failure",
                "reason": "DEFECT_NOT_REPRODUCED_CURRENT_SHA",
                "workflow_integrity": "PASS",
                "repair_behavior": "NOT_RUN",
                "causal_categories": causal_categories("test_failure"),
            },
            "decision": "WORKFLOW_FAILURE_UNRESOLVED",
            "overall": "FAIL",
        }
        (args.evidence / "POST_FIX_RUST_VALIDATION.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        write_environment(
            args.evidence,
            baseline_roots[0] / "vam" / "native",
            args.target_sha,
            args.workflow_sha,
            args.run_id,
            bool(source_status.strip()),
        )
        return 1

    repair_root = args.work / "repair-worktree"
    worktree = subprocess.run(
        [
            "git",
            "-C",
            str(args.source),
            "worktree",
            "add",
            "--detach",
            str(repair_root),
            args.target_sha,
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if worktree.returncode != 0:
        raise RuntimeError(worktree.stderr)
    patch_identity = apply_repair(repair_root, args.input_blob, args.output_blob)
    diff_check = run(
        "patch_diff_check",
        ["git", "diff", "--check"],
        ["git", "diff", "--check"],
        repair_root,
        env,
        60,
    )
    changed = subprocess.run(
        ["git", "-C", str(repair_root), "diff", "--name-only"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout.splitlines()
    subprocess.run(
        [
            "git",
            "-C",
            str(repair_root),
            "add",
            "--",
            str(PROBLEM_FILE).replace("\\", "/"),
        ],
        check=True,
    )
    actual_tree = subprocess.run(
        ["git", "-C", str(repair_root), "write-tree"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout.strip()
    diff_bytes = subprocess.run(
        [
            "git",
            "-C",
            str(repair_root),
            "diff",
            "--cached",
            "--binary",
            "--",
            str(PROBLEM_FILE).replace("\\", "/"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout
    patch_ok = (
        args.patch_parent == args.target_sha
        and patch_identity["input_blob"] == args.input_blob
        and patch_identity["output_blob"] == args.output_blob
        and changed == [str(PROBLEM_FILE).replace("\\", "/")]
        and diff_check["exit_code"] == 0
        and actual_tree == args.patch_tree
    )
    patch_manifest = {
        "schema": "veyra.stage6.rust-patch-manifest.v1",
        "target_sha": args.target_sha,
        "patch_parent": args.patch_parent,
        "declared_local_patch_commit": args.patch_commit,
        "expected_patch_tree": args.patch_tree,
        "actual_patch_tree": actual_tree,
        "input_file_blob": patch_identity["input_blob"],
        "output_file_blob": patch_identity["output_blob"],
        "changed_files": changed,
        "cached_diff_sha256": hashlib.sha256(diff_bytes).hexdigest(),
        "tree_verified": patch_ok,
        "workflow_sha": args.workflow_sha,
        "run_id": str(args.run_id),
    }
    (args.evidence / "PATCH_MANIFEST.json").write_text(
        json.dumps(patch_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    repair_crate = repair_root / "vam" / "native"
    toolchain = tomllib.loads(
        (repair_crate / "rust-toolchain.toml").read_text(encoding="utf-8")
    )
    cargo_toml = tomllib.loads(
        (repair_crate / "Cargo.toml").read_text(encoding="utf-8")
    )
    contract_ok = (
        toolchain.get("toolchain", {}).get("channel") == "1.95.0"
        and str(cargo_toml.get("package", {}).get("rust-version")) == "1.83"
    )
    repair_target = args.work / "repair-cargo-target"
    repair_env = env.copy()
    repair_env["CARGO_TARGET_DIR"] = str(repair_target)
    external_display = ["env", "CARGO_TARGET_DIR=<REPAIR_EXTERNAL_TARGET>"]
    repair_manifest_target = repair_crate / "target"
    repair_preconditions = {
        "measured_before_any_repair_cargo_rustc_rustfmt": True,
        "manifest_local_target_absent": not repair_manifest_target.exists(),
        "external_target_absent": not repair_target.exists(),
        "repair_export_distinct_from_external_target": repair_root.resolve()
        != repair_target.resolve(),
        "external_target_outside_repair_export": repair_root.resolve()
        not in repair_target.resolve().parents,
        "patch_tree_verified": patch_ok,
    }
    repair_command_start = len(commands)
    fixed_exact = run(
        "fixed_exact_external_target_first_repair_command",
        exact_command(),
        [*external_display, *exact_command()],
        repair_crate,
        repair_env,
        900,
        "observer_worker_replay",
    )
    post_unstaged = subprocess.run(
        ["git", "-C", str(repair_root), "diff", "--name-only"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout.splitlines()
    post_cached = subprocess.run(
        ["git", "-C", str(repair_root), "diff", "--cached", "--name-only"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout.splitlines()
    post_tree = subprocess.run(
        ["git", "-C", str(repair_root), "write-tree"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout.strip()
    residual_helpers = sorted(
        path.name
        for pattern in ("observer-worker-timeout-*.sh", "observer-worker-timeout-*.pid")
        for path in repair_target.glob(pattern)
    )
    repair_postconditions = {
        "measured_immediately_after_first_repair_cargo_command": True,
        "exact_test_exit_code": fixed_exact["exit_code"],
        "manifest_local_target_absent": not repair_manifest_target.exists(),
        "external_target_exists": repair_target.is_dir(),
        "residual_helper_or_pid_files": residual_helpers,
        "helper_pid_cleanup_complete": not residual_helpers,
        "unstaged_changes": post_unstaged,
        "cached_changes": post_cached,
        "unexpected_source_changes": post_unstaged != []
        or post_cached != [str(PROBLEM_FILE).replace("\\", "/")],
        "patch_tree_still_exact": post_tree == args.patch_tree,
        "production_files_changed": changed != [str(PROBLEM_FILE).replace("\\", "/")],
    }
    clean_state_pass = (
        all(repair_preconditions.values())
        and fixed_exact["exit_code"] == 0
        and repair_postconditions["manifest_local_target_absent"]
        and repair_postconditions["external_target_exists"]
        and repair_postconditions["helper_pid_cleanup_complete"]
        and not repair_postconditions["unexpected_source_changes"]
        and repair_postconditions["patch_tree_still_exact"]
        and not repair_postconditions["production_files_changed"]
    )
    measurement_integrity = (
        all(repair_preconditions.values())
        and repair_postconditions[
            "measured_immediately_after_first_repair_cargo_command"
        ]
        and not repair_postconditions["unexpected_source_changes"]
        and repair_postconditions["patch_tree_still_exact"]
        and not repair_postconditions["production_files_changed"]
    )
    repair_behavior_ok = (
        fixed_exact["exit_code"] == 0
        and repair_postconditions["manifest_local_target_absent"]
        and repair_postconditions["external_target_exists"]
        and repair_postconditions["helper_pid_cleanup_complete"]
    )
    if not clean_state_pass:
        source_status = subprocess.run(
            ["git", "-C", str(args.source), "status", "--porcelain"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        ).stdout
        failure_class = (
            "PROJECT_DEFECT"
            if measurement_integrity and not repair_behavior_ok
            else "WORKFLOW_DEFECT"
        )
        decision = (
            "CONFIRMED_BUT_REPAIR_FAILED"
            if failure_class == "PROJECT_DEFECT"
            else "WORKFLOW_FAILURE_UNRESOLVED"
        )
        payload = {
            "schema": SCHEMA,
            "target_sha": args.target_sha,
            "workflow_sha": args.workflow_sha,
            "run_id": str(args.run_id),
            "commands": commands,
            "reproductions": reproductions,
            "order_dependence_control": {
                "manifest_target_created_after_failure": True,
                "status": "PASS" if order_control["exit_code"] == 0 else "FAIL",
            },
            "patch": patch_manifest,
            "repair_clean_state": {
                "preconditions": repair_preconditions,
                "postconditions": repair_postconditions,
                "status": "FAIL",
            },
            "repair_command_order": [
                row["name"] for row in commands[repair_command_start:]
            ],
            "results": {
                "current_upstream_defect": {
                    "status": "CONFIRMED",
                    "classification": "PROJECT_DEFECT",
                },
                "rust_repair": {"status": "FAIL", "classification": failure_class},
            },
            "failure_taxonomy": {
                "primary_classification": failure_class,
                "primary_causal_category": (
                    "portability_failure"
                    if failure_class == "PROJECT_DEFECT"
                    else "manifest_failure"
                ),
                "reason": "REPAIR_BEHAVIOR_FAILED"
                if failure_class == "PROJECT_DEFECT"
                else "CLEAN_STATE_EVIDENCE_INVALID",
                "workflow_integrity": "PASS" if measurement_integrity else "FAIL",
                "repair_behavior": "PASS" if repair_behavior_ok else "FAIL",
                "causal_categories": (
                    causal_categories("test_failure", "portability_failure")
                    if failure_class == "PROJECT_DEFECT"
                    else causal_categories(
                        "manifest_failure", "workflow_evidence_binding_failure"
                    )
                ),
            },
            "production_semantics_changed": repair_postconditions[
                "production_files_changed"
            ],
            "source_dirty_after": bool(source_status.strip()),
            "decision": decision,
            "overall": "FAIL",
        }
        (args.evidence / "POST_FIX_RUST_VALIDATION.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        write_environment(
            args.evidence,
            repair_crate,
            args.target_sha,
            args.workflow_sha,
            args.run_id,
            bool(source_status.strip()),
        )
        return 1
    regression = run(
        "external_target_selection_regression",
        [
            "rustup",
            "run",
            "1.95.0",
            "cargo",
            "test",
            "--locked",
            "--test",
            "observer_worker_replay",
            REGRESSION_TEST,
            "--",
            "--exact",
            "--nocapture",
            "--test-threads=1",
        ],
        [
            *external_display,
            "rustup",
            "run",
            "1.95.0",
            "cargo",
            "test",
            "--locked",
            "--test",
            "observer_worker_replay",
            REGRESSION_TEST,
            "--",
            "--exact",
            "--nocapture",
            "--test-threads=1",
        ],
        repair_crate,
        repair_env,
        600,
        "observer_worker_replay",
    )
    fmt = run(
        "rustfmt_check",
        ["rustup", "run", "1.95.0", "cargo", "fmt", "--all", "--", "--check"],
        ["rustup", "run", "1.95.0", "cargo", "fmt", "--all", "--", "--check"],
        repair_crate,
        repair_env,
        300,
    )
    compile_all = run(
        "compile_only_all_targets",
        [
            "rustup",
            "run",
            "1.95.0",
            "cargo",
            "test",
            "--locked",
            "--all-targets",
            "--no-run",
        ],
        [
            *external_display,
            "rustup",
            "run",
            "1.95.0",
            "cargo",
            "test",
            "--locked",
            "--all-targets",
            "--no-run",
        ],
        repair_crate,
        repair_env,
        1_800,
    )
    default_root = args.work / "repair-default-control"
    extract_exact_source(args.source, default_root, args.target_sha)
    apply_repair(default_root, args.input_blob, args.output_blob)
    default_env = env.copy()
    default_env.pop("CARGO_TARGET_DIR", None)
    fixed_default = run(
        "fixed_exact_default_target",
        exact_command(),
        ["env", "-u", "CARGO_TARGET_DIR", *exact_command()],
        default_root / "vam" / "native",
        default_env,
        1_800,
        "observer_worker_replay",
    )
    worker_target = run(
        "observer_worker_replay_full_target",
        [
            "rustup",
            "run",
            "1.95.0",
            "cargo",
            "test",
            "--locked",
            "--test",
            "observer_worker_replay",
        ],
        [
            *external_display,
            "rustup",
            "run",
            "1.95.0",
            "cargo",
            "test",
            "--locked",
            "--test",
            "observer_worker_replay",
        ],
        repair_crate,
        repair_env,
        1_800,
        "observer_worker_replay",
    )
    focused_command = ["rustup", "run", "1.95.0", "cargo", "test", "--locked"]
    for target in FOCUSED_TARGETS:
        focused_command.extend(("--test", target))
    focused = run(
        "focused_11_targets",
        focused_command,
        [*external_display, *focused_command],
        repair_crate,
        repair_env,
        2_400,
    )
    all_targets = run(
        "full_all_targets",
        ["rustup", "run", "1.95.0", "cargo", "test", "--locked", "--all-targets"],
        [
            *external_display,
            "rustup",
            "run",
            "1.95.0",
            "cargo",
            "test",
            "--locked",
            "--all-targets",
        ],
        repair_crate,
        repair_env,
        3_600,
    )
    rustc_195 = run(
        "rustc_1_95_identity",
        ["rustup", "run", "1.95.0", "rustc", "-Vv"],
        ["rustup", "run", "1.95.0", "rustc", "-Vv"],
        repair_crate,
        repair_env,
        60,
    )
    cargo_195 = run(
        "cargo_1_95_identity",
        ["rustup", "run", "1.95.0", "cargo", "-Vv"],
        ["rustup", "run", "1.95.0", "cargo", "-Vv"],
        repair_crate,
        repair_env,
        60,
    )
    rustc_183 = run(
        "rustc_1_83_identity",
        ["rustup", "run", "1.83.0", "rustc", "-Vv"],
        ["rustup", "run", "1.83.0", "rustc", "-Vv"],
        repair_crate,
        repair_env,
        60,
    )
    msrv = run(
        "declared_msrv_gate",
        ["rustup", "run", "1.83.0", "cargo", "test", "--locked"],
        [*external_display, "rustup", "run", "1.83.0", "cargo", "test", "--locked"],
        repair_crate,
        repair_env,
        3_600,
    )
    independent_target = args.work / "repair-order-independent-target"
    independent_env = env.copy()
    independent_env["CARGO_TARGET_DIR"] = str(independent_target)
    order_independent = run(
        "post_fix_order_independent_fresh_external_target",
        exact_command(),
        ["env", "CARGO_TARGET_DIR=<SECOND_FRESH_EXTERNAL_TARGET>", *exact_command()],
        repair_crate,
        independent_env,
        1_800,
        "observer_worker_replay",
    )
    required_post = (
        fixed_exact,
        rustc_195,
        cargo_195,
        rustc_183,
        fmt,
        compile_all,
        regression,
        fixed_default,
        worker_target,
        focused,
        all_targets,
        msrv,
        order_independent,
    )
    toolchain_ok = (
        contract_ok
        and rustc_195["exit_code"] == 0
        and cargo_195["exit_code"] == 0
        and rustc_183["exit_code"] == 0
    )
    matrix_ok = patch_ok and all(row["exit_code"] == 0 for row in required_post)
    repair_validated = toolchain_ok and matrix_ok
    source_status = subprocess.run(
        ["git", "-C", str(args.source), "status", "--porcelain"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    ).stdout
    source_clean = not source_status.strip()
    overall = (
        defect_confirmed and clean_state_pass and repair_validated and source_clean
    )
    if overall:
        decision = "CONFIRMED_AND_REPAIRED"
        primary_classification = "PASS"
        primary_causal_category = None
        failure_reason = None
        final_causal_categories = causal_categories()
    elif not source_clean:
        decision = "WORKFLOW_FAILURE_UNRESOLVED"
        primary_classification = "WORKFLOW_DEFECT"
        primary_causal_category = "workflow_evidence_binding_failure"
        failure_reason = "FETCHED_UPSTREAM_DIRTY_AFTER_VALIDATION"
        final_causal_categories = causal_categories("workflow_evidence_binding_failure")
    elif not toolchain_ok:
        decision = "WORKFLOW_FAILURE_UNRESOLVED"
        primary_classification = "TOOLCHAIN_FAILURE"
        primary_causal_category = "toolchain_contract_failure"
        failure_reason = "DECLARED_RUST_TOOLCHAIN_GATE_FAILED"
        final_causal_categories = causal_categories("toolchain_contract_failure")
    elif fmt["exit_code"] != 0 or compile_all["exit_code"] != 0:
        decision = "CONFIRMED_BUT_REPAIR_FAILED"
        primary_classification = "PROJECT_DEFECT"
        primary_causal_category = "compilation_failure"
        failure_reason = "RUSTFMT_OR_COMPILE_GATE_FAILED"
        final_causal_categories = causal_categories("compilation_failure")
    else:
        decision = "CONFIRMED_BUT_REPAIR_FAILED"
        primary_classification = "PROJECT_DEFECT"
        primary_causal_category = "test_failure"
        failure_reason = "REPAIR_OR_POST_REPAIR_RUST_GATE_FAILED"
        final_causal_categories = causal_categories(
            "test_failure", "portability_failure"
        )
    payload = {
        "schema": SCHEMA,
        "target_sha": args.target_sha,
        "workflow_sha": args.workflow_sha,
        "run_id": str(args.run_id),
        "commands": commands,
        "reproductions": reproductions,
        "order_dependence_control": {
            "manifest_target_created_after_failure": True,
            "status": "PASS" if order_control["exit_code"] == 0 else "FAIL",
        },
        "patch": patch_manifest,
        "repair_clean_state": {
            "preconditions": repair_preconditions,
            "postconditions": repair_postconditions,
            "status": "PASS" if clean_state_pass else "FAIL",
        },
        "repair_command_order": [
            row["name"] for row in commands[repair_command_start:]
        ],
        "results": {
            "current_upstream_defect": {
                "status": "CONFIRMED" if defect_confirmed else "NOT_CONFIRMED",
                "classification": "PROJECT_DEFECT" if defect_confirmed else "UNKNOWN",
            },
            "rust_repair": {
                "status": "PASS" if repair_validated else "FAIL",
                "classification": "PASS"
                if repair_validated
                else primary_classification,
            },
            "focused_11_targets": {
                "status": "PASS" if focused["exit_code"] == 0 else "FAIL"
            },
            "full_all_targets": {
                "status": "PASS" if all_targets["exit_code"] == 0 else "FAIL"
            },
            "rust_1_95_gate": {
                "status": "PASS" if rustc_195["exit_code"] == 0 else "FAIL"
            },
            "declared_msrv_gate": {
                "status": "PASS" if msrv["exit_code"] == 0 else "FAIL"
            },
            "order_independence": {
                "status": "PASS" if order_independent["exit_code"] == 0 else "FAIL"
            },
        },
        "failure_taxonomy": {
            "primary_classification": primary_classification,
            "primary_causal_category": primary_causal_category,
            "reason": failure_reason,
            "workflow_integrity": "PASS",
            "repair_behavior": "PASS" if matrix_ok else "FAIL",
            "toolchain_contract": "PASS" if toolchain_ok else "TOOLCHAIN_FAILURE",
            "causal_categories": final_causal_categories,
        },
        "production_semantics_changed": changed
        != [str(PROBLEM_FILE).replace("\\", "/")],
        "manifest_local_target_absent_before_and_after_first_repair_test": (
            repair_preconditions["manifest_local_target_absent"]
            and repair_postconditions["manifest_local_target_absent"]
        ),
        "source_dirty_after": bool(source_status.strip()),
        "decision": decision,
        "overall": "PASS" if overall else "FAIL",
    }
    (args.evidence / "POST_FIX_RUST_VALIDATION.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    write_environment(
        args.evidence,
        repair_crate,
        args.target_sha,
        args.workflow_sha,
        args.run_id,
        bool(source_status.strip()),
    )
    return 0 if overall else 1


if __name__ == "__main__":
    raise SystemExit(main())
