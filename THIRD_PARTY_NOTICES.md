# Third-party notices

Moon Below's project-authored source, data, model, and media use the root MIT
License. The public source repository does not vendor a compiler or emulator.

## DMGFormer

The Game Boy inference runtime builds on
[DMGFormer](https://github.com/pjperez/dmgformer), Copyright (c) 2026 Pedro
Perez and MIT licensed. Moon Below carries the required runtime code directly
rather than depending on a submodule.

## GBDK-2020 4.5.0 and SDCC

GBDK-2020 is an external build dependency and is not included in this
repository. The ROM links the GBDK runtime library. GBDK's distribution states
that the runtime library uses GPLv2 with a linking exception; a copy is included
at `third_party/GBDK-GPLV2-LE.txt`. GBDK also contains components under their
own licenses. Consult the complete `licenses/` directory in the official GBDK
4.5.0 distribution when redistributing the toolchain itself.

- Project: https://github.com/gbdk-2020/gbdk-2020
- Release: https://github.com/gbdk-2020/gbdk-2020/releases/tag/4.5.0
- Compiler backend: SDCC, distributed with GBDK

The GBDK toolchain is used to produce the ROM; it is not redistributed in the
Moon Below source or release archive.

## PyBoy 2.7.0

PyBoy is an external test and capture dependency used for DMG-mode verification
timing and screenshots. It is not embedded in the ROM or release archive.

- Project: https://github.com/Baekalfen/PyBoy

## PyTorch and Pillow

PyTorch 2.6.0 is used for model training/evaluation. Pillow 12.2.0 is used to
save raw emulator frames, nearest-neighbour screenshots, composites, and GIFs.
Neither library is embedded in the Game Boy ROM.
