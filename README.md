# Veyra Stage 6 post-fix technical closure

This public technical repository runs one owner-authorized manual Linux validation
for public [`Justsomebuddy/veyra`](https://github.com/Justsomebuddy/veyra) at the
exact commit:

`a31eb698621324283643c71080e5d548c1b3cd20`

The workflow has two independent purposes:

- close the previously diagnosed Python workflow defects by using the tracked
  pinned requirements, an SHA-attested exact Lean selector, and disposable Git
  index metadata;
- reproduce the Rust `CARGO_TARGET_DIR` integration-test defect twice on clean
  exports, verify its order dependence, apply the exact local review patch tree,
  and run the required Rust 1.95/MSRV/focused/all-target gates.

The Rust patch changes only
`vam/native/tests/observer_worker_replay.rs`; it is applied ephemerally and is
not committed, pushed, or proposed to upstream by the workflow. The declared
local patch commit is `7317590236c8482e0d8b9cc894c80bca8402b5d9`, and the
required patched tree is `ed2753c4eeea00f79b44f9fb32e837466f42b704`.

Triggering is manual `workflow_dispatch` only. Artifact retention is one day.
Only bounded sanitized JSON, Markdown, and SHA-256 evidence is uploaded; no
upstream source archive, build cache, raw unbounded log, secret, or private path
is retained. A second post-fix run requires a new owner gate.

See [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md).
