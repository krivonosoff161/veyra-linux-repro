# Veyra targeted Linux causal diagnostic

This public technical repository independently diagnoses four previously observed
negative results from public [`Justsomebuddy/veyra`](https://github.com/Justsomebuddy/veyra)
at the exact commit:

`742dae6a43a1e81d673332c32e006d84dbf2ae82`

The manual workflow diagnoses only:

- the Python certificate entrypoint;
- unrestricted Python pytest collection/first failure;
- Rust `cargo test --locked --all-targets`;
- eleven named Rust synthesis, custody, and replay targets.

It begins with minimal reproductions, records bounded sanitized causal evidence,
and does not repair or push upstream source. A diagnostic classification is not
a theorem or an automatic defect verdict.

Run `31628442786` exposed two technical Python-lane defects. The branch now uses
the tracked pinned Python requirements, supplies an SHA-attested exact Lean
selector, and creates Git index metadata inside the disposable export for tests
whose contract explicitly inspects tracked paths. These post-diagnostic changes
have not been dispatched; another run requires a new owner gate.

See [SECURITY_BOUNDARY.md](SECURITY_BOUNDARY.md). Artifact retention is one day.
No upstream source archive, raw unbounded log, secret, or private path is uploaded.
