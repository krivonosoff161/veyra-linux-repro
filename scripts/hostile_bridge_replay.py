from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

SUBJECT = Path(os.environ["VEYRA_SOURCE_ROOT"])
OUT = Path(os.environ["STAGE6_EVIDENCE_DIR"]) / "HOSTILE_BRIDGE_EVIDENCE.json"
sys.path.insert(0, str(SUBJECT))

from src.core.observer_core_codec import canonical_observer_bytes
from src.core.observer_core_types import Input
from src.core.observer_descent_types import FiniteObserver, FiniteObserverDoctrine
from src.core.observer_realization import (
    observer_realization_context,
    realize_observer_doctrine_r16,
    verify_observer_realization_r16,
)
from src.core.observer_realization_digest import (
    finite_doctrine_digest,
    realization_witness_digest,
)
from src.core.observer_realization_types import (
    ObservationStatus,
    ObserverCost,
    ObserverRealizationWitness,
)
from src.core.observer_realization_validation import (
    MAX_REALIZATION_CLOSURE,
    ObserverRealizationValidationError,
    snapshot_witness,
)
import src.core.observer_realization as realization_module
import src.core.observer_realization_validation as validation_module
from src.core.positive_ontology_doctrine import observer_doctrine, p0_observer_doctrine
from src.core.proof_core_types import Pulse, Silence


def pulse(depth: int):
    value = Silence()
    for _ in range(depth):
        value = Pulse(value)
    return value


def fixture(*, rid: str = "hostile-exact-742dae6", costs=(('crest', 2), ('tail', 3))):
    doctrine = p0_observer_doctrine()
    context = observer_realization_context(
        doctrine,
        rid,
        (("zero", pulse(0)), ("one", pulse(1)), ("two", pulse(2))),
        costs,
    )
    return doctrine, context


def resign(witness: ObserverRealizationWitness, **changes):
    provisional = replace(witness, **changes, witness_digest="0" * 64)
    digest = realization_witness_digest(
        provisional.source_doctrine_fingerprint,
        provisional.context_digest,
        provisional.evaluations,
        provisional.source_mapping,
        provisional.closure,
        provisional.doctrine_digest,
        provisional.schema,
    )
    return replace(provisional, witness_digest=digest)


rows: list[dict[str, object]] = []


def record(name: str, passed: bool, observed: str, *, ceiling: str = ""):
    rows.append({"attack": name, "passed": passed, "observed": observed, "ceiling": ceiling})
    if not passed:
        raise AssertionError(f"{name}: {observed}")


def expect_reject(name: str, call, expected: str | None = None):
    marker = object()
    result = marker
    try:
        result = call()
    except ObserverRealizationValidationError as exc:
        reason = str(exc)
        ok = expected is None or expected in reason
        record(name, ok and result is marker, reason)
        return reason
    except (TypeError, ValueError) as exc:
        reason = f"{type(exc).__name__}:{exc}"
        ok = expected is None or expected in reason
        record(name, ok and result is marker, reason)
        return reason
    record(name, False, f"accepted:{result!r}")


def main():
    doctrine, context = fixture()
    baseline = realize_observer_doctrine_r16(doctrine, context)
    verified = verify_observer_realization_r16(doctrine, context, baseline)
    record(
        "baseline-authoritative-replay",
        verified == baseline and verified is not baseline,
        f"evaluations={len(verified.evaluations)} closure={len(verified.closure)} detached={verified is not baseline}",
    )

    # Observe the verifier's authoritative source replay rather than trusting witness rows.
    old_decode = realization_module.decode_observer
    old_observe = realization_module.observe
    decode_calls = 0
    observe_calls = 0
    def count_decode(*args, **kwargs):
        nonlocal decode_calls
        decode_calls += 1
        return old_decode(*args, **kwargs)
    def count_observe(*args, **kwargs):
        nonlocal observe_calls
        observe_calls += 1
        return old_observe(*args, **kwargs)
    realization_module.decode_observer = count_decode
    realization_module.observe = count_observe
    try:
        replayed = verify_observer_realization_r16(doctrine, context, baseline)
        record(
            "verifier-redecodes-and-reexecutes-full-cartesian-source",
            replayed == baseline
            and decode_calls == len(doctrine.observers)
            and observe_calls == len(doctrine.observers) * len(context.inputs),
            f"decode_calls={decode_calls} observe_calls={observe_calls} expected={len(doctrine.observers) * len(context.inputs)}",
        )
    finally:
        realization_module.decode_observer = old_decode
        realization_module.observe = old_observe

    # Historical HCE 1: semantic response forgery, with both inner and outer hashes resealed.
    first = baseline.evaluations[0]
    raw = json.loads(first.observation_payload.decode("ascii"))
    raw["hostile_forgery"] = "resealed-but-not-replayed"
    forged_payload = json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    forged_row = replace(
        first,
        observation_payload=forged_payload,
        payload_digest=sha256(forged_payload).hexdigest(),
    )
    forged = resign(baseline, evaluations=(forged_row,) + baseline.evaluations[1:])
    # Integrity snapshot accepts the internally consistent reseal; replay must reject it.
    assert snapshot_witness(forged) == forged
    expect_reject(
        "forged-response-recomputed-inner-and-outer-hashes",
        lambda: verify_observer_realization_r16(doctrine, context, forged),
        "realization-authoritative-replay-mismatch",
    )

    # Exact program bytes/fingerprint are source-bound.
    member0 = doctrine.observers[0]
    malformed_member = replace(member0, canonical=member0.canonical + b"x")
    malformed_doctrine = replace(doctrine, observers=(malformed_member,) + doctrine.observers[1:])
    expect_reject(
        "program-bytes-mismatch-retained-fingerprint",
        lambda: verify_observer_realization_r16(malformed_doctrine, context, baseline),
        "invalid-realization-source-doctrine",
    )

    # A valid reordered doctrine is a distinct source; both old context and stale witness fail.
    reordered = observer_doctrine(
        doctrine.doctrine_id,
        doctrine.admission_rule,
        doctrine.metadata,
        tuple(reversed(doctrine.observers)),
        version=doctrine.version,
    )
    expect_reject(
        "reordered-source-observers-with-old-context",
        lambda: verify_observer_realization_r16(reordered, context, baseline),
        "realization-cost-order-or-coverage-drift",
    )
    reordered_context = observer_realization_context(
        reordered,
        context.realization_id,
        tuple((i.state, i.recurrence) for i in context.inputs),
        (("tail", 3), ("crest", 2)),
    )
    expect_reject(
        "reordered-source-observers-recontextualized-stale-witness",
        lambda: verify_observer_realization_r16(reordered, reordered_context, baseline),
    )

    expect_reject(
        "missing-source-cost",
        lambda: observer_realization_context(
            doctrine, "missing-cost", (("z", Silence()),), (("crest", 1),)
        ),
        "realization-cost-count-limit",
    )
    expect_reject(
        "substituted-source-cost-id",
        lambda: observer_realization_context(
            doctrine, "wrong-cost-id", (("z", Silence()),), (("crest", 1), ("other", 1))
        ),
        "realization-cost-order-or-coverage-drift",
    )
    _, changed_cost_context = fixture(costs=(("crest", 7), ("tail", 11)))
    expect_reject(
        "changed-cost-context-stale-witness",
        lambda: verify_observer_realization_r16(doctrine, changed_cost_context, baseline),
    )

    expect_reject(
        "context-digest-mismatch",
        lambda: verify_observer_realization_r16(
            doctrine, replace(context, context_digest="0" * 64), baseline
        ),
        "realization-context-digest-drift",
    )
    _, second_context = fixture(rid="hostile-other-context")
    expect_reject(
        "cross-context-stale-witness",
        lambda: verify_observer_realization_r16(doctrine, second_context, baseline),
        "realization-authoritative-replay-mismatch",
    )
    cross_resealed = resign(baseline, context_digest=second_context.context_digest)
    assert snapshot_witness(cross_resealed) == cross_resealed
    expect_reject(
        "cross-context-top-level-reseal",
        lambda: verify_observer_realization_r16(doctrine, second_context, cross_resealed),
        "realization-authoritative-replay-mismatch",
    )
    expect_reject(
        "realization-identity-drift",
        lambda: verify_observer_realization_r16(
            doctrine, replace(context, realization_id="changed-id"), baseline
        ),
        "realization-context-digest-drift",
    )

    incomplete = resign(baseline, evaluations=baseline.evaluations[:-1])
    assert snapshot_witness(incomplete) == incomplete
    expect_reject(
        "incomplete-cartesian-evaluations-resealed",
        lambda: verify_observer_realization_r16(doctrine, context, incomplete),
        "realization-authoritative-replay-mismatch",
    )

    # Change the sum variant and make payload/status/hash mutually consistent.
    switched_status = (
        ObservationStatus.READY
        if first.status is ObservationStatus.BLOCKED
        else ObservationStatus.BLOCKED
    )
    switched_payload = json.dumps(
        {"tag": switched_status.value}, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    switched_row = replace(
        first,
        status=switched_status,
        observation_payload=switched_payload,
        payload_digest=sha256(switched_payload).hexdigest(),
    )
    switched = resign(baseline, evaluations=(switched_row,) + baseline.evaluations[1:])
    assert snapshot_witness(switched) == switched
    expect_reject(
        "ready-blocked-substitution-resealed",
        lambda: verify_observer_realization_r16(doctrine, context, switched),
        "realization-authoritative-replay-mismatch",
    )

    # Reconstruct a valid but different finite doctrine and reseal all dependent hashes.
    chosen_index = 1 if len(baseline.doctrine.observers) > 1 else 0
    chosen = baseline.doctrine.observers[chosen_index]
    changed_observer = FiniteObserver(chosen.name, chosen.responses, chosen.cost + 1)
    changed_observers = list(baseline.doctrine.observers)
    changed_observers[chosen_index] = changed_observer
    changed_doctrine = FiniteObserverDoctrine(
        baseline.doctrine.name, baseline.doctrine.carrier, tuple(changed_observers)
    )
    changed_doctrine_digest = finite_doctrine_digest(changed_doctrine)
    doctrine_forge = resign(
        baseline, doctrine=changed_doctrine, doctrine_digest=changed_doctrine_digest
    )
    assert snapshot_witness(doctrine_forge) == doctrine_forge
    expect_reject(
        "finite-doctrine-reconstruction-mismatch-resealed",
        lambda: verify_observer_realization_r16(doctrine, context, doctrine_forge),
        "realization-authoritative-replay-mismatch",
    )

    oversized = replace(
        baseline,
        closure=tuple(baseline.closure[0] for _ in range(MAX_REALIZATION_CLOSURE + 1)),
    )
    expect_reject(
        "oversized-closure",
        lambda: verify_observer_realization_r16(doctrine, context, oversized),
        "invalid-realization-witness-shape",
    )

    nested_payload = b'{"tag":"ready","value":' + b"[" * 2000 + b"0" + b"]" * 2000 + b"}"
    nested_row = replace(
        first,
        status=ObservationStatus.READY,
        observation_payload=nested_payload,
        payload_digest=sha256(nested_payload).hexdigest(),
    )
    nested_witness = replace(baseline, evaluations=(nested_row,) + baseline.evaluations[1:])
    expect_reject(
        "excessive-canonical-json-nesting",
        lambda: snapshot_witness(nested_witness),
        "invalid-realization-observation-payload",
    )

    shared: object = 0
    for _ in range(3):
        shared = (shared,) * 4
    shared_rows = tuple(replace(row, state=shared) for row in baseline.evaluations)
    shared_witness = replace(baseline, evaluations=shared_rows)
    old_nodes = validation_module.MAX_REALIZATION_EVALUATION_STATE_NODES
    old_capture = validation_module._capture_finite_state
    old_payload = validation_module._snapshot_payload
    capture_called = False
    payload_called = False
    def forbidden_capture(value, depth):
        nonlocal capture_called
        capture_called = True
        raise AssertionError("per-row state capture occurred before aggregate rejection")
    def forbidden_payload(value, status):
        nonlocal payload_called
        payload_called = True
        raise AssertionError("per-row payload capture occurred before aggregate rejection")
    validation_module.MAX_REALIZATION_EVALUATION_STATE_NODES = 100
    validation_module._capture_finite_state = forbidden_capture
    validation_module._snapshot_payload = forbidden_payload
    try:
        expect_reject(
            "shared-dag-aggregate-precharge-before-per-row-capture",
            lambda: snapshot_witness(shared_witness),
            "realization-evaluation-state-node-limit",
        )
        record(
            "aggregate-precharge-order-sentinel",
            not capture_called and not payload_called,
            f"capture_called={capture_called} payload_called={payload_called}",
            ceiling="Observes Python calls, not allocator internals or peak RSS.",
        )
    finally:
        validation_module.MAX_REALIZATION_EVALUATION_STATE_NODES = old_nodes
        validation_module._capture_finite_state = old_capture
        validation_module._snapshot_payload = old_payload

    # Historical HCE 2: returned value is freshly replayed and detached from caller witness/context.
    doctrine2, context2 = fixture(rid="mutation-detachment")
    supplied = realize_observer_doctrine_r16(doctrine2, context2)
    returned = verify_observer_realization_r16(doctrine2, context2, supplied)
    original_payload = returned.evaluations[0].observation_payload
    original_carrier = returned.doctrine.carrier
    object.__setattr__(supplied.evaluations[0], "observation_payload", b'{"tag":"ready","forged":true}')
    object.__setattr__(context2.inputs[0], "state", "post-check-mutated")
    record(
        "post-verification-witness-and-context-mutation-detached-return",
        returned.evaluations[0].observation_payload == original_payload
        and returned.doctrine.carrier == original_carrier
        and returned.evaluations[0] is not supplied.evaluations[0]
        and returned.doctrine is not supplied.doctrine,
        "returned replay object remained unchanged and structurally detached",
    )
    expect_reject(
        "mutated-context-cannot-be-reused",
        lambda: verify_observer_realization_r16(doctrine2, context2, returned),
        "realization-context-digest-drift",
    )

    # Malformed supplied witness fails before authoritative realization is materialized.
    old_realize = realization_module._realize
    realize_calls = 0
    def count_realize(*args, **kwargs):
        nonlocal realize_calls
        realize_calls += 1
        return old_realize(*args, **kwargs)
    realization_module._realize = count_realize
    try:
        expect_reject(
            "invalid-integrity-fails-before-expected-witness-materialization",
            lambda: verify_observer_realization_r16(
                doctrine, context, replace(baseline, witness_digest="0" * 64)
            ),
            "realization-witness-digest-drift",
        )
        record(
            "no-authoritative-materialization-after-snapshot-failure",
            realize_calls == 0,
            f"_realize_calls={realize_calls}",
            ceiling="Instrumentation observes the Python authoritative constructor call.",
        )
    finally:
        realization_module._realize = old_realize

    sources = [
        SUBJECT / "src/core/observer_realization.py",
        SUBJECT / "src/core/observer_realization_types.py",
        SUBJECT / "src/core/observer_realization_validation.py",
        SUBJECT / "src/core/observer_realization_digest.py",
    ]
    evidence = {
        "schema": "veyra.stage5.bridge-hostile-runtime.v1",
        "subject_sha": "742dae6a43a1e81d673332c32e006d84dbf2ae82",
        "export": str(SUBJECT),
        "python": sys.version,
        "source_sha256": {str(p.relative_to(SUBJECT)).replace('\\', '/'): sha256(p.read_bytes()).hexdigest() for p in sources},
        "baseline": {
            "source_fingerprint": doctrine.fingerprint,
            "context_digest": context.context_digest,
            "witness_digest": baseline.witness_digest,
            "evaluations": len(baseline.evaluations),
            "closure": len(baseline.closure),
        },
        "results": rows,
        "passed": all(bool(item["passed"]) for item in rows),
        "attack_count": len(rows),
        "ceilings": [
            "Single GitHub-hosted Ubuntu CPython executable replay; not a cross-platform theorem.",
            "Source-order and monkeypatch sentinels do not prove a language-runtime peak-memory theorem.",
            "Finite P0 fixture exercises Ready and Blocked rows; it is not exhaustive over all doctrines or contexts.",
        ],
    }
    OUT.write_text(json.dumps(evidence, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": evidence["passed"], "attacks": len(rows), "output": str(OUT)}))


if __name__ == "__main__":
    main()
