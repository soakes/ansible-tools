#!/usr/bin/env bash
set -euo pipefail

release_tag="${1:?stable release tag is required}"

if [[ ! "${release_tag}" =~ ^v([0-9]+\.[0-9]+\.[0-9]+)$ ]]; then
  echo "expected a stable release tag like v1.2.3, got: ${release_tag}" >&2
  exit 1
fi

target_version="${BASH_REMATCH[1]}"
here="$(dirname "${BASH_SOURCE[0]}")"

python3 - "${target_version}" <<'PY'
from __future__ import annotations

import re
import sys
from pathlib import Path

version = sys.argv[1]
updates = (
    (
        Path("src/ansible_tools/__init__.py"),
        r'(?m)^__version__ = "[^"]+"$',
        f'__version__ = "{version}"',
        "the package's __version__",
    ),
    (
        Path("src/ansible_tools/avv.py"),
        r'(?m)^PROGRAM_VERSION = "[^"]+"$',
        f'PROGRAM_VERSION = "{version}"',
        "avv's PROGRAM_VERSION",
    ),
    (
        Path("src/ansible_tools/avs.py"),
        r'(?m)^PROGRAM_VERSION = "[^"]+"$',
        f'PROGRAM_VERSION = "{version}"',
        "avs's PROGRAM_VERSION",
    ),
)

for path, pattern, replacement, label in updates:
    text = path.read_text(encoding="utf-8")
    new_text, count = re.subn(pattern, replacement, text, count=1)
    if count != 1:
        raise SystemExit(f"could not update {label}")
    path.write_text(new_text, encoding="utf-8")
PY

bash "${here}/check-version-consistency.sh" "${release_tag}"
