#!/usr/bin/env python3
"""Assemble the deterministic Moon Below v1.0.0-rc1 public release archive."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "v1.0.0-rc1"
NAME = f"moon-below-{VERSION}"
TARGET = ROOT / "releases" / NAME
ARCHIVE = ROOT / "releases" / f"{NAME}.zip"
ROM = ROOT / "gb/moon-below.gb"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def sanitized_map(source: Path, destination: Path) -> None:
    lines = []
    for line in source.read_text(encoding="utf-8", errors="replace").splitlines():
        if re.match(r"^[A-Za-z]:[\\/]", line) or line.startswith(("/home/", "/tmp/", "/Users/")):
            marker = line.find("[")
            line = "<BUILD_PATH> " + (line[marker:] if marker >= 0 else "[object]")
        lines.append(line)
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def deterministic_zip(source: Path, destination: Path) -> None:
    if destination.exists():
        destination.unlink()
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted((item for item in source.rglob("*") if item.is_file()),
                           key=lambda item: item.relative_to(source).as_posix()):
            info = zipfile.ZipInfo(f"{source.name}/{path.relative_to(source).as_posix()}")
            info.date_time = (2026, 7, 14, 0, 0, 0)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED,
                             compresslevel=9)


def write_rom_audit(source: Path, destination: Path) -> None:
    audit = json.loads(source.read_text(encoding="utf-8"))
    model = audit["model"]
    sampling = audit["sampling"]
    lines = [
        "# Moon Below ROM audit", "",
        f"- Result: **{'PASS' if audit['pass'] else 'FAIL'}**",
        f"- ROM SHA-256: `{audit['sha256']}`",
        f"- ROM size: {audit['size_bytes']:,} bytes / {audit['allocated_banks']} banks",
        f"- Model parameters: {model['parameter_count']:,}",
        f"- Vocabulary: {model['vocabulary_size']} tokens",
        f"- Compiled model storage: {model['storage_bytes']:,} bytes",
        f"- Sampling: {sampling['strategy']}; k={sampling['k']}", "",
        "The audit found no complete reference narration, demo sentence, or known",
        "sentence-table symbol in the production ROM. The JSON report beside this",
        "file contains the complete string inventory and compiled tensor layout.", "",
    ]
    destination.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> int:
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)
    copy(ROM, TARGET / "moon-below.gb")
    (TARGET / "moon-below.gb.sha256").write_text(
        f"{sha256(ROM)}  moon-below.gb\n", encoding="ascii", newline="\n")
    copy(ROOT / "LICENSE", TARGET / "LICENSE")
    copy(ROOT / "THIRD_PARTY_NOTICES.md", TARGET / "THIRD_PARTY_NOTICES.md")
    copy(ROOT / "docs/model-card.md", TARGET / "model-card.md")
    copy(ROOT / "docs/limitations.md", TARGET / "limitations.md")
    copy(ROOT / "build/reports/release-report.json", TARGET / "release-report.json")
    copy(ROOT / "build/reports/rom-audit.json", TARGET / "rom-audit.json")
    write_rom_audit(ROOT / "build/reports/rom-audit.json", TARGET / "rom-audit.md")
    sanitized_map(ROOT / "gb/moon-below.map", TARGET / "moon-below.map")
    for path in sorted((ROOT / "screenshots/raw").glob("*.png")):
        copy(path, TARGET / "screenshots/raw" / path.name)
    for path in sorted((ROOT / "screenshots/composites").glob("*.png")):
        copy(path, TARGET / "screenshots/composites" / path.name)
    if (ROOT / "media/moon-below-demo.gif").exists():
        copy(ROOT / "media/moon-below-demo.gif", TARGET / "media/moon-below-demo.gif")
        copy(ROOT / "media/demo-metadata.json", TARGET / "media/demo-metadata.json")

    report = json.loads((ROOT / "build/reports/release-report.json").read_text(encoding="utf-8"))
    readme = f"""MOON BELOW {VERSION}

A generative horror adventure for the Nintendo Game Boy.

Open moon-below.gb in a Game Boy-compatible emulator or flash cartridge.
The deterministic game engine owns world truth; a small transformer generates
state-conditioned narration locally in the ROM. No server or API is used.

ROM SHA-256: {sha256(ROM)}
Model fingerprint: {report['fingerprints']['model_fingerprint']}

This release candidate is verified under PyBoy DMG timing. Physical original-
hardware validation remains pending; see limitations.md.

Source and build instructions:
https://github.com/pjperez/moon-below
"""
    (TARGET / "README.txt").write_text(readme, encoding="utf-8", newline="\n")

    manifest = {
        "schema": "moon-below-release-archive-v1",
        "version": VERSION,
        "rom_sha256": sha256(ROM),
        "model_fingerprint": report["fingerprints"]["model_fingerprint"],
        "files": {},
    }
    for path in sorted(item for item in TARGET.rglob("*") if item.is_file()):
        manifest["files"][path.relative_to(TARGET).as_posix()] = sha256(path)
    (TARGET / "release-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    deterministic_zip(TARGET, ARCHIVE)
    (ARCHIVE.with_suffix(".zip.sha256")).write_text(
        f"{sha256(ARCHIVE)}  {ARCHIVE.name}\n", encoding="ascii", newline="\n")
    print(json.dumps({"version": VERSION, "archive": str(ARCHIVE),
                      "archive_sha256": sha256(ARCHIVE),
                      "rom_sha256": sha256(ROM)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
