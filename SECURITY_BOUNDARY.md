# Security and authority boundary

## Fixed identity

- public upstream: `https://github.com/Justsomebuddy/veyra.git`;
- exact commit: `a31eb698621324283643c71080e5d548c1b3cd20`;
- exact problem-file blob: `0ea06c89962da5210c3848ae74875849c7f72bda`;
- local review patch commit: `7317590236c8482e0d8b9cc894c80bca8402b5d9`;
- required patched tree: `ed2753c4eeea00f79b44f9fb32e837466f42b704`;
- GitHub-hosted runner: `ubuntu-24.04`.

Every fetched checkout is detached, shallow, exact, and required clean. The
historical research checkout is never changed. The repair is applied only in a
disposable linked worktree, and the original fetched checkout must remain clean.

## Authority

- trigger: manual `workflow_dispatch` only;
- permissions: `contents: read` only;
- checkout credentials are not persisted;
- no secrets, `.env`, deployments, releases, packages, PRs, issues, comments,
  commits, workflow-generated pushes, or maintainer contact;
- no `pull_request_target`;
- no private or unrelated project data;
- exactly one owner-authorized post-fix dispatch; no automatic retry.

## Evidence and fail-closed behavior

Each command record includes its normalized command, exit code, failing test IDs,
first causal exception, bounded sanitized output, and SHA-256 digest. The final
assembler rejects missing, duplicate, stale-SHA, wrong-workflow, wrong-run,
wrong-patch-tree, dirty-source, or red-producer evidence.

Uploaded artifacts contain only JSON, Markdown, and SHA-256 summaries. They do
not contain source archives, dependency caches, compiled objects, `.git`,
credentials, or unbounded logs. Retention is one day.

The Python workflow repair stays in this technical repository. The Rust patch is
test-only and remains an unpublished owner-review candidate; the workflow neither
publishes it to upstream nor changes production worker, replay, custody, or
synthesis semantics.
