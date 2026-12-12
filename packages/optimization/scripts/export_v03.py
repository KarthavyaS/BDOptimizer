"""Emit planning 1.2 schemas and audited request/response pairs."""

import json
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter

from bdoptimizer import Experiment, OptimizationEngine, Result, Routes, StaffedPlan
from bdoptimizer.advanced import Candidate
from bdoptimizer.core import Contract, Options, Status, Units
from scripts.export_contract import remove_openapi

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "contracts" / "1.2"


class WarehousePlan(Contract):
    opened: list[Literal[0, 1]]
    flows: list[list[Units]]


class Period(Contract):
    order: Units
    emergency: Units
    closing: Units


class NetworkPlan(Contract):
    transfers: dict[str, list[Units]]
    inventory: dict[str, list[Period]]


class Points(Contract):
    points: list[Candidate]


class Comparison(Contract):
    name: str
    status: Status
    value: int | None
    delta: int | None


class Scenarios(Contract):
    scenarios: list[Comparison]


PLANS = {
    "schedule_search": StaffedPlan,
    "facility": WarehousePlan,
    "fleet": Routes,
    "network_inventory": NetworkPlan,
    "frontier": Points,
    "sensitivity": Scenarios,
}


def write(name, data):
    (OUT / name).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def schema(data):
    remove_openapi(data)
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **data}


def export():
    OUT.mkdir(parents=True, exist_ok=True)
    request = TypeAdapter(Experiment)
    write("planning-spec.schema.json", schema(request.json_schema()))
    options = Options.model_json_schema()
    del options["properties"]["solver"]
    options["title"] = "Solve options"
    write("solve-options.schema.json", schema(options))
    response = Result.model_json_schema(mode="serialization")
    response["required"] = list(response["properties"])
    response["$defs"] = {}
    response["allOf"] = [
        {
            "if": {"properties": {"status": {"enum": ["OPTIMAL", "FEASIBLE"]}}},
            "then": {"properties": {"checked": {"const": True}, "plan": {"type": "object"}}},
            "else": {"properties": {"checked": {"const": False}, "plan": {"type": "null"}}},
        }
    ]
    for task, plan in PLANS.items():
        body = plan.model_json_schema(mode="serialization")
        response["$defs"].update(body.pop("$defs", {}))
        response["allOf"].append(
            {
                "if": {"properties": {"task": {"const": task}}},
                "then": {"properties": {"plan": {"anyOf": [body, {"type": "null"}]}}},
            }
        )
    write("optimization-result.schema.json", schema(response))
    for f in sorted((ROOT / "examples" / "v03").glob("*.json")):
        p = request.validate_json(f.read_bytes())
        r = OptimizationEngine().solve(p)
        if not r.checked:
            raise RuntimeError(f"{f.name}: {r.reason}")
        PLANS[p.task].model_validate(r.plan)
        write(f"{f.stem}.request.json", json.loads(f.read_bytes()))
        write(f"{f.stem}.response.json", r.model_dump(mode="json"))


if __name__ == "__main__":
    export()
