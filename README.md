# Veyra Linux Reproducibility Gate

This public technical repository independently replays the public repository
[`Justsomebuddy/veyra`](https://github.com/Justsomebuddy/veyra) on GitHub-hosted
Ubuntu runners.

It is not a fork and contains no Veyra source code. The workflow fetches the exact
public commit below into an ephemeral runner directory:

`742dae6a43a1e81d673332c32e006d84dbf2ae82`

The only supported trigger is manual `workflow_dispatch`. The baseline records
environment, Python, Lean, Rust, independent bridge/G4, manifest, and provenance evidence.
Failures remain failures; the workflow never repairs or pushes upstream source.

See [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md) for the authority and data
boundary.

## Evidence boundary

- A passing test is evidence only for that executed test surface.
- A Lean declaration is marked compiled only when its exact containing source file
  compiles successfully with the tracked Lean contract.
- Source presence is not compilation success.
- Rust uses the tracked 1.95.0 toolchain and separately checks the declared 1.83 MSRV.
- No result is a novelty judgment or an automatic theorem-status promotion.

Artifact retention is one day. No upstream source archive or raw test log is
uploaded.
