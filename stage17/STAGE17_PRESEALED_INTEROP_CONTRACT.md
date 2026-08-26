# Pre-sealed Stage 17 interop contract

## Immutable identities

- Upstream subject: `26c389e06396f469167c1365853c2793233816db`.
- Technical branch: `codex/stage17-one-shot-interop-26c389e`.
- Technical commit: `2e6c0c0c733b5cb49be2b92e0b1df5b74a186435`.
- Technical tree: `15dbf919ea2da1a4f9a2a50a779e22a0d509650d`.
- Workflow SHA-256: `f720e3a9c9d732383399f532dbdfd9760b6637047ff99af048771686520f0b83`.
- Independent kernel: `stage17/independent_kernel.py`, SHA-256
  `b985cb616d45fc2ad4de31e27754c4e5f09e27eb63122fcdd4e09fbfd3028ba0`.
- Export harness SHA-256: `6b3f7d1677dfb57d59f8eaf82739b67028493ad162e9bfc43b545990ca26c5dc`.
- Evidence sealer SHA-256: `feedb151535a05df63b3bb9de2ec6084fa0437433b4c057fa269b6911a0e7794`.

## Fixed cases and byte schema

The fixed source list is `ALL_DISCOVERY_BENCHMARKS_V5`
(`discovery_benchmark_v5.rs:23-73`):

1. `hidden-affine-v5`
2. `reflection-symmetry-v5`
3. `misrepresentation-recovery-v5`
4. `diagonal-negative-control-v5`
5. `held-out-affine-v5`

For each, the only raw public members are `<id>.request.bin`, `<id>.result.bin`,
and `<id>.vor5.bin`.  The producer calls actual Rust `synthesize_discovery_v5`,
canonical request/result codecs, VOR5 build/encode/decode/verify, then writes these
bytes in a clean archive export.  It never derives them from Stage 14/15 JSON.

`production_export.json` has a fixed ordered five-case schema with member byte counts
and SHA-256 values, exact upstream and source blob binding.  The independent kernel
opens raw binary members directly, checks NUL UTF-8 request/result codecs, reconstructs
the 2,048-row grammar/tasks/cost/order/winner relation, and checks VOR5 framing,
payload root, embedded roots, manifests and worker-profile shape.  It does **not**
independently verify external Ed25519 trust policy/signatures; output must retain
`authentication=NOT_CHECKED_BY_DESIGN`.

## Frozen commands and acceptance rule

The only production command is:

```text
rustup run 1.95.0 cargo test --locked --test stage17_runtime_export
  export_all_five_canonical_production_cases -- --exact --nocapture --test-threads=1
```

The two subsequent jobs invoke only:

```text
python3 -I -B stage17/independent_kernel.py check --artifact-dir incoming --output out/kernel_report.json
python3 -I -B stage17/independent_kernel.py negative --artifact-dir incoming --output out/negative_controls.json
```

Acceptance requires five exact positive accepts; all 21 frozen malformed, substitution,
cross-pair, source/blob, cost/catalog, UTF-8, oversize and reseal controls to reject
without traceback; and a closed evidence set with matching hashes. The final seal
re-executes the independent positive predicate and all controls on the downloaded raw
members, and requires exact equality with the reports from the two worker jobs.
Missing evidence, toolchain failure, malformed evidence or an internal kernel error is
not a pass.

## Sanitization and immutability

Artifacts contain only the fifteen bounded public protocol-byte members, strict JSON
metadata and sanitized bounded failure taxonomy. They exclude logs, source archives,
Git metadata, environment dumps, credentials and absolute paths. After the one
dispatch, this contract will not be rewritten to accommodate an outcome. GitHub artifact
digests and a post-run independent recomputation are required external evidence anchors.

## Frozen negative set and nonclaims

The exact ordered controls are `NC-REQ_TRAIL`, `NC-RESULT_TRAIL`, `NC-VOR_MAGIC`,
`NC-VOR_VERSION`, `NC-VOR_TRUNC_HEADER`, `NC-VOR_TRUNC_BODY`, `NC-VOR_TRAIL`,
`NC-VOR_PAYLOAD`, `NC-MISSING`, `NC-EXTRA`, `NC-DUP_KEY`, `NC-SHA`, `NC-BLOB`,
`NC-TASK`, `NC-CROSS_RESULT`, `NC-CROSS_VOR`, `NC-INVALID_UTF8`, `NC-OVERSIZED`,
`NC-RESULT_COST`, `NC-CATALOG`, and `NC-RESEAL`.

The contract outcome is limited to direct examination of five finite raw-byte triples
at the frozen SHA. VOR5 signature authentication, signer identity, external custody,
history, chronology, general correctness and theoremhood are explicitly not checked.
