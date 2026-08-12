# Security and authority boundary

## Fixed identity

- public upstream: `https://github.com/Justsomebuddy/veyra.git`;
- exact commit: `742dae6a43a1e81d673332c32e006d84dbf2ae82`;
- GitHub-hosted runner: `ubuntu-24.04`;
- fetched checkout: detached, shallow, exact, and required clean.

Any identity mismatch fails closed. Test execution uses a disposable archive
export, while the fetched Git checkout remains unchanged.

## Authority

- trigger: manual `workflow_dispatch` only;
- permissions: `contents: read` only;
- checkout credentials are not persisted;
- no secrets, `.env`, deployments, releases, packages, PRs, issues, comments,
  commits, workflow-generated pushes, or upstream repairs;
- no `pull_request_target`;
- no private or unrelated project data.

## Diagnostic evidence

Each command record includes its exact placeholder-normalized command, exit code,
failing IDs, first causal exception, immediate bounded chain, sanitized bounded
stdout/stderr, and a SHA-256 digest. Allowed classifications are:

- `PROJECT_DEFECT`;
- `WORKFLOW_DEFECT`;
- `TOOLCHAIN_FAILURE`;
- `ENVIRONMENT_FAILURE`;
- `EXPECTED_NEGATIVE_RESULT`;
- `CROSS_LANGUAGE_DRIFT`;
- `PROOF_GAP`;
- `UNKNOWN`.

The final assembly rejects missing, duplicate, stale-SHA, wrong-workflow, and
wrong-run evidence. Uploaded artifacts contain no source archive, dependency
cache, compiled object, `.git`, credential, or unbounded raw log. Retention is
one day.

Post-diagnostic workflow repairs remain unexecuted. The exact Lean archive is
accepted only after its authoritative SHA-256 check, and the selector shim accepts
only the tracked Lean 4.30.0-rc2 invocation. A new dispatch is forbidden without a
new owner gate.
