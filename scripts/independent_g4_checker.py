"""Independent bounded checker for the frozen G4I-DEF-001.v1 model.

This module deliberately imports no Veyra package.  It represents partitions
as restricted-growth strings and recomputes every semantic field.
"""

from __future__ import annotations

from hashlib import sha256
from itertools import combinations, permutations, product
import json
from pathlib import Path

BASELINE = "742dae6a43a1e81d673332c32e006d84dbf2ae82"
DEF_ID = "G4I-DEF-001.v1"


def rgs_partitions(items):
    items = tuple(items)
    if not items:
        return ((),)
    labels = [0] * len(items)
    out = []

    def visit(i, maximum):
        if i == len(items):
            blocks = []
            for label in range(maximum + 1):
                blocks.append(tuple(items[j] for j, value in enumerate(labels) if value == label))
            out.append(tuple(blocks))
            return
        for label in range(maximum + 2):
            labels[i] = label
            visit(i + 1, max(maximum, label))

    labels[0] = 0
    visit(1, 0)
    return tuple(out)


def nonempty_subsets(universe):
    universe = tuple(universe)
    return tuple(
        tuple(x for bit, x in enumerate(universe) if mask & (1 << bit))
        for mask in range(1, 1 << len(universe))
    )


def covers(universe):
    universe = tuple(universe)
    subsets = nonempty_subsets(universe)
    target = frozenset(universe)
    out = []
    for mask in range(1, 1 << len(subsets)):
        row = tuple(subsets[i] for i in range(len(subsets)) if mask & (1 << i))
        if frozenset(x for patch in row for x in patch) == target:
            out.append(row)
    return tuple(out)


def canonical_partition(partition):
    return tuple(sorted((tuple(sorted(block)) for block in partition), key=lambda b: b[0]))


def block_map(partition):
    return {x: i for i, block in enumerate(partition) for x in block}


def restrict(partition, patch):
    patch = frozenset(patch)
    pieces = [tuple(x for x in block if x in patch) for block in partition]
    return canonical_partition(tuple(block for block in pieces if block))


def exact(partition, cover, locals_):
    return all(restrict(partition, patch) == canonical_partition(local)
               for patch, local in zip(cover, locals_, strict=True))


def matching(cover, locals_):
    for i, j in combinations(range(len(cover)), 2):
        overlap = frozenset(cover[i]) & frozenset(cover[j])
        if restrict(locals_[i], overlap) != restrict(locals_[j], overlap):
            return False
    return True


def generated_classes(universe, locals_):
    parent = {x: x for x in universe}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        a, b = root(a), root(b)
        if a != b:
            parent[max(a, b)] = min(a, b)

    for local in locals_:
        for block in local:
            for a, b in combinations(block, 2):
                union(a, b)
    grouped = {}
    for x in universe:
        grouped.setdefault(root(x), []).append(x)
    return canonical_partition(tuple(tuple(v) for v in grouped.values()))


def quotient_conflicts(classes, cover):
    index = block_map(classes)
    return frozenset(
        tuple(sorted((index[a], index[b])))
        for patch in cover for a, b in combinations(patch, 2)
        if index[a] != index[b]
    )


def safe_quotient_partitions(class_count, conflicts):
    return tuple(
        part for part in rgs_partitions(range(class_count))
        if all(tuple(sorted((a, b))) not in conflicts
               for block in part for a, b in combinations(block, 2))
    )


def lift(classes, quotient_partition):
    return canonical_partition(tuple(
        tuple(x for class_id in qblock for x in classes[class_id])
        for qblock in quotient_partition
    ))


def classify(universe, cover, locals_):
    universe = tuple(universe)
    cover = tuple(tuple(p) for p in cover)
    locals_ = tuple(canonical_partition(p) for p in locals_)
    generated = generated_classes(universe, locals_)
    contradiction = tuple(
        (i, a, b) for i, patch in enumerate(cover)
        for a, b in combinations(patch, 2)
        if block_map(generated)[a] == block_map(generated)[b]
        and block_map(locals_[i])[a] != block_map(locals_[i])[b]
    )
    direct = tuple(p for p in rgs_partitions(universe) if exact(p, cover, locals_))
    conflicts = quotient_conflicts(generated, cover)
    safe = safe_quotient_partitions(len(generated), conflicts) if not contradiction else ()
    lifted = tuple(lift(generated, p) for p in safe)
    complete = len(conflicts) == len(generated) * (len(generated) - 1) // 2
    result = {
        "matching": matching(cover, locals_),
        "generated": generated,
        "contradictions": contradiction,
        "exists": bool(direct),
        "direct": tuple(sorted(direct)),
        "conflicts": tuple(sorted(conflicts)),
        "safe": tuple(sorted(safe)),
        "lifted": tuple(sorted(lifted)),
        "complete": complete,
        "unique": len(direct) == 1,
    }
    result["classification_holds"] = set(direct) == set(lifted)
    result["existence_criterion_holds"] = bool(direct) == (not contradiction)
    result["uniqueness_iff_complete"] = (len(direct) == 1) == (bool(direct) and complete)
    return result


def canonical_instance(universe, cover, locals_):
    return {
        "universe": list(universe),
        "cover": [list(p) for p in cover],
        "locals": [[list(b) for b in p] for p in locals_],
    }


def seal(instance, semantic):
    payload = {"baseline": BASELINE, "definition": DEF_ID,
               "instance": instance, "semantic": semantic}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return sha256(raw).hexdigest()


def verify_certificate(certificate):
    if set(certificate) != {"instance", "semantic", "sha256"}:
        return False
    inst = certificate["instance"]
    semantic = classify(
        tuple(inst["universe"]), tuple(tuple(p) for p in inst["cover"]),
        tuple(tuple(tuple(b) for b in p) for p in inst["locals"]),
    )
    normalized = json.loads(json.dumps(semantic))
    return normalized == certificate["semantic"] and seal(inst, normalized) == certificate["sha256"]


def relabel_instance(universe, cover, locals_, permutation):
    mapping = dict(zip(universe, permutation, strict=True))
    new_universe = tuple(sorted(mapping.values()))
    rows = []
    for patch, local in zip(cover, locals_, strict=True):
        mapped_patch = tuple(sorted(mapping[x] for x in patch))
        mapped_local = canonical_partition(tuple(tuple(mapping[x] for x in b) for b in local))
        rows.append((mapped_patch, mapped_local))
    rows.sort(key=lambda x: x[0])
    return new_universe, tuple(x[0] for x in rows), tuple(x[1] for x in rows)


def transported_partition(partition, mapping):
    return canonical_partition(tuple(tuple(mapping[x] for x in block) for block in partition))


def run():
    rows = []
    all_ok = True
    relabel_checks = 0
    patch_order_checks = 0
    fixture_certificate = None
    for n in range(1, 4):
        universe = tuple(range(n))
        global_partitions = rgs_partitions(universe)
        count = matching_count = gluable = unique = witnesses = 0
        histogram = {}
        cover_rows = covers(universe)
        for cover in cover_rows:
            options = tuple(rgs_partitions(patch) for patch in cover)
            for locals_ in product(*options):
                count += 1
                result = classify(universe, cover, locals_)
                matching_count += int(result["matching"])
                gluable += int(result["exists"])
                unique += int(result["unique"])
                witness_count = len(result["direct"])
                witnesses += witness_count
                histogram[witness_count] = histogram.get(witness_count, 0) + 1
                invariants = (
                    result["classification_holds"],
                    result["existence_criterion_holds"],
                    result["uniqueness_iff_complete"],
                )
                all_ok &= all(invariants)
                reversed_result = classify(universe, tuple(reversed(cover)), tuple(reversed(locals_)))
                all_ok &= set(result["direct"]) == set(reversed_result["direct"])
                all_ok &= result["exists"] == reversed_result["exists"]
                all_ok &= result["unique"] == reversed_result["unique"]
                patch_order_checks += 1
                # Every relabelling through n<=3 transports the exact set.
                for perm in permutations(universe):
                    u2, c2, l2 = relabel_instance(universe, cover, locals_, perm)
                    r2 = classify(u2, c2, l2)
                    mapping = dict(zip(universe, perm, strict=True))
                    transported = {transported_partition(p, mapping) for p in result["direct"]}
                    all_ok &= transported == set(r2["direct"])
                    all_ok &= result["exists"] == r2["exists"]
                    all_ok &= result["unique"] == r2["unique"]
                    relabel_checks += 1
                if n == 3 and fixture_certificate is None:
                    inst = canonical_instance(universe, cover, locals_)
                    sem = json.loads(json.dumps(result))
                    fixture_certificate = {"instance": inst, "semantic": sem, "sha256": seal(inst, sem)}
        rows.append({
            "nodes": n, "covers": len(cover_rows), "assignments": count,
            "matching": matching_count, "gluable": gluable, "unique": unique,
            "gluing_histogram": sorted(histogram.items()), "global_witnesses": witnesses,
            "bell": len(global_partitions),
        })

    # Minimal disjoint singleton witness.
    witness = classify((0, 1), ((0,), (1,)), (((0,),), ((1,),)))
    disjoint_ok = witness["exists"] and not witness["unique"] and set(witness["direct"]) == {
        ((0,), (1,)), ((0, 1),)
    }

    # Certificate verifier must bind semantics to exact instance and reject resealing games.
    assert fixture_certificate is not None
    certificate_tests = {"valid": verify_certificate(fixture_certificate)}
    forged = json.loads(json.dumps(fixture_certificate))
    forged["semantic"]["unique"] = not forged["semantic"]["unique"]
    forged["sha256"] = seal(forged["instance"], forged["semantic"])
    certificate_tests["forged_count_or_semantic"] = not verify_certificate(forged)
    stale = json.loads(json.dumps(fixture_certificate))
    stale["instance"]["cover"] = [[0, 1, 2]]
    stale["instance"]["locals"] = [[[0], [1], [2]]]
    certificate_tests["stale_instance"] = not verify_certificate(stale)
    reordered = json.loads(json.dumps(fixture_certificate))
    reordered["instance"]["cover"].reverse()
    reordered["instance"]["locals"].reverse()
    certificate_tests["reordered_patch_rows_stale_hash"] = not verify_certificate(reordered)
    extra = json.loads(json.dumps(fixture_certificate))
    extra["metadata"] = {"claim": "pass"}
    certificate_tests["forged_metadata"] = not verify_certificate(extra)
    mutated = json.loads(json.dumps(fixture_certificate))
    before = verify_certificate(mutated)
    mutated["semantic"]["exists"] = not mutated["semantic"]["exists"]
    certificate_tests["post_check_mutation"] = before and not verify_certificate(mutated)

    expected = [
        {"nodes": 1, "covers": 1, "assignments": 1, "matching": 1, "gluable": 1, "unique": 1,
         "gluing_histogram": [(1, 1)], "global_witnesses": 1, "bell": 1},
        {"nodes": 2, "covers": 5, "assignments": 9, "matching": 9, "gluable": 9, "unique": 8,
         "gluing_histogram": [(1, 8), (2, 1)], "global_witnesses": 10, "bell": 2},
        {"nodes": 3, "covers": 109, "assignments": 1265, "matching": 505, "gluable": 481, "unique": 432,
         "gluing_histogram": [(0, 784), (1, 432), (2, 36), (3, 12), (5, 1)], "global_witnesses": 545, "bell": 5},
    ]
    expected_match = rows == expected
    result = {
        "schema": "veyra-independent-g4-check.v1", "baseline": BASELINE,
        "definition": DEF_ID, "generator_scope": "distinct nonempty carriers covering U; exhaustive n<=3",
        "rows": rows,
        "totals": {key: sum(row[key] for row in rows) for key in ("covers", "assignments", "matching", "gluable", "unique", "global_witnesses")},
        "expected_rows_match": expected_match, "all_frozen_claims_hold": all_ok,
        "relabel_checks": relabel_checks, "patch_order_checks": patch_order_checks,
        "disjoint_singleton_witness": disjoint_ok,
        "certificate_tests": certificate_tests,
        "verdict": "PASS" if expected_match and all_ok and disjoint_ok and all(certificate_tests.values()) else "REFUTE",
    }
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    run()
