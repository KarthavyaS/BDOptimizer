import json
import sys
from pathlib import Path

import pytest

from bdoptimizer.__main__ import main


@pytest.mark.parametrize(
    ("changes", "status", "exit_code"),
    [
        ({}, "OPTIMAL", 0),
        ({"lanes": []}, "INFEASIBLE", 3),
        ({"problem_type": "undefined"}, "INVALID_INPUT", 2),
    ],
)
def test_cli(tmp_path, changes, status, exit_code, monkeypatch, capsys):
    data = json.loads((Path(__file__).parents[1] / "examples/allocation.json").read_text())
    path = tmp_path / "input.json"
    path.write_text(json.dumps(data | changes))
    monkeypatch.setattr(sys, "argv", ["bdoptimizer", str(path)])
    assert main() == exit_code
    assert json.loads(capsys.readouterr().out)["status"] == status
