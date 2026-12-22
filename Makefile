PYTHON ?= python3
CODE := src tests scripts

.PHONY: fmt fmt-check lint test smoke version-check build readme-hero clean

fmt:
	$(PYTHON) -m black $(CODE)

fmt-check:
	$(PYTHON) -m black --check $(CODE)

lint:
	$(PYTHON) -m ruff check $(CODE)
	$(PYTHON) -m pylint $(CODE)

test:
	$(PYTHON) -m unittest discover -s tests

smoke:
	avv --version
	avs --version
	avv --help >/dev/null
	avs --help >/dev/null

version-check:
	bash scripts/release/check-version-consistency.sh

build:
	$(PYTHON) -m build

readme-hero:
	uv run scripts/readme/build_readme_hero.py

clean:
	rm -rf build dist src/*.egg-info
	find . -type d \( -name __pycache__ -o -name .ruff_cache \) -prune -exec rm -rf {} +
