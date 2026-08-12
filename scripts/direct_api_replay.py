"""Independent positive/runtime replay for the exact Stage-5 P1->R16 bridge.

This script does not import the upstream test suite and does not treat passing
checks as a universal mathematical theorem. It exercises the public API and
independently checks finite table/partition invariants around one bound fixture.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sys


BASELINE_SHA = "742dae6a43a1e81d673332c32e006d84dbf2ae82"
SOURCE_ROOT = Path(os.environ["VEYRA_SOURCE_ROOT"])
sys.path.insert(0, str(SOURCE_ROOT))

import src.core.observer_realization as runtime  # noqa: E402
import src.core.observer_realization_validation as validation  # noqa: E402
from src.core.observer_descent import validate_doctrine  # noqa: E402
from src.core.observer_realization import (  # noqa: E402
    observer_realization_context,
    realize_observer_doctrine_r16,
    verify_observer_realization_r16,
)
from src.core.observer_realization_types import ObservationStatus  # noqa: E402
from src.core.observer_realization_validation import (  # noqa: E402
    ObserverRealizationValidationError,
    snapshot_witness,
)
from src.core.positive_ontology_doctrine import p0_observer_doctrine  # noqa: E402
from src.core.proof_core_types import Pulse, Silence  # noqa: E402


def pulse(depth: int):
    value = Silence()
    for _ in range(depth):
        value = Pulse(value)
    return value


def normalized_join(left: tuple[int, ...], right: tuple[int, ...]) -> tuple[int, ...]:
    """Common refinement, independently implemented from the producer."""
    classes: dict[tuple[int, int], int] = {}
    result: list[int] = []
    for pair in zip(left, right, strict=True):
        if pair not in classes:
            classes[pair] = len(classes)
        result.append(classes[pair])
    return tuple(result)


@contextmanager
def patched(module: object, name: str, value: object):
    prior = getattr(module, name)
    setattr(module, name, value)
    try:
        yield
    finally:
        setattr(module, name, prior)


def expect_error(label: str, reason: str, action) -> dict[str, object]:
    try:
        action()
    except ObserverRealizationValidationError as exc:
        if reason not in str(exc):
            raise AssertionError(f"{label}: unexpected reason {exc!s}") from exc
        return {"case": label, "status": "PASS", "reason": str(exc)}
    raise AssertionError(f"{label}: accepted unexpectedly")


def main() -> int:
    cases: list[dict[str, object]] = []
    doctrine = p0_observer_doctrine()
    context = observer_realization_context(
        doctrine,
        "stage5-independent-positive-replay",
        (("z", pulse(0)), ("one", pulse(1)), ("two", pulse(2))),
        (("crest", 2), ("tail", 3)),
    )
    witness = realize_observer_doctrine_r16(doctrine, context)
    validate_doctrine(witness.doctrine)

    source_ids = tuple(item.observer_id for item in doctrine.observers)
    states = tuple(item.state for item in context.inputs)
    actual_pairs = tuple((row.observer_id, row.state_index) for row in witness.evaluations)
    expected_pairs = tuple((observer_id, index) for observer_id in source_ids for index in range(len(states)))
    assert actual_pairs == expected_pairs
    assert tuple(item[0] for item in witness.source_mapping) == source_ids
    assert witness.source_doctrine_fingerprint == doctrine.fingerprint
    assert witness.context_digest == context.context_digest
    assert {row.status for row in witness.evaluations} == {
        ObservationStatus.READY,
        ObservationStatus.BLOCKED,
    }
    for row in witness.evaluations:
        payload = json.loads(row.observation_payload.decode("ascii"))
        assert payload["tag"] == row.status.value
        assert sha256(row.observation_payload).hexdigest() == row.payload_digest
    cases.append(
        {
            "case": "success-totalized-cartesian-binding",
            "status": "PASS",
            "sources": len(source_ids),
            "states": len(states),
            "evaluations": len(witness.evaluations),
            "ready": sum(row.status is ObservationStatus.READY for row in witness.evaluations),
            "blocked": sum(row.status is ObservationStatus.BLOCKED for row in witness.evaluations),
        }
    )

    partitions = {row.partition for row in witness.closure}
    bottom = (0,) * len(states)
    assert bottom in partitions
    assert next(row for row in witness.closure if row.partition == bottom).generator_ids == ()
    for left in partitions:
        for right in partitions:
            assert normalized_join(left, right) in partitions
    cases.append(
        {
            "case": "bottom-and-independent-pairwise-join-closure",
            "status": "PASS",
            "closure_size": len(partitions),
            "ordered_pair_checks": len(partitions) ** 2,
        }
    )

    verified = verify_observer_realization_r16(doctrine, context, witness)
    assert verified == witness
    assert verified is not witness
    assert verified.doctrine is not witness.doctrine
    assert verified.evaluations is not witness.evaluations
    cases.append(
        {
            "case": "authoritative-verify-returns-detached-expected",
            "status": "PASS",
            "equal": True,
            "same_witness_identity": False,
            "same_doctrine_identity": False,
            "same_evaluations_identity": False,
        }
    )

    alien_context = observer_realization_context(
        doctrine,
        "stage5-independent-alien-context",
        (("z", pulse(0)), ("one", pulse(1)), ("two", pulse(2))),
        (("crest", 2), ("tail", 3)),
    )
    cases.append(
        expect_error(
            "context-bound-witness-rejected-under-alien-context",
            "realization-authoritative-replay-mismatch",
            lambda: verify_observer_realization_r16(doctrine, alien_context, witness),
        )
    )

    materialized: list[object] = []
    validation_calls = 0

    def stop_at_semantic_validation(value: object) -> None:
        nonlocal validation_calls
        validation_calls += 1
        raise RuntimeError("stage5-validation-sentinel")

    with patched(runtime, "validate_doctrine", stop_at_semantic_validation):
        try:
            materialized.append(realize_observer_doctrine_r16(doctrine, context))
        except RuntimeError as exc:
            assert str(exc) == "stage5-validation-sentinel"
        else:
            raise AssertionError("semantic validation failure was materialized as success")
    assert validation_calls == 1 and materialized == []
    cases.append(
        {
            "case": "semantic-validation-precedes-success-materialization",
            "status": "PASS",
            "validation_calls": validation_calls,
            "returned_witnesses": len(materialized),
        }
    )

    shared: object = 0
    for _ in range(3):
        shared = (shared,) * 4
    forged = replace(
        witness,
        evaluations=tuple(replace(row, state=shared) for row in witness.evaluations),
    )
    capture_called = False

    def forbidden_capture(value: object, depth: int) -> object:
        nonlocal capture_called
        capture_called = True
        raise AssertionError("per-row capture ran before aggregate precharge")

    with patched(validation, "MAX_REALIZATION_EVALUATION_STATE_NODES", 100), patched(
        validation, "_capture_finite_state", forbidden_capture
    ):
        cases.append(
            expect_error(
                "aggregate-evaluation-precharge-before-deep-capture",
                "realization-evaluation-state-node-limit",
                lambda: snapshot_witness(forged),
            )
        )
    assert capture_called is False
    cases[-1]["per_row_capture_called"] = False

    nested_payload = b'{"tag":"ready","value":' + (b"[" * 2000) + b"0" + (b"]" * 2000) + b"}"
    cases.append(
        expect_error(
            "parser-recursion-translated-to-closed-validation-error",
            "invalid-realization-observation-payload",
            lambda: validation._snapshot_payload(nested_payload, ObservationStatus.READY),
        )
    )

    returned: list[object] = []
    max_row = max(len(row.observation_payload) for row in witness.evaluations)
    with patched(runtime, "MAX_REALIZATION_TOTAL_PAYLOAD_BYTES", max_row + 1):
        try:
            returned.append(realize_observer_doctrine_r16(doctrine, context))
        except ObserverRealizationValidationError as exc:
            assert "realization-total-payload-limit" in str(exc)
        else:
            raise AssertionError("payload limit failure returned a witness")
    assert returned == []
    cases.append(
        {
            "case": "generated-total-payload-failure-before-return",
            "status": "PASS",
            "returned_witnesses": 0,
        }
    )

    constants = {
        name: getattr(validation, name)
        for name in (
            "MAX_REALIZATION_INPUTS",
            "MAX_REALIZATION_SOURCES",
            "MAX_REALIZATION_EVALUATIONS",
            "MAX_REALIZATION_CLOSURE",
            "MAX_REALIZATION_PAYLOAD_BYTES",
            "MAX_REALIZATION_TOTAL_PAYLOAD_BYTES",
            "MAX_REALIZATION_STATE_NODES",
            "MAX_REALIZATION_STATE_BYTES",
            "MAX_REALIZATION_EVALUATION_STATE_NODES",
            "MAX_REALIZATION_EVALUATION_STATE_BYTES",
            "MAX_REALIZATION_DOCTRINE_VALUE_NODES",
            "MAX_REALIZATION_DOCTRINE_VALUE_BYTES",
        )
    }
    source_hashes = {}
    for relative in (
        "src/core/observer_realization.py",
        "src/core/observer_realization_types.py",
        "src/core/observer_realization_validation.py",
        "src/core/observer_realization_digest.py",
        "tests/test_observer_realization.py",
    ):
        source_hashes[relative] = sha256((SOURCE_ROOT / relative).read_bytes()).hexdigest()

    report = {
        "schema": "veyra.stage5.bridge-runtime-replay.v1",
        "baseline_sha": BASELINE_SHA,
        "source_root": str(SOURCE_ROOT),
        "evidence_class": "direct-runtime-replay-plus-correlated-upstream-tests",
        "cases": cases,
        "case_denominator": len(cases),
        "case_passed": sum(case["status"] == "PASS" for case in cases),
        "bounds": constants,
        "source_sha256": source_hashes,
        "nonclaims": [
            "not-a-universal-theorem",
            "not-independent-of-production-implementation",
            "not-a-proof-of-functoriality-or-quotient-transport",
            "not-a-hostile-verdict",
        ],
    }
    destination = Path(os.environ["STAGE6_EVIDENCE_DIR"]) / "DIRECT_API_REPLAY.json"
    destination.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["case_passed"], "denominator": report["case_denominator"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
