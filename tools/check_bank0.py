#!/usr/bin/env python3
"""Fail a build when fixed ROM Bank 0 falls below its safety budget."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


AREA = re.compile(
    r"^(?P<name>_CODE|_HOME)\s+[0-9A-Fa-f]+\s+"
    r"(?P<size>[0-9A-Fa-f]+)\s+=\s+(?P<decimal>\d+)\. bytes",
    re.MULTILINE,
)
BANK0_CAPACITY = 0x3E00  # Cartridge bytes from 0x0200 through 0x3fff.


def inspect(map_path: Path, minimum: int, warning: int) -> dict[str, object]:
    text = map_path.read_text(encoding="utf-8", errors="replace")
    areas = {m.group("name"): int(m.group("decimal")) for m in AREA.finditer(text)}
    missing = sorted({"_CODE", "_HOME"} - areas.keys())
    if missing:
        raise ValueError(f"{map_path}: missing map areas: {', '.join(missing)}")
    used = areas["_CODE"] + areas["_HOME"]
    free = BANK0_CAPACITY - used
    return {
        "schema": "dmgformer-bank0-gate-v1",
        "map": str(map_path),
        "capacity_bytes": BANK0_CAPACITY,
        "code_bytes": areas["_CODE"],
        "home_bytes": areas["_HOME"],
        "used_bytes": used,
        "headroom_bytes": free,
        "minimum_headroom_bytes": minimum,
        "warning_headroom_bytes": warning,
        "pass": free >= minimum,
        "warning": free < warning,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("map", type=Path)
    parser.add_argument("--minimum", type=int, default=1024)
    parser.add_argument("--warning", type=int, default=2048)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = inspect(args.map, args.minimum, args.warning)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    level = "PASS" if result["pass"] else "FAIL"
    suffix = " (below preferred warning)" if result["warning"] else ""
    print(
        f"Bank 0 {level}: used={result['used_bytes']} "
        f"free={result['headroom_bytes']} minimum={args.minimum}{suffix}"
    )
    if not result["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
