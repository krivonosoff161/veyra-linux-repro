#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import sys
import traceback
from pathlib import Path


def certificate_calls(source: Path) -> list[tuple[str, bool]]:
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "certificate_suite":
            for statement in node.body:
                if not isinstance(statement, ast.Assign) or not isinstance(statement.value, ast.List):
                    continue
                calls: list[tuple[str, bool]] = []
                for element in statement.value.elts:
                    starred = isinstance(element, ast.Starred)
                    value = element.value if starred else element
                    if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name) or value.args or value.keywords:
                        raise RuntimeError(f"unsupported certificate_suite element: {ast.dump(element)}")
                    calls.append((value.func.id, starred))
                return calls
    raise RuntimeError("certificate_suite list was not found")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.source_root))
    from src.core import certify as module

    failed = 0
    total = 0
    for function_name, starred in certificate_calls(args.source_root / "src" / "core" / "certify.py"):
        try:
            value = getattr(module, function_name)()
            rows = list(value) if starred else [value]
            for row in rows:
                total += 1
                status = "PASS" if row.passed else "FAIL"
                print(f"{status} {row.name} producer={function_name}")
                if not row.passed:
                    failed += 1
        except Exception as exc:
            total += 1
            failed += 1
            print(f"ERROR {function_name} exception={type(exc).__name__}: {exc}")
            traceback.print_exc()
    print(f"PROBE_SUMMARY total={total} failed={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
