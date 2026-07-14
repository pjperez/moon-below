# Build and reproducibility

## Validated environment

- Windows 11 x64.
- Python 3.12.10.
- GBDK-2020 4.5.0.
- Bundled SDCC 4.5.1, build 15267, SM83 target.
- LLVM clang 22.1.5 for native parity.
- PyTorch 2.6.0 CPU.
- PyBoy 2.7.0.
- Pillow 12.2.0.

The repository also contains Linux CI using the official GBDK 4.5.0 Linux x64
archive. macOS has not been tested and is not claimed.

## Setup

Create a Python environment and install the pinned packages:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows activate with `.venv\Scripts\activate` and use `python` in place of
`python3` if necessary.

Download the official GBDK-2020 4.5.0 archive for your platform, extract it,
and either set `GBDK_HOME` to that directory or put its `bin` directory on
`PATH`. Install clang or GCC for native parity tests.

## One-command ROM build

```sh
make rom
```

Windows:

```text
mingw32-make rom PYTHON=python GBDK_HOME=<extracted-gbdk-directory>
```

The build regenerates all derived source and writes:

- `gb/moon-below.gb`;
- `gb/moon-below.gb.sha256`;
- raw linker map and symbols beside the ROM;
- `build/build-report.json` with banks, WRAM, runtime fingerprint, and toolchain.

No source path outside this repository is read. GBDK and Python/native tools are
documented external dependencies rather than hidden source dependencies.

## Full release verification

```sh
make verify
```

This command deletes known generated C files, rebuilds them, runs all host
tests, evaluates masks and ML behavior, links the ROM twice, compares the two
ROM hashes, runs Python/Game Boy parity and production UI flows, audits ROM
strings, captures media, verifies fingerprints/licenses/docs, sanitizes the map,
and creates the release archive.

Expected output identity:

```text
ROM SHA-256: 9606843EF6F5E19C0985D6D7332FFE3845C095CADD159107890400204F448B30
Model fingerprint: E4757CDAC4FD154C
```

`release-fingerprints.json` is a hard gate. Updating it requires an explicit
reviewed `--update-fingerprints` run; normal verification never updates itself.

## Byte reproducibility

The verification command links the same regenerated inputs twice under distinct
output names and requires identical ROM bytes. Map files are not byte
reproducible across machines because the linker records toolchain and temporary
paths. The public archive includes a path-sanitized map; map nondeterminism does
not affect the ROM.

## Training reproduction

Normal builds never retrain. To rerun the selected schedule:

```sh
make train-release-model
```

Run this only in a disposable clean checkout. It performs 92 base epochs and a
four-epoch fine-tune with fixed seeds and one CPU thread. Compare the resulting
metrics and graph with the committed model; exact PyTorch checkpoint bytes are
not promised across library/CPU versions.

## Emulator methodology

PyBoy runs with `window="null"` and sound disabled in DMG mode. A VBlank
interrupt inside the ROM counts frames. Screenshots are raw 160×144 images;
scaled versions use nearest-neighbour only. See `docs/benchmarks.md`.
