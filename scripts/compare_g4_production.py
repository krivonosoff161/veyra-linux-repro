"""Post-freeze comparison of independent semantics with exact-SHA production."""

from __future__ import annotations

import importlib.util
import os
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
EXPORT = Path(os.environ["VEYRA_SOURCE_ROOT"])
spec = importlib.util.spec_from_file_location("independent_g4", HERE / "independent_g4_checker.py")
independent = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(independent)
sys.path.insert(0, str(EXPORT))

from src.core.observer_patch_atlas import (  # noqa: E402
    local_observer_section, observer_patch, observer_patch_atlas,
)
from src.core.observer_patch_gluing_classification import classify_exact_gluings  # noqa: E402


def run():
    checked = 0
    mismatches = []
    for n in range(1, 4):
        universe = tuple(range(n))
        for cover in independent.covers(universe):
            for locals_ in product(*(independent.rgs_partitions(p) for p in cover)):
                own = independent.classify(universe, cover, locals_)
                names = tuple(f"n{x}" for x in universe)
                atlas = observer_patch_atlas(
                    names,
                    tuple(observer_patch(f"P{i}", tuple(f"n{x}" for x in patch))
                          for i, patch in enumerate(cover)),
                )
                sections = tuple(
                    local_observer_section(
                        atlas, f"P{i}", tuple(tuple(f"n{x}" for x in block) for block in local)
                    ) for i, local in enumerate(locals_)
                )
                upstream = classify_exact_gluings(atlas, sections)
                observed = (
                    upstream.matching_family,
                    upstream.criterion.exact_gluing_exists,
                    upstream.unique_exact_gluing,
                    upstream.direct_exact_gluing_count,
                    upstream.classification_holds,
                    upstream.uniqueness_iff_conflict_complete,
                )
                expected = (
                    own["matching"], own["exists"], own["unique"], len(own["direct"]),
                    own["classification_holds"], own["uniqueness_iff_complete"],
                )
                if observed != expected:
                    mismatches.append({"n": n, "cover": cover, "locals": locals_,
                                       "expected": expected, "observed": observed})
                checked += 1
    print(json.dumps({
        "schema": "veyra-g4-independent-production-comparison.v1",
        "baseline": independent.BASELINE,
        "instances": checked,
        "mismatch_count": len(mismatches),
        "first_mismatches": mismatches[:3],
        "verdict": "PASS" if not mismatches and checked == 1275 else "REFUTE",
    }, sort_keys=True))


if __name__ == "__main__":
    run()
