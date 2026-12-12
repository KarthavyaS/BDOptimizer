import json
from pathlib import Path

from pydantic import TypeAdapter

from bdoptimizer import Experiment, OptimizationEngine, Result
from scripts.export_v03 import PLANS

ROOT = Path(__file__).parents[1]


def test_exported_contracts():
    folder = ROOT / "contracts" / "1.2"
    tasks = set()
    for f in (ROOT / "examples" / "v03").glob("*.json"):
        req = OptimizationEngine.load(f)
        tasks.add(req.task)
        assert req == TypeAdapter(Experiment).validate_json(
            (folder / f"{f.stem}.request.json").read_bytes()
        )
        result = Result.model_validate_json((folder / f"{f.stem}.response.json").read_bytes())
        assert req.task == result.task and result.checked
        PLANS[req.task].model_validate(result.plan)
    assert tasks == set(PLANS)


def test_local_json_schema_references():
    def walk(node, root):
        if isinstance(node, list):
            for child in node:
                walk(child, root)
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"]
                assert ref.startswith("#/$defs/")
                assert ref.split("/")[-1] in root["$defs"]
            for child in node.values():
                walk(child, root)

    schemas = list((ROOT / "contracts" / "1.2").glob("*.schema.json"))
    assert len(schemas) == 3
    for path in schemas:
        data = json.loads(path.read_text())
        walk(data, data)
