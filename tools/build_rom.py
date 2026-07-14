#!/usr/bin/env python3
"""Build the standalone Moon Below ROM with a pinned external GBDK toolchain."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
GB = ROOT / "gb"
SRC = GB / "src"

COMMON_FLAGS = [
    "-Isrc", "-Wf--opt-code-speed", "-Wf--max-allocs-per-node50000",
    "-DDMGFORMER_KV_CACHE", "-DDMGFORMER_DOT_ASM",
    "-DDMGFORMER_LR35902_QUARTER", "-DDMGFORMER_ATTENTION_KERNEL",
    "-DDMGFORMER_ATTENTION_DOT", "-DDMGFORMER_COMPUTE_LAYOUT",
    "-DDMGFORMER_ADVENTURE_CANDIDATES", "-DDMGFORMER_EXTERNAL_GENERATION",
]
LINK_FLAGS = [
    "-Wm-yoA", "-Wm-yt0x19", '-Wm-yn"MOON BELOW"', "-Wl-m", "-Wl-j",
]
COLD_OBJECTS = [
    ("moon_engine.bo6.o", "src/moon_engine.c", ["-Wf--opt-code-speed", "-Wf-bo6"]),
    ("moon_world_generated.bo6.o", "src/moon_world_generated.c", ["-Wf-bo6"]),
    ("adventure.bo6.o", "src/adventure.c", ["-Wf--opt-code-size", "-Wf-bo6"]),
    ("adventure_prefix_cache.bo7.o", "src/adventure_prefix_cache.c", ["-Wf--opt-code-size", "-Wf-bo7"]),
    ("moon_masks.bo5.o", "src/moon_masks.c", ["-Wf--opt-code-size", "-Wf-bo5"]),
]
SOURCES = [
    "src/main.c", "src/gameplay_runtime.c", "src/ui.c", "src/ui_vocab.c",
    "src/generation.c", "src/sampling.c", "src/generation_mask.c",
    "src/adventure_compute.c", "src/fixed_matrix_lr35902.s",
    "src/transformer.c", "src/fixedpoint.c",
    "src/multiply_quarter_lr35902.s", "src/quarter_square_table.s",
    "src/dot_lr35902.s", "src/dot16_lr35902.s", "src/weight_reader.c",
    "src/chunked_weight_reader.c", "src/rom_weight_reader.c",
    "src/model_weights.c", "src/model_storage.c", "src/vocab.c",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def find_lcc() -> Path:
    home = os.environ.get("GBDK_HOME")
    candidates = []
    if home:
        candidates.append(Path(home) / "bin" / ("lcc.exe" if os.name == "nt" else "lcc"))
    located = shutil.which("lcc")
    if located:
        candidates.append(Path(located))
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise RuntimeError(
        "GBDK-2020 4.5.0 was not found. Set GBDK_HOME to the extracted GBDK directory "
        "or put lcc on PATH. See docs/reproducibility.md."
    )


def run(command: list[str], cwd: Path = GB) -> None:
    result = subprocess.run(command, cwd=cwd, text=True)
    if result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(command)}")


def bank_sizes(map_path: Path) -> dict[str, int]:
    text = map_path.read_text(encoding="utf-8", errors="replace")
    return {name: int(size) for name, size in re.findall(
        r"^(_CODE_[1-9]\d*)\s+[0-9A-Fa-f]+\s+[0-9A-Fa-f]+\s+=\s+(\d+)\. bytes",
        text, re.MULTILINE)}


def map_symbol(map_path: Path, name: str) -> int:
    text = map_path.read_text(encoding="utf-8", errors="replace")
    match = re.search(rf"\b([0-9A-Fa-f]{{8}})\s+{re.escape(name)}\b", text)
    if not match:
        raise RuntimeError(f"link map is missing {name}")
    return int(match.group(1), 16)


def runtime_fingerprint() -> str:
    digest = hashlib.sha256()
    files = sorted(
        [path for path in SRC.iterdir() if path.suffix.lower() in {".c", ".h", ".s"}],
        key=lambda path: path.name,
    )
    for path in files:
        digest.update(path.relative_to(ROOT).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest().upper()


def build(output: Path) -> dict:
    lcc = find_lcc()
    output = output.resolve()
    if output.parent != GB.resolve():
        raise RuntimeError("ROM output must be inside gb/ so GBDK emits adjacent map/noi files")
    for object_name, source, flags in COLD_OBJECTS:
        run([str(lcc), "-Isrc", *flags, "-c", "-o", object_name, source])
    model_banks = [path.relative_to(GB).as_posix()
                   for path in sorted(SRC.glob("model_bank_*.c"))]
    objects = [name for name, _, _ in COLD_OBJECTS]
    run([str(lcc), *COMMON_FLAGS, *LINK_FLAGS, "-o", output.name,
         *SOURCES, *model_banks, *objects])
    if not output.exists():
        raise RuntimeError("GBDK returned success without producing the ROM")
    title = output.read_bytes()[0x134:0x144].split(b"\0", 1)[0].decode("ascii", "replace")
    if title != "MOON BELOW":
        raise RuntimeError(f"cartridge header title is {title!r}, expected 'MOON BELOW'")
    map_path = output.with_suffix(".map")
    sys.path.insert(0, str(ROOT / "tools"))
    from check_bank0 import inspect as inspect_bank0  # noqa: PLC0415
    bank0 = inspect_bank0(map_path, 1024, 2048)
    report = {
        "schema": "moon-below-build-v1",
        "rom": output.relative_to(ROOT).as_posix(),
        "rom_sha256": sha256(output),
        "rom_bytes": output.stat().st_size,
        "cartridge_title": title,
        "cartridge_type": "MBC5",
        "model_fingerprint": json.loads(
            (ROOT / "adventure/game/model-package.json").read_text(encoding="utf-8")
        )["model_fingerprint"],
        "runtime_fingerprint": runtime_fingerprint(),
        "bank0": bank0,
        "switchable_bank_bytes": bank_sizes(map_path),
        "static_wram_bytes": map_symbol(map_path, "s__HEAP") - 0xC000,
        "toolchain": {"gbdk": "4.5.0", "lcc": str(lcc)},
    }
    report["pass"] = (
        report["rom_bytes"] == 131072 and bank0["pass"] and
        report["static_wram_bytes"] < 5000 and
        all(value <= 16384 for value in report["switchable_bank_bytes"].values())
    )
    build_dir = ROOT / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / "build-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    output.with_suffix(".gb.sha256").write_text(
        f"{report['rom_sha256']}  {output.name}\n", encoding="ascii", newline="\n")
    print(json.dumps(report, indent=2))
    if not report["pass"]:
        raise RuntimeError("ROM build gates failed")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=GB / "moon-below.gb")
    args = parser.parse_args()
    build(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
