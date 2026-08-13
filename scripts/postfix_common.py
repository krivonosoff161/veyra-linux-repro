#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import time
from pathlib import Path

OUTPUT_LIMIT = 12_000


def sanitize(value: str, replacements: dict[str, str]) -> str:
    text = value.replace("\r\n", "\n")
    for source, replacement in sorted(replacements.items(), key=lambda row: len(row[0]), reverse=True):
        if source:
            text = text.replace(source, replacement)
    text = re.sub(
        r"(?i)(github_token|token|secret|password|authorization)=\S+",
        r"\1=<REDACTED>",
        text,
    )
    text = re.sub(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+", "Bearer <REDACTED>", text)
    return text


def bounded(value: str) -> str:
    if len(value) <= OUTPUT_LIMIT:
        return value
    head = value[:8_000]
    tail = value[-4_000:]
    return f"{head}\n<TRUNCATED chars={len(value) - OUTPUT_LIMIT}>\n{tail}"


def causal_chain(value: str) -> dict[str, object]:
    lines = [line.rstrip() for line in value.splitlines() if line.strip()]
    starts = (
        "Traceback (most recent call last):",
        "thread '",
        "error:",
        "ERROR ",
        "Caused by:",
    )
    start = next((index for index, line in enumerate(lines) if line.startswith(starts)), None)
    if start is None:
        start = next(
            (index for index, line in enumerate(lines) if re.search(r"(?i)(exception|error|failed|panic)", line)),
            None,
        )
    if start is None:
        return {"first_line": None, "immediate_chain": []}
    return {"first_line": lines[start], "immediate_chain": lines[start : start + 16]}


def test_ids(value: str, target: str | None = None) -> list[str]:
    found: set[str] = set()
    patterns = (
        r"(?m)^FAILED\s+([^\s]+)",
        r"(?m)^ERROR\s+([^\s]+)",
        r"(?m)^test\s+([A-Za-z0-9_:]+)\s+\.\.\.\s+FAILED$",
        r"(?m)^\s*([A-Za-z0-9_:]+)\s*$",
    )
    for pattern in patterns[:3]:
        found.update(re.findall(pattern, value))
    if target:
        normalized: set[str] = set()
        for item in found:
            normalized.add(item if item.startswith(f"{target}::") else f"{target}::{item}")
        found = normalized
    return sorted(found)


def run_command(
    name: str,
    argv: list[str],
    display: list[str],
    cwd: Path,
    env: dict[str, str],
    replacements: dict[str, str],
    timeout: int,
    target: str | None = None,
) -> dict[str, object]:
    started = time.monotonic()
    try:
        completed = subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
        exit_code = completed.returncode
        stdout = completed.stdout
        stderr = completed.stderr
    except subprocess.TimeoutExpired as exc:
        exit_code = 124
        stdout = exc.stdout or ""
        stderr = (exc.stderr or "") + f"\nTIMEOUT after {timeout}s\n"
    except OSError as exc:
        exit_code = 125
        stdout = ""
        stderr = f"{type(exc).__name__}: {exc}\n"
    elapsed = round(time.monotonic() - started, 3)
    sanitized_stdout = sanitize(stdout, replacements)
    sanitized_stderr = sanitize(stderr, replacements)
    combined = f"{sanitized_stdout}\n{sanitized_stderr}"
    return {
        "name": name,
        "command": display,
        "elapsed_seconds": elapsed,
        "exit_code": exit_code,
        "failing_test_ids": test_ids(combined, target),
        "first_causal_exception": causal_chain(combined),
        "stdout_bounded": bounded(sanitized_stdout),
        "stderr_bounded": bounded(sanitized_stderr),
        "sanitized_output_sha256": hashlib.sha256(combined.encode()).hexdigest(),
    }


def git_blob_sha1(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode()
    return hashlib.sha1(header + data).hexdigest()


def standard_replacements(*paths: Path) -> dict[str, str]:
    rows: dict[str, str] = {}
    labels = ("<SOURCE_CHECKOUT>", "<WORK_ROOT>", "<EVIDENCE_ROOT>", "<TECH_REPOSITORY>")
    for path, label in zip(paths, labels, strict=False):
        resolved = str(path.resolve())
        rows[resolved] = label
        rows[resolved.replace("\\", "/")] = label
    for key, label in (
        ("RUNNER_TEMP", "<RUNNER_TEMP>"),
        ("GITHUB_WORKSPACE", "<TECH_REPOSITORY>"),
        ("HOME", "<RUNNER_HOME>"),
    ):
        value = os.environ.get(key, "")
        if value:
            rows[value] = label
            rows[value.replace("\\", "/")] = label
    return rows
