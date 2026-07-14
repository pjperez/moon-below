#!/usr/bin/env python3
"""Rebuild, verify, and package the standalone Moon Below release."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
ROM = ROOT / "gb/moon-below.gb"
REPORTS = ROOT / "build/reports"
EXPECTED = ROOT / "release-fingerprints.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def call(*arguments: str) -> None:
    command = [PYTHON, *arguments]
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def fingerprints() -> dict:
    package = json.loads(
        (ROOT / "adventure/game/model-package.json").read_text(encoding="utf-8"))
    return {
        "rom_sha256": sha256(ROM),
        "model_sha256": package["tensors"]["graph_sha256"].upper(),
        "model_fingerprint": package["model_fingerprint"],
        "dataset_fingerprint": package["dataset_fingerprint"],
        "dataset_split_manifest_sha256": sha256(
            ROOT / "adventure/game/data/split-manifest.json"),
        "vocabulary_sha256": sha256(ROOT / "adventure/game/data/vocab.json"),
        "world_sha256": sha256(ROOT / "adventure/game/generated/world.json"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--update-fingerprints", action="store_true",
        help="write reviewed release fingerprints after an intentional identity change")
    parser.add_argument(
        "--skip-demo", action="store_true",
        help="skip GIF capture for a faster local verification run")
    args = parser.parse_args()
    started = time.perf_counter()

    call("tools/safety_scan.py")
    call("tools/generate_release_inputs.py", "--clean")
    for test in (
        "test_world.py", "test_engine.py", "test_routes.py", "test_c_parity.py",
        "test_narration.py", "test_inference_parity.py", "test_model_package.py",
    ):
        call(f"tests/{test}")
    call("tools/simulate_game.py")
    call("adventure/game/evaluate_masks.py", "--integer-prompts", "512")
    call("adventure/game/audit_model.py")

    sys.path.insert(0, str(ROOT / "tools"))
    from build_rom import build  # noqa: PLC0415

    first = build(ROM)
    reproducible_path = ROOT / "gb/moon-below-repro.gb"
    second = build(reproducible_path)
    reproducible = first["rom_sha256"] == second["rom_sha256"]
    for suffix in (".gb", ".map", ".noi", ".sym", ".gb.sha256"):
        path = (ROOT / "gb/moon-below-repro").with_suffix(suffix)
        if path.exists():
            path.unlink()
    (ROOT / "build/build-report.json").write_text(
        json.dumps(first, indent=2) + "\n", encoding="utf-8", newline="\n")
    if not reproducible:
        raise RuntimeError("two clean links produced different ROM bytes")

    call("tools/audit_rom.py", "gb/moon-below.gb", "--json",
         "build/reports/rom-audit.json", "--vocab",
         "adventure/game/data/vocab.json", "--data", "adventure/game/data",
         "--manifest", "build/reports/manifest.json")
    call("tools/verify_rom.py", "--rom", "gb/moon-below.gb",
         "--output", "build/reports/rom-verification.json")
    call("tools/verify_ui.py", "--rom", "gb/moon-below.gb",
         "--output", "build/reports/ui-verification.json", "--screenshots")
    call("tools/verify_routes.py", "--rom", "gb/moon-below.gb",
         "--output", "build/reports/route-verification.json")
    call("tools/release_report.py")
    call("tools/media_assets.py")
    if not args.skip_demo:
        call("tools/capture_demo.py")

    actual = fingerprints()
    if args.update_fingerprints:
        EXPECTED.write_text(
            json.dumps(actual, indent=2) + "\n", encoding="utf-8", newline="\n")
    if not EXPECTED.exists():
        raise RuntimeError(
            "release-fingerprints.json is missing; review then use --update-fingerprints")
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    if actual != expected:
        raise RuntimeError(f"release fingerprint mismatch\nexpected={expected}\nactual={actual}")

    call("tools/safety_scan.py")
    call("tools/package_release.py")
    release_report = json.loads(
        (REPORTS / "release-report.json").read_text(encoding="utf-8"))
    demo_path = ROOT / "media/demo-metadata.json"
    demo = json.loads(demo_path.read_text(encoding="utf-8")) if demo_path.exists() else None
    gates = {
        "repository_safety": True,
        "clean_generated_rebuild": True,
        "host_and_parity_tests": True,
        "byte_reproducible_rom": reproducible,
        "rom_filename": ROM.name == "moon-below.gb",
        "cartridge_title": first["cartridge_title"] == "MOON BELOW",
        "runtime_verification": bool(release_report["pass"]),
        "fingerprints_match": actual == expected,
        "licenses_present": all((ROOT / path).exists() for path in (
            "LICENSE", "LICENSES/MODEL.md", "LICENSES/DATASET.md",
            "LICENSES/ASSETS.md", "THIRD_PARTY_NOTICES.md")),
        "official_media_matches_rom": (
            json.loads((ROOT / "screenshots/metadata.json").read_text(encoding="utf-8"))[
                "rom_sha256"] == actual["rom_sha256"]),
        "demo_matches_rom": args.skip_demo or (
            demo is not None and demo["rom_sha256"] == actual["rom_sha256"]),
        "release_archive": (ROOT / "releases/moon-below-v1.0.0-rc1.zip").exists(),
    }
    report = {
        "schema": "moon-below-release-verification-v1",
        "version": "v1.0.0-rc1",
        "pass": all(gates.values()),
        "gates": gates,
        "fingerprints": actual,
        "duration_seconds": time.perf_counter() - started,
        "physical_hardware_validation": "pending",
    }
    (REPORTS / "verification.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    lines = [
        "# Moon Below verification", "",
        f"- Version: `{report['version']}`",
        f"- Result: **{'PASS' if report['pass'] else 'FAIL'}**",
        f"- ROM SHA-256: `{actual['rom_sha256']}`",
        f"- Model fingerprint: `{actual['model_fingerprint']}`", "",
        "## Checks", "",
    ]
    lines.extend(
        f"- {'PASS' if value else 'FAIL'} — `{name}`" for name, value in gates.items())
    (REPORTS / "verification.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"pass": report["pass"], "gates": gates,
                      "fingerprints": actual}, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
