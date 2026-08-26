# Security and authority boundary

## Repository purpose

This repository may only reproduce public `Justsomebuddy/veyra` evidence on
GitHub-hosted Linux runners. It must not become a development fork or a repair
branch.

## Fixed upstream identity

- remote: `https://github.com/Justsomebuddy/veyra.git`
- commit: `d86008efe115c90fa8c5b41b7ab0255f57421639`
- checkout: detached, shallow, ephemeral
- required state after checkout: exact remote, exact HEAD, clean worktree

Any identity mismatch fails closed before tests or tool installation.

## Workflow authority

- trigger: `workflow_dispatch` only;
- token permission: `contents: read` only;
- checkout credentials are not persisted;
- no secrets, environments, deployments, releases, packages, PRs, issues, or
  comments;
- no `pull_request_target`;
- no workflow-generated commit or push;
- no upstream modification or automatic repair;
- no private data, `.env`, unrelated artifacts, or full source archive uploads.

Ephemeral dependency/tool installations are permitted only on the GitHub-hosted
runner. The upstream checkout remains unchanged; mutable build/test work runs in a
separate temporary export.

## Evidence classification

Every non-success is classified as one of:

- `environment_failure`;
- `toolchain_contract_failure`;
- `compilation_failure`;
- `test_failure`;
- `proof_failure`;
- `manifest_failure`;
- `portability_failure`.

An evidence aggregation job may run after failed jobs, but it may not change their
GitHub result or describe them as successful.

## Artifact policy

Only bounded JSON/Markdown summaries and SHA-256 indexes are uploaded. Raw command
logs, dependency caches, compiled objects, source exports, `.git`, credentials,
and upstream archives are excluded. Retention is seven days.

## Narrow Stage 17 protocol-byte exception

The `stage17-discovery-v5-interop.yml` workflow may upload exactly fifteen bounded,
public protocol-byte files: one canonical request, result, and VOR5 package for each
of the five fixed discovery-v5 benchmark IDs at its pinned upstream commit. They are
admitted only through an exact relative-name allowlist, regular-file checks, byte
caps, SHA-256 manifest and source/task bindings. This is not a source archive, log,
credential, environment dump, or reusable runtime artifact. No other binary member
is allowed; mutation inputs remain ephemeral and are never uploaded.

For that named, dispatch-only workflow alone, the exact public upstream subject is
`26c389e06396f469167c1365853c2793233816db`; it is an explicit one-shot exception
to the historical identity above and must not be reused by any other workflow.
