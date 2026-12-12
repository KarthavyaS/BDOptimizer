"""Export the additive 1.4 contracts, executable examples and certificates."""

import json
from pathlib import Path

from pydantic import TypeAdapter

from bdoptimizer import Certificate, OptimizationEngine, Quality, QualityResult, verify_quality
from bdoptimizer.core import Options
from bdoptimizer.models_v14 import PLANS
from scripts.export_v03 import schema

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "contracts" / "1.4"


def write(name, obj):
    (OUT / name).write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf8")


def export():
    OUT.mkdir(parents=True, exist_ok=True)
    write("planning-spec.schema.json", schema(TypeAdapter(Quality).json_schema()))
    options = Options.model_json_schema()
    del options["properties"]["solver"]
    options["title"] = "Solve options"
    write("solve-options.schema.json", schema(options))
    write("certificate.schema.json", schema(Certificate.model_json_schema(mode="serialization")))
    result = QualityResult.model_json_schema(mode="serialization")
    result["required"] = list(result["properties"])
    result["$defs"] = {}
    result["allOf"] = [
        {
            "if": {"properties": {"status": {"enum": ["OPTIMAL", "FEASIBLE"]}}},
            "then": {
                "properties": {
                    "checked": {"const": True},
                    "plan": {"type": "object"},
                    "objective_value": {"type": "integer"},
                }
            },
            "else": {"properties": {"checked": {"const": False}, "plan": {"type": "null"}}},
        }
    ]
    for task, cls in PLANS.items():
        body = cls.model_json_schema(mode="serialization")
        result["$defs"].update(body.pop("$defs", {}))
        result["allOf"].append(
            {
                "if": {"properties": {"task": {"const": task}}},
                "then": {"properties": {"plan": {"anyOf": [body, {"type": "null"}]}}},
            }
        )
    write("optimization-result.schema.json", schema(result))
    engine = OptimizationEngine()
    for f in sorted((ROOT / "examples" / "v05").glob("*.json")):
        req = engine.load(f)
        response = engine.solve(req)
        certificate = verify_quality(req, response)
        if response.status != "OPTIMAL" or (
            req.task != "stochastic_stock" and certificate.optimality != "verified"
        ):
            raise RuntimeError(f"Unverified fixture {f.name}")
        write(f"{f.stem}.request.json", json.loads(f.read_bytes()))
        write(f"{f.stem}.response.json", response.model_dump(mode="json"))
        write(f"{f.stem}.certificate.json", certificate.model_dump(mode="json"))


if __name__ == "__main__":
    export()
