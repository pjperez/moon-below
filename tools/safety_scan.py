#!/usr/bin/env python3
"""Reject private paths, secrets, missing release files, and stale public identity."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {
    "", ".c", ".cff", ".css", ".h", ".html", ".json", ".jsonl", ".md",
    ".py", ".s", ".txt", ".yaml", ".yml", ".gitignore", ".gitattributes",
}
SKIP_PARTS = {".git", "__pycache__", "build"}
SKIP_SUFFIXES = {".gb", ".gif", ".png", ".pt", ".zip", ".exe", ".o", ".noi", ".map"}
REQUIRED = [
    "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "CITATION.cff",
    "CHANGELOG.md", "Makefile", ".github/workflows/build.yml",
    ".github/workflows/test.yml", ".github/workflows/release.yml",
    "docs/game.md", "docs/technical-overview.md", "docs/transformer-on-game-boy.md",
    "docs/model-card.md", "docs/reproducibility.md", "docs/architecture.md",
    "docs/benchmarks.md", "docs/proof-mode.md", "docs/limitations.md",
    "docs/narration-schema.md", "docs/quantized-tensor-contract.md",
    "LICENSES/MODEL.md", "LICENSES/DATASET.md", "LICENSES/ASSETS.md",
]
FORBIDDEN_PATH = re.compile(r"(?:^|[-_/])(phase\d|acceptance)(?:[-_/\.\d]|$)", re.I)
FORBIDDEN = [
    ("absolute Windows path", re.compile(r"(?<![A-Za-z])[A-Za-z]:[/\\](?![/\\])")),
    ("source workspace path", re.compile(r"C:[/\\]src[/\\]dmgformer", re.I)),
    ("Windows user directory", re.compile(r"C:[/\\]Users[/\\]", re.I)),
    ("private username", re.compile(r"pedroperez|PEDROP~1", re.I)),
    ("Unix home directory", re.compile(r"/(?:home|Users)/[^/\s]+/")),
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\bgh[opusr]_[A-Za-z0-9_]{20,}\b")),
    ("OpenAI key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
]


def public_text_files(root: Path):
    for path in root.rglob("*"):
        if not path.is_file() or any(part in SKIP_PARTS for part in path.parts):
            continue
        # The scanner necessarily contains literal examples of the values it
        # rejects.  Exclude its own source while continuing to scan every other
        # public text file.
        if path.resolve() == Path(__file__).resolve():
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        if path.suffix.lower() in TEXT_SUFFIXES or path.name in {"Makefile", "LICENSE"}:
            yield path


def scan(root: Path) -> list[str]:
    errors = []
    for relative in REQUIRED:
        if not (root / relative).is_file():
            errors.append(f"missing required public file: {relative}")
    for path in public_text_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        relative = path.relative_to(root).as_posix()
        for label, pattern in FORBIDDEN:
            match = pattern.search(text)
            if match:
                line = text.count("\n", 0, match.start()) + 1
                errors.append(f"{relative}:{line}: {label}")
        if FORBIDDEN_PATH.search(relative):
            errors.append(f"legacy process-oriented public path: {relative}")
    if (root / "gb/dmgformer.gb").exists():
        errors.append("stale public ROM identity: gb/dmgformer.gb exists")
    readme = (root / "README.md")
    if readme.exists():
        text = readme.read_text(encoding="utf-8")
        for claim in ("232 tokens", "20 tokens", "1.784", "1.892", "4,487", "1,671"):
            if claim not in text:
                errors.append(f"README is missing verified release value: {claim}")
        if not text.startswith("# Moon Below"):
            errors.append("README does not lead with the Moon Below product identity")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    errors = scan(args.root.resolve())
    if errors:
        print("Moon Below repository safety scan: FAIL", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print("Moon Below repository safety scan: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
