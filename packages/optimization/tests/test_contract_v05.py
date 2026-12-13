import json
from pathlib import Path

import pytest

from bdoptimizer import OptimizationEngine, QualityResult, verify_quality
from benchmarks.quality import large_delivery

ROOT = Path(__file__).parents[1]
OUT = ROOT / "contracts" / "1.4"


@pytest.mark.parametrize("name", ["inventory", "robust", "delivery", "schedule"])
def test_replay_export(name):
    request = OptimizationEngine.load(OUT / f"{name}.request.json")
    assert request == OptimizationEngine.load(ROOT / "examples" / "v05" / f"{name}.json")
    result = QualityResult.model_validate_json((OUT / f"{name}.response.json").read_bytes())
    assert verify_quality(request, result).model_dump(mode="json") == json.loads(
        (OUT / f"{name}.certificate.json").read_text()
    )


def test_fabricated_closed_gap_rejected():
    p = large_delivery(45, 9).model_copy(update={"method": "sweep"})
    r = OptimizationEngine().solve(p)
    assert r.gap > 0
    forged = r.model_copy(
        update={
            "status": "OPTIMAL",
            "best_bound": r.objective_value,
            "evidence": {**r.evidence, "absolute_gap": 0, "relative_gap": 0.0},
        }
    )
    with pytest.raises(ArithmeticError, match="bound"):
        verify_quality(p, forged, limit=0)


def test_schema_links():
    def walk(obj, schema):
        if isinstance(obj, dict):
            if "$ref" in obj:
                assert (
                    obj["$ref"].startswith("#/$defs/")
                    and obj["$ref"].split("/")[-1] in schema["$defs"]
                )
            for x in obj.values():
                walk(x, schema)
        if isinstance(obj, list):
            for x in obj:
                walk(x, schema)

    schemas = list(OUT.glob("*.schema.json"))
    assert len(schemas) == 4
    for f in schemas:
        data = json.loads(f.read_text())
        walk(data, data)
