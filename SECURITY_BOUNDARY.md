# Security and authority boundary

## Repository purpose

This repository may only reproduce public `Justsomebuddy/veyra` evidence on
GitHub-hosted Linux runners. It must not become a development fork or a repair
branch.

## Fixed upstream identity

- remote: `https://github.com/Justsomebuddy/veyra.git`
- commit: `742dae6a43a1e81d673332c32e006d84dbf2ae82`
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

- `PROJECT_DEFECT`;
- `THEORY_MISMATCH`;
- `PROOF_GAP`;
- `CROSS_LANGUAGE_DRIFT`;
- `TOOLCHAIN_FAILURE`;
- `WORKFLOW_DEFECT`;
- `ENVIRONMENT_FAILURE`;
- `EXPECTED_NEGATIVE_RESULT`.

An evidence aggregation job may run after failed jobs, but it may not change their
GitHub result or describe them as successful.

## Artifact policy

Only bounded JSON/Markdown summaries and SHA-256 indexes are uploaded. Raw command
logs, dependency caches, compiled objects, source exports, `.git`, credentials,
and upstream archives are excluded. Retention is one day.
