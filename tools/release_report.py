#!/usr/bin/env python3
"""Create a compact public verification report from generated evidence."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "build/reports"


def load(name: str) -> dict:
    path = REPORTS / name
    if not path.exists():
        raise FileNotFoundError(f"required verification artifact is missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def main() -> int:
    model_audit = load("model-audit.json")
    rom = load("rom-verification.json")
    ui = load("ui-verification.json")
    routes = load("route-verification.json")
    rom_audit = load("rom-audit.json")
    package = json.loads(
        (ROOT / "adventure/game/model-package.json").read_text(encoding="utf-8"))
    dataset = json.loads(
        (ROOT / "adventure/game/data/dataset-card.json").read_text(encoding="utf-8"))
    split = json.loads(
        (ROOT / "adventure/game/data/split-manifest.json").read_text(encoding="utf-8"))
    ui_source = (ROOT / "gb/src/ui.c").read_text(encoding="utf-8")

    required_screens = [
        "title.png", "intro-1.png", "intro-2.png", "intro-3.png", "intro-4.png",
        "gameplay.png", "status.png", "proof-same-state-a.png",
        "proof-same-state-b.png", "proof-changed-state.png",
        "proof-token-data.png", "ending-1.png", "ending-2.png", "ending-3.png",
    ]
    screenshots = {
        name: (REPORTS / "screenshots" / name).exists() for name in required_screens
    }
    cryptic_labels = sorted(set(re.findall(r"\b(?:F|L|W|C|K):", ui_source)))
    fingerprints = {
        "rom_sha256": sha256(ROOT / "gb/moon-below.gb"),
        "model_sha256": package["tensors"]["graph_sha256"].upper(),
        "model_fingerprint": package["model_fingerprint"],
        "dataset_fingerprint": package["dataset_fingerprint"],
        "dataset_split_manifest_sha256": sha256(
            ROOT / "adventure/game/data/split-manifest.json"),
        "vocabulary_sha256": sha256(ROOT / "adventure/game/data/vocab.json"),
        "world_sha256": sha256(ROOT / "adventure/game/generated/world.json"),
    }
    gates = {
        "model_behavior": bool(model_audit["pass"]),
        "rom_engine_and_inference": bool(rom["pass"]),
        "player_interface": bool(ui["pass"]),
        "curated_routes": bool(routes["pass"]),
        "rom_string_audit": bool(rom_audit["pass"]),
        "no_complete_runtime_sentences": not rom_audit["strings"][
            "complete_reference_narrations_found"],
        "no_sentence_table_symbols": not rom_audit["sentence_table_symbols"],
        "no_cryptic_status_labels": not cryptic_labels,
        "all_public_screenshots": all(screenshots.values()),
        "same_state_variation": ui["gates"]["proof_same_state_variation"],
        "changed_state_conditioning": ui["gates"]["proof_changed_state"],
        "generated_introduction": ui["gates"]["four_generated_intro_segments"],
        "generated_ending": ui["gates"]["three_generated_ending_segments"],
        "bank0_headroom": ui["gates"]["bank0"],
        "static_wram": ui["gates"]["static_wram"],
    }
    report = {
        "schema": "moon-below-release-report-v1",
        "pass": all(gates.values()),
        "gates": gates,
        "fingerprints": fingerprints,
        "selected_model": {
            "candidate": package["quality_metrics"]["candidate"],
            "epochs": package["quality_metrics"]["epochs"],
            "parameters": package["quality_metrics"]["parameters"],
            "vocabulary": package["graph"]["VOCAB"],
            "context": package["graph"]["CTX"],
        },
        "dataset": {
            "valid_records": dataset["valid_records"],
            "contradiction_records": dataset["contradiction_records"],
            "train": split["counts"]["train"],
            "validation": split["counts"]["validation"],
            "test": split["counts"]["test"],
        },
        "performance": {
            **rom["performance"],
            "average_render_frames": ui["timing"]["average_render_frames"],
        },
        "memory": rom["memory"],
        "route_ending_coverage": routes["ending_coverage"],
        "screenshots": screenshots,
        "evidence": {
            "model": "build/reports/model-audit.json",
            "rom": "build/reports/rom-verification.json",
            "ui": "build/reports/ui-verification.json",
            "routes": "build/reports/route-verification.json",
            "strings": "build/reports/rom-audit.json",
        },
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "release-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    lines = [
        "# Moon Below release verification", "",
        f"- Result: **{'PASS' if report['pass'] else 'FAIL'}**",
        f"- ROM: `{fingerprints['rom_sha256']}`",
        f"- Model: `{fingerprints['model_fingerprint']}`",
        f"- Parameters: {report['selected_model']['parameters']:,}",
        f"- Average inference: {rom['performance']['average_seconds_per_token']:.3f} s/token",
        f"- Worst inference: {rom['performance']['worst_seconds_per_token']:.3f} s/token",
        f"- Bank 0 headroom: {rom['memory']['bank0']['headroom_bytes']} bytes",
        f"- Static WRAM: {rom['memory']['static_wram_bytes']} bytes", "",
        "## Checks", "",
    ]
    lines.extend(
        f"- {'PASS' if value else 'FAIL'} — `{name}`" for name, value in gates.items())
    (REPORTS / "release-report.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"pass": report["pass"], "gates": gates,
                      "fingerprints": fingerprints}, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
