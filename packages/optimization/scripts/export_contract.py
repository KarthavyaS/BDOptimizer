"""Export the additive planning 1.1 contract and checked output examples."""

import json
from pathlib import Path

from bdoptimizer import CONSTRAINTS, OBJECTIVES, Analysis, OptimizationEngine, PlanningSpec

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "contracts" / "1.1"


def write(name, data):
    (OUT / name).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def remove_openapi(obj):
    if isinstance(obj, dict):
        obj.pop("discriminator", None)
        for child in obj.values():
            remove_openapi(child)
    if isinstance(obj, list):
        for child in obj:
            remove_openapi(child)


def export():
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
    request = meta | PlanningSpec.model_json_schema()
    remove_openapi(request)
    request["properties"]["objectives"]["uniqueItems"] = True
    request["allOf"] = [
        {
            "if": {"required": ["mode"], "properties": {"mode": {"const": "pareto"}}},
            "then": {"properties": {"objectives": {"minItems": 2, "maxItems": 2}}},
            "else": {"properties": {"max_points": {"type": "null"}}},
        }
    ]
    for family, goals in OBJECTIVES.items():
        types = list(CONSTRAINTS) if family == "scheduling" else ["metric_limit"]
        request["allOf"].append(
            {
                "if": {
                    "properties": {"problem": {"properties": {"problem_type": {"const": family}}}}
                },
                "then": {
                    "properties": {
                        "objectives": {"items": {"enum": list(goals)}},
                        "constraints": {
                            "items": {
                                "properties": {
                                    "type": {"enum": types},
                                    "metric": {"enum": list(goals)},
                                }
                            }
                        },
                    }
                },
            }
        )
    write("planning-spec.schema.json", request)
    response = meta | Analysis.model_json_schema(mode="serialization")
    for d in [response, *response["$defs"].values()]:
        if "properties" in d:
            d["required"] = list(d["properties"])
    response["$defs"]["Options"]["properties"]["solver"] = {"const": "cp_sat"}
    write("analysis.schema.json", response)
    write(
        "registry.json",
        {
            "engine": "0.2.0",
            "schema_version": "1.1",
            "solver": "cp_sat",
            "sense": "minimize",
            "objectives": {k: dict(v) for k, v in OBJECTIVES.items()},
            "constraints": {
                k: {
                    "definition": v.__name__,
                    "families": list(OBJECTIVES) if k == "metric_limit" else ["scheduling"],
                    "relaxable": k == "metric_limit",
                }
                for k, v in CONSTRAINTS.items()
            },
        },
    )
    engine = OptimizationEngine()
    for file in sorted((ROOT / "examples" / "advanced").glob("*.json")):
        spec = engine.load(file)
        r = engine.solve(spec)
        if not isinstance(r, Analysis) or not r.complete:
            raise RuntimeError(f"Unfinished example {file}")
        write(file.stem + ".request.json", json.loads(file.read_text()))
        write(file.stem + ".response.json", r.model_dump(mode="json"))


if __name__ == "__main__":
    export()
