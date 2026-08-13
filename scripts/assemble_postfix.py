#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

REPORT_SCHEMAS = {
    "POST_FIX_PYTHON_VALIDATION.json": "veyra.stage6.final-python-validation.v2",
    "RUN_ENVIRONMENT_POST_FIX_PYTHON.json": "veyra.stage6.post-fix-python-environment.v1",
    "POST_FIX_RUST_VALIDATION.json": "veyra.stage6.final-rust-validation.v2",
    "RUN_ENVIRONMENT_POST_FIX_RUST.json": "veyra.stage6.post-fix-rust-environment.v1",
    "PATCH_MANIFEST.json": "veyra.stage6.rust-patch-manifest.v1",
}
IDENTITY_SCHEMAS = {
    "UPSTREAM_IDENTITY_POST_FIX_PYTHON.json": "veyra.stage6.upstream-identity.v2",
    "UPSTREAM_IDENTITY_POST_FIX_RUST.json": "veyra.stage6.upstream-identity.v2",
}
EXPECTED_INPUT_FILES = {
    "stage6-post-fix-python-a31eb69/POST_FIX_PYTHON_VALIDATION.json",
    "stage6-post-fix-python-a31eb69/RUN_ENVIRONMENT_POST_FIX_PYTHON.json",
    "stage6-post-fix-python-a31eb69/UPSTREAM_IDENTITY_POST_FIX_PYTHON.json",
    "stage6-post-fix-rust-a31eb69/PATCH_MANIFEST.json",
    "stage6-post-fix-rust-a31eb69/POST_FIX_RUST_VALIDATION.json",
    "stage6-post-fix-rust-a31eb69/RUN_ENVIRONMENT_POST_FIX_RUST.json",
    "stage6-post-fix-rust-a31eb69/UPSTREAM_IDENTITY_POST_FIX_RUST.json",
}
CAUSAL_CATEGORY_KEYS = {
    "environment_failure",
    "toolchain_contract_failure",
    "compilation_failure",
    "test_failure",
    "proof_failure",
    "manifest_failure",
    "portability_failure",
    "workflow_evidence_binding_failure",
}
EXPECTED_REPAIR_ORDER = [
    "fixed_exact_external_target_first_repair_command",
    "external_target_selection_regression",
    "rustfmt_check",
    "compile_only_all_targets",
    "fixed_exact_default_target",
    "observer_worker_replay_full_target",
    "focused_11_targets",
    "full_all_targets",
    "rustc_1_95_identity",
    "cargo_1_95_identity",
    "rustc_1_83_identity",
    "declared_msrv_gate",
    "post_fix_order_independent_fresh_external_target",
]


def exact_int(value: object, expected: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value == expected


def is_hex_digest(value: object, length: int) -> bool:
    return (
        isinstance(value, str)
        and len(value) == length
        and all(character in "0123456789abcdef" for character in value)
    )


def command_by_name(payload: dict[str, object], name: str) -> dict[str, object] | None:
    commands = payload.get("commands")
    if not isinstance(commands, list):
        return None
    rows = [
        row for row in commands if isinstance(row, dict) and row.get("name") == name
    ]
    return rows[0] if len(rows) == 1 else None


def write_errors(path: Path, errors: list[str]) -> int:
    (path / "POST_FIX_ASSEMBLY_ERRORS.json").write_text(
        json.dumps(
            {"schema": "veyra.stage6.final-assembly-errors.v2", "errors": errors},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return 2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--collected", type=Path, required=True)
    parser.add_argument("--target-sha", required=True)
    parser.add_argument("--patch-commit", required=True)
    parser.add_argument("--patch-tree", required=True)
    parser.add_argument("--input-blob", required=True)
    parser.add_argument("--output-blob", required=True)
    parser.add_argument("--elan-sha256", required=True)
    parser.add_argument("--elan-archive-sha256", required=True)
    parser.add_argument("--lean-sha256", required=True)
    parser.add_argument("--lean-archive-sha256", required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    args.collected.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    payloads: dict[str, dict[str, object]] = {}

    if args.inputs.is_symlink() or not args.inputs.is_dir():
        errors.append("input evidence root missing, symlinked, or not a directory")
        return write_errors(args.collected, errors)
    actual_input_files: set[str] = set()
    actual_input_dirs: set[str] = set()
    for entry in args.inputs.rglob("*"):
        relative = entry.relative_to(args.inputs).as_posix()
        if entry.is_symlink():
            errors.append(f"input member is a symlink: {relative}")
        elif entry.is_dir():
            actual_input_dirs.add(relative)
        elif entry.is_file():
            actual_input_files.add(relative)
        else:
            errors.append(f"input member has unsupported type: {relative}")
    expected_input_dirs = {
        str(Path(path).parent).replace("\\", "/") for path in EXPECTED_INPUT_FILES
    }
    unexpected_files = sorted(actual_input_files - EXPECTED_INPUT_FILES)
    missing_files = sorted(EXPECTED_INPUT_FILES - actual_input_files)
    unexpected_dirs = sorted(actual_input_dirs - expected_input_dirs)
    missing_dirs = sorted(expected_input_dirs - actual_input_dirs)
    if unexpected_files:
        errors.append(f"unexpected input files: {unexpected_files}")
    if missing_files:
        errors.append(f"missing input files: {missing_files}")
    if unexpected_dirs:
        errors.append(f"unexpected input directories: {unexpected_dirs}")
    if missing_dirs:
        errors.append(f"missing input directories: {missing_dirs}")

    for name, schema in REPORT_SCHEMAS.items():
        matches = list(args.inputs.rglob(name))
        if len(matches) != 1:
            errors.append(f"{name}: expected exactly one file, found {len(matches)}")
            continue
        try:
            data = json.loads(matches[0].read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{name}: invalid JSON: {type(exc).__name__}")
            continue
        if not isinstance(data, dict):
            errors.append(f"{name}: top-level JSON must be an object")
            continue
        if data.get("schema") != schema:
            errors.append(f"{name}: schema mismatch")
        if data.get("target_sha") != args.target_sha:
            errors.append(f"{name}: target_sha mismatch")
        if data.get("workflow_sha") != args.workflow_sha:
            errors.append(f"{name}: workflow_sha mismatch")
        if data.get("run_id") != str(args.run_id):
            errors.append(f"{name}: run_id mismatch")
        if (
            name != "PATCH_MANIFEST.json"
            and data.get("source_dirty_after") is not False
        ):
            errors.append(f"{name}: source clean-state field missing or false")
        payloads[name] = data
        shutil.copy2(matches[0], args.collected / name)

    identities: dict[str, dict[str, object]] = {}
    for name, schema in IDENTITY_SCHEMAS.items():
        matches = list(args.inputs.rglob(name))
        if len(matches) != 1:
            errors.append(f"{name}: expected exactly one file, found {len(matches)}")
            continue
        try:
            data = json.loads(matches[0].read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{name}: invalid JSON: {type(exc).__name__}")
            continue
        if not isinstance(data, dict):
            errors.append(f"{name}: top-level JSON must be an object")
            continue
        if data.get("schema") != schema:
            errors.append(f"{name}: schema mismatch")
        if (
            data.get("actual_sha") != args.target_sha
            or data.get("expected_sha") != args.target_sha
        ):
            errors.append(f"{name}: upstream SHA mismatch")
        if data.get("dirty") is not False:
            errors.append(f"{name}: upstream checkout dirty")
        if data.get("problem_blob") != args.input_blob:
            errors.append(f"{name}: upstream problem blob mismatch")
        if (
            data.get("actual_remote") != "https://github.com/Justsomebuddy/veyra.git"
            or data.get("expected_remote")
            != "https://github.com/Justsomebuddy/veyra.git"
        ):
            errors.append(f"{name}: upstream remote mismatch")
        if not isinstance(data.get("commit_timestamp"), str) or not data.get(
            "commit_timestamp"
        ):
            errors.append(f"{name}: commit timestamp missing")
        if data.get("workflow_sha") != args.workflow_sha:
            errors.append(f"{name}: workflow_sha mismatch")
        if data.get("run_id") != str(args.run_id):
            errors.append(f"{name}: run_id mismatch")
        identities[name] = data
        shutil.copy2(matches[0], args.collected / name)

    if any(name not in payloads for name in REPORT_SCHEMAS) or any(
        name not in identities for name in IDENTITY_SCHEMAS
    ):
        return write_errors(args.collected, errors)

    patch = payloads["PATCH_MANIFEST.json"]
    if patch.get("patch_parent") != args.target_sha:
        errors.append("patch parent mismatch")
    if patch.get("declared_local_patch_commit") != args.patch_commit:
        errors.append("patch commit mismatch")
    if (
        patch.get("expected_patch_tree") != args.patch_tree
        or patch.get("actual_patch_tree") != args.patch_tree
    ):
        errors.append("patch tree mismatch")
    if patch.get("tree_verified") is not True:
        errors.append("patch tree not verified")
    if (
        patch.get("input_file_blob") != args.input_blob
        or patch.get("output_file_blob") != args.output_blob
    ):
        errors.append("patch input/output blob mismatch")
    if patch.get("changed_files") != ["vam/native/tests/observer_worker_replay.rs"]:
        errors.append("patch changed-file set mismatch")
    if not is_hex_digest(patch.get("cached_diff_sha256"), 64):
        errors.append("patch cached-diff digest missing or invalid")

    python_environment = payloads["RUN_ENVIRONMENT_POST_FIX_PYTHON.json"]
    for field in ("platform", "machine", "python"):
        if not isinstance(
            python_environment.get(field), str
        ) or not python_environment.get(field):
            errors.append(f"Python environment field missing: {field}")
    if not is_hex_digest(python_environment.get("requirements_sha256"), 64):
        errors.append("Python requirements digest missing or invalid")
    rust_environment = payloads["RUN_ENVIRONMENT_POST_FIX_RUST.json"]
    for field in ("platform", "machine"):
        if not isinstance(rust_environment.get(field), str) or not rust_environment.get(
            field
        ):
            errors.append(f"Rust environment field missing: {field}")
    if not is_hex_digest(rust_environment.get("cargo_lock_sha256"), 64):
        errors.append("Rust Cargo.lock digest missing or invalid")
    if rust_environment.get("declared_toolchain") != "1.95.0":
        errors.append("Rust declared toolchain mismatch")
    if str(rust_environment.get("declared_msrv")) != "1.83":
        errors.append("Rust declared MSRV mismatch")

    python = payloads["POST_FIX_PYTHON_VALIDATION.json"]
    if python.get("python_verdict") != "PASS" or python.get("overall") != "PASS":
        errors.append("Python evidence is not a positive final validation")
    selector = python.get("selector_probe")
    if not isinstance(selector, dict):
        errors.append("Python selector probe missing")
        selector = {}
    expected_selector = {
        "elan_executable_expected_sha256": args.elan_sha256,
        "elan_archive_expected_sha256": args.elan_archive_sha256,
        "lean_executable_expected_sha256": args.lean_sha256,
        "lean_archive_expected_sha256": args.lean_archive_sha256,
    }
    if selector.get("elan_release_url") != (
        "https://github.com/leanprover/elan/releases/download/v4.2.3/elan-x86_64-unknown-linux-gnu.tar.gz"
    ):
        errors.append("Python selector elan provenance URL mismatch")
    if selector.get("lean_release_url") != (
        "https://github.com/leanprover/lean4/releases/download/v4.30.0-rc2/lean-4.30.0-rc2-linux.tar.zst"
    ):
        errors.append("Python selector Lean provenance URL mismatch")
    for field, expected in expected_selector.items():
        if selector.get(field) != expected:
            errors.append(f"Python selector expected hash mismatch: {field}")
    for phase in ("initial", "pre_validation", "post_validation"):
        snapshot = selector.get(phase)
        if not isinstance(snapshot, dict):
            errors.append(f"Python selector snapshot missing: {phase}")
            continue
        for field in (
            "elan_executable_exists",
            "elan_executable_sha256_matches",
            "elan_archive_sha256_matches",
            "lean_executable_exists",
            "lean_executable_sha256_matches",
            "lean_archive_sha256_matches",
            "child_path_prefix_is_attested_parent",
            "hash_and_path_custody_ok",
            "toolchain_commands_ok",
            "overall",
        ):
            if snapshot.get(field) is not True:
                errors.append(f"Python selector {phase} predicate failed: {field}")
        for field, expected in (
            ("elan_executable_actual_sha256", args.elan_sha256),
            ("elan_archive_actual_sha256", args.elan_archive_sha256),
            ("lean_executable_actual_sha256", args.lean_sha256),
            ("lean_archive_actual_sha256", args.lean_archive_sha256),
        ):
            if snapshot.get(field) != expected:
                errors.append(f"Python selector {phase} hash mismatch: {field}")
        for field in (
            "absolute_elan_exit_code",
            "pinned_lean_exit_code",
            "child_resolver_exit_code",
            "path_elan_exit_code",
        ):
            if not exact_int(snapshot.get(field), 0):
                errors.append(f"Python selector {phase} exit code invalid: {field}")

    taxonomy = python.get("failure_taxonomy")
    if not isinstance(taxonomy, dict):
        errors.append("Python failure taxonomy missing")
    else:
        if taxonomy.get("primary_failure_command") is not None:
            errors.append("Python PASS has a primary failure command")
        if taxonomy.get("primary_classification") != "PASS":
            errors.append("Python PASS taxonomy classification mismatch")
        for field in (
            "selector_custody_classification",
            "selector_execution_classification",
            "technical_setup_classification",
            "upstream_check_classification",
        ):
            if taxonomy.get(field) != "PASS":
                errors.append(f"Python PASS taxonomy component mismatch: {field}")
        if taxonomy.get("reported_ids_are_not_claimed_independent_causes") is not True:
            errors.append("Python bounded failure taxonomy marker missing")

    py_results = python.get("results")
    if not isinstance(py_results, dict):
        errors.append("Python results missing")
        py_results = {}
    for field in (
        "certificate_entrypoint",
        "certificate_decomposition",
        "pytest_collection",
        "unrestricted_python_pytest",
    ):
        row = py_results.get(field)
        if not isinstance(row, dict) or row.get("status") != "PASS":
            errors.append(f"Python result not PASS: {field}")
    python_commands = [
        "python_identity",
        "pip_identity",
        "tracked_ci_dependency_install",
        "package_install",
    ]
    python_commands.extend(
        [
            f"{phase}_{suffix}"
            for phase in ("initial", "pre_validation", "post_validation")
            for suffix in (
                "absolute_elan_identity",
                "absolute_elan_pinned_lean_selector",
                "python_child_resolves_attested_elan",
                "python_child_path_elan_identity",
            )
        ]
    )
    python_commands.extend(
        [
            "ephemeral_git_init",
            "ephemeral_git_index",
            "dependency_inventory",
            "pytest_collection",
            "certificate_entrypoint",
            "certificate_decomposition",
            "unrestricted_pytest",
        ]
    )
    for name in python_commands:
        row = command_by_name(python, name)
        if row is None or not exact_int(row.get("exit_code"), 0):
            errors.append(f"Python required command missing or failed: {name}")

    rust = payloads["POST_FIX_RUST_VALIDATION.json"]
    if (
        rust.get("decision") != "CONFIRMED_AND_REPAIRED"
        or rust.get("overall") != "PASS"
    ):
        errors.append("Rust evidence is not CONFIRMED_AND_REPAIRED")
    reproductions = rust.get("reproductions")
    if not isinstance(reproductions, list) or len(reproductions) != 2:
        errors.append("Rust requires exactly two baseline reproductions")
        reproductions = []
    for index, row in enumerate(reproductions, start=1):
        if not isinstance(row, dict):
            errors.append(f"Rust reproduction {index} is not an object")
            continue
        if not exact_int(row.get("index"), index):
            errors.append(f"Rust reproduction {index} index invalid")
        for field, expected in (
            ("reproduced", True),
            ("external_target_existed_before", False),
            ("manifest_local_target_existed_before", False),
            ("manifest_local_target_exists_after", False),
        ):
            if row.get(field) is not expected:
                errors.append(f"Rust reproduction {index} predicate mismatch: {field}")
        command = command_by_name(rust, f"baseline_exact_reproduction_{index}")
        if command is None or not exact_int(command.get("exit_code"), 101):
            errors.append(f"Rust reproduction {index} must exit exactly 101")
        if (
            command is None
            or "observer_worker_replay::wall_timeout_kills_the_owned_descendant_group"
            not in command.get("failing_test_ids", [])
        ):
            errors.append(f"Rust reproduction {index} missing exact failing test ID")

    order_control = command_by_name(
        rust, "baseline_order_dependence_control_after_manifest_target_creation"
    )
    if order_control is None or not exact_int(order_control.get("exit_code"), 0):
        errors.append("Rust baseline order-dependence control failed")
    if rust.get("repair_command_order") != EXPECTED_REPAIR_ORDER:
        errors.append("Rust repair command order mismatch")
    clean_state = rust.get("repair_clean_state")
    if not isinstance(clean_state, dict) or clean_state.get("status") != "PASS":
        errors.append("Rust clean-state proof missing or failed")
    else:
        pre = clean_state.get("preconditions")
        post = clean_state.get("postconditions")
        if not isinstance(pre, dict) or not isinstance(post, dict):
            errors.append("Rust clean-state nested evidence missing")
        else:
            for field in (
                "measured_before_any_repair_cargo_rustc_rustfmt",
                "manifest_local_target_absent",
                "external_target_absent",
                "repair_export_distinct_from_external_target",
                "external_target_outside_repair_export",
                "patch_tree_verified",
            ):
                if pre.get(field) is not True:
                    errors.append(f"Rust precondition failed: {field}")
            for field in (
                "measured_immediately_after_first_repair_cargo_command",
                "manifest_local_target_absent",
                "external_target_exists",
                "helper_pid_cleanup_complete",
                "patch_tree_still_exact",
            ):
                if post.get(field) is not True:
                    errors.append(f"Rust postcondition failed: {field}")
            if not exact_int(post.get("exact_test_exit_code"), 0):
                errors.append("Rust first repaired exact-test exit code invalid")
            if post.get("unexpected_source_changes") is not False:
                errors.append("Rust repair export has unexpected source changes")
            if post.get("production_files_changed") is not False:
                errors.append("Rust repair changed production files")
    if rust.get("production_semantics_changed") is not False:
        errors.append("Rust producer reports production semantics changed")
    if (
        rust.get("manifest_local_target_absent_before_and_after_first_repair_test")
        is not True
    ):
        errors.append("Rust before/after manifest-target assertion missing")
    rs_results = rust.get("results")
    if not isinstance(rs_results, dict):
        errors.append("Rust results missing")
        rs_results = {}
    required_result_statuses = {
        "current_upstream_defect": "CONFIRMED",
        "rust_repair": "PASS",
        "focused_11_targets": "PASS",
        "full_all_targets": "PASS",
        "rust_1_95_gate": "PASS",
        "declared_msrv_gate": "PASS",
        "order_independence": "PASS",
    }
    for name, status in required_result_statuses.items():
        result = rs_results.get(name)
        if not isinstance(result, dict) or result.get("status") != status:
            errors.append(f"Rust result status mismatch: {name}")
    for name in EXPECTED_REPAIR_ORDER:
        row = command_by_name(rust, name)
        if row is None or not exact_int(row.get("exit_code"), 0):
            errors.append(f"Rust required command missing or failed: {name}")
    rust_taxonomy = rust.get("failure_taxonomy")
    if not isinstance(rust_taxonomy, dict):
        errors.append("Rust failure taxonomy missing")
    else:
        if rust_taxonomy.get("primary_classification") != "PASS":
            errors.append("Rust PASS primary classification mismatch")
        if rust_taxonomy.get("primary_causal_category") is not None:
            errors.append("Rust PASS has a primary causal category")
        if rust_taxonomy.get("reason") is not None:
            errors.append("Rust PASS has a failure reason")
        if rust_taxonomy.get("workflow_integrity") != "PASS":
            errors.append("Rust PASS workflow integrity mismatch")
        if rust_taxonomy.get("repair_behavior") != "PASS":
            errors.append("Rust PASS repair behavior mismatch")
        if rust_taxonomy.get("toolchain_contract") != "PASS":
            errors.append("Rust PASS toolchain contract mismatch")
        categories = rust_taxonomy.get("causal_categories")
        if not isinstance(categories, dict) or set(categories) != CAUSAL_CATEGORY_KEYS:
            errors.append("Rust causal category set missing or invalid")
        elif any(value != "PASS" for value in categories.values()):
            errors.append("Rust PASS has a failed causal category")

    if errors:
        return write_errors(args.collected, errors)

    lines = [
        "# Stage 6 post-fix Linux validation",
        "",
        f"- upstream SHA: `{args.target_sha}`",
        f"- technical workflow SHA: `{args.workflow_sha}`",
        f"- run ID: `{args.run_id}`",
        f"- local patch commit: `{args.patch_commit}`",
        f"- verified patch tree: `{args.patch_tree}`",
        "- evidence status: `STRICTLY VALIDATED`",
        "- Rust decision: `CONFIRMED_AND_REPAIRED`",
        "- Python decision: `PASS`",
        "",
        "All commands, exact typed exit codes, bounded sanitized outputs, first causal exceptions,",
        "three selector custody snapshots, and environment versions are present in the bound JSON members.",
        "No upstream mutation, PR, issue, comment, source archive, secret, or private artifact was produced.",
        "",
    ]
    (args.collected / "POST_FIX_LINUX_REPORT.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )
    validation = {
        "schema": "veyra.stage6.final-assembly-validation.v2",
        "target_sha": args.target_sha,
        "workflow_sha": args.workflow_sha,
        "run_id": str(args.run_id),
        "patch_tree": args.patch_tree,
        "python_verdict": "PASS",
        "rust_verdict": "CONFIRMED_AND_REPAIRED",
        "required_fields_validated": True,
        "producer_summaries_not_accepted_without_nested_checks": True,
        "accepted_input_members": sorted(EXPECTED_INPUT_FILES),
        "unexpected_input_members": [],
    }
    (args.collected / "EVIDENCE_VALIDATION.json").write_text(
        json.dumps(validation, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    hashes: list[str] = []
    for path in sorted(args.collected.iterdir(), key=lambda item: item.name):
        if path.is_file() and path.name != "ARTIFACT_SHA256SUMS.txt":
            hashes.append(
                f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}"
            )
    (args.collected / "ARTIFACT_SHA256SUMS.txt").write_text(
        "\n".join(hashes) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
