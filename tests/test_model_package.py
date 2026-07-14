"""Model-package compatibility and explicit metadata gates."""
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from model_compiler import compile_model
from model_package import explicit_contract, validate


def main() -> None:
    path = ROOT / "adventure/game/experiments/d24-f32-v232/model_quant.json"
    graph = json.loads(path.read_text())
    compiled = compile_model(graph, "bank-aware")
    expected = {
        "CTX": 20,
        "DIM": 24,
        "FFN_DIM": 32,
        "VOCAB": 232,
        "N_HEADS": 1,
    }
    assert validate(graph, compiled, expected) == []
    contract = explicit_contract(graph["attn"])
    assert contract["score_delta_scale"] == {
        "multiplier": 1, "right_shift": 17, "clamp_min": 0, "clamp_max": 63}
    assert contract["division"] == "truncate_toward_zero"
    broken = copy.deepcopy(graph)
    broken["dims"]["DIM"] = 25
    assert any("DIM=25" in error for error in validate(broken, compiled, expected))
    broken = copy.deepcopy(graph)
    broken["attn"]["contract"] = {"probability_scale": 127}
    try:
        compile_model(broken)
    except ValueError as error:
        assert "Q0.8" in str(error)
    else:
        raise AssertionError("incompatible probability scale was accepted")
    print("test_model_package: PASSED")


if __name__ == "__main__":
    main()
