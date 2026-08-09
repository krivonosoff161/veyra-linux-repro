# Veyra Linux Reproducibility Gate

This public technical repository independently replays the public repository
[`Justsomebuddy/veyra`](https://github.com/Justsomebuddy/veyra) on GitHub-hosted
Ubuntu runners.

It is not a fork and contains no Veyra source code. The workflow fetches the exact
public commit below into an ephemeral runner directory:

`d86008efe115c90fa8c5b41b7ab0255f57421639`

The only supported trigger is manual `workflow_dispatch`. The baseline records
environment, Python, Lean, Rust, Sage/make, manifest, and provenance evidence.
Failures remain failures; the workflow never repairs or pushes upstream source.

See [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md) for the authority and data
boundary.

## Evidence boundary

- A passing test is evidence only for that executed test surface.
- A Lean declaration is marked compiled only when its exact containing source file
  compiles successfully with the tracked Lean contract.
- Source presence is not compilation success.
- Rust parity is not executed when the upstream repository does not declare an
  exact Rust toolchain.
- No result is a novelty judgment or an automatic theorem-status promotion.

Artifact retention is seven days. No upstream source archive or raw test log is
uploaded.
