#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

TARGET_SHA = "d86008efe115c90fa8c5b41b7ab0255f57421639"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)

    toolchain_files = sorted(
        path.relative_to(args.source).as_posix()
        for path in args.source.glob("rust-toolchain*")
    )
    cargo_path = args.source / "vam/native/Cargo.toml"
    cargo = cargo_path.read_text(encoding="utf-8")
    cargo_versions = re.findall(r'^rust-version\s*=\s*"([^"]+)"', cargo, re.M)
    readme = (args.source / "README.md").read_text(encoding="utf-8")
    stable_only = "stable `cargo`/`rustc`" in readme
    exact_pin = bool(toolchain_files or cargo_versions)

    module = args.source / "vam/native/src/quantified_theorem.rs"
    crate_roots = [
        args.source / "vam/native/src/lib.rs",
        args.source / "vam/native/src/main.rs",
        *sorted((args.source / "vam/native/src/bin").glob("*.rs")),
    ]
    integration_hits: list[str] = []
    for path in crate_roots:
        if path.exists() and re.search(
            r"(?:mod|use)\s+[^;\n]*quantified_theorem",
            path.read_text(encoding="utf-8"),
        ):
            integration_hits.append(path.relative_to(args.source).as_posix())

    payload = {
        "upstream_sha": TARGET_SHA,
        "status": "PINNED" if exact_pin else "TOOLCHAIN_UNPINNED",
        "classification": "contract_present" if exact_pin else "toolchain_contract_failure",
        "toolchain_files": toolchain_files,
        "cargo_rust_version": cargo_versions,
        "readme_stable_only": stable_only,
        "quantified_module_exists": module.exists(),
        "quantified_module_integrated_in_vam_crate": bool(integration_hits),
        "integration_hits": integration_hits,
        "native_tests_executed": False,
        "python_rust_parity_tests_executed": False,
        "reason": (
            "No exact repository-declared Rust version; stopped before toolchain setup."
            if not exact_pin
            else "Exact pin exists; workflow implementation must add an exact pinned setup before execution."
        ),
    }
    (args.evidence / "RUST_PARITY_REPORT.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
