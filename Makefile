# Moon Below standalone public-release build.
#
# Linux/macOS: make rom
# Windows:      mingw32-make rom PYTHON=python GBDK_HOME=path/to/gbdk

PYTHON ?= python3

.PHONY: all inputs rom test audit screenshots demo verify release train-release-model safety

all: rom

inputs:
	$(PYTHON) tools/generate_release_inputs.py

rom: inputs
	$(PYTHON) tools/build_rom.py

test:
	$(PYTHON) tests/test_world.py
	$(PYTHON) tests/test_engine.py
	$(PYTHON) tests/test_routes.py
	$(PYTHON) tests/test_c_parity.py
	$(PYTHON) tests/test_narration.py
	$(PYTHON) tests/test_inference_parity.py
	$(PYTHON) tests/test_model_package.py

audit:
	$(PYTHON) adventure/game/evaluate_masks.py --integer-prompts 512
	$(PYTHON) adventure/game/audit_model.py
	$(PYTHON) tools/audit_rom.py gb/moon-below.gb --json build/reports/rom-audit.json --vocab adventure/game/data/vocab.json --data adventure/game/data --manifest build/reports/manifest.json

screenshots:
	$(PYTHON) tools/verify_ui.py --rom gb/moon-below.gb --output build/reports/ui-verification.json --screenshots
	$(PYTHON) tools/media_assets.py

demo:
	$(PYTHON) tools/capture_demo.py

safety:
	$(PYTHON) tools/safety_scan.py

verify:
	$(PYTHON) tools/verify_release.py

release: verify

# Reproduces the selected training schedule. Run in a disposable clean checkout:
# the command intentionally replaces the selected model artifacts.
train-release-model:
	$(PYTHON) adventure/game/train_models.py --candidate d24-f32-v232 --epochs 92
	$(PYTHON) adventure/game/train_models.py --candidate d24-f32-v232 --epochs 4 --resume
	$(PYTHON) adventure/game/train_models.py --select-only --candidate d24-f32-v232
