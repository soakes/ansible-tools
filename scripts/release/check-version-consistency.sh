#!/usr/bin/env bash
set -euo pipefail

release_ref="${1:-}"

extract_single() {
  local pattern="$1"
  local path="$2"
  local label="$3"
  local value=""

  value="$(sed -n "${pattern}" "${path}" | head -n1)"
  if [ -z "${value}" ]; then
    echo "could not parse ${label} from ${path}" >&2
    exit 1
  fi

  printf '%s\n' "${value}"
}

package_version="$(extract_single 's/^__version__ = "\([^"]*\)"$/\1/p' src/ansible_tools/__init__.py '__version__')"

for script in avv avs; do
  script_version="$(extract_single 's/^PROGRAM_VERSION = "\([^"]*\)"$/\1/p' "src/ansible_tools/${script}.py" 'PROGRAM_VERSION')"
  if [ "${script_version}" != "${package_version}" ]; then
    echo "version mismatch: src/ansible_tools/__init__.py has ${package_version}, src/ansible_tools/${script}.py has ${script_version}" >&2
    exit 1
  fi
done

if [ -z "${release_ref}" ]; then
  release_ref="$(
    git tag --points-at HEAD --list 'v*' \
      | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+(-rc\.[0-9]+)?$' \
      | head -n1 || true
  )"
fi

if [ -n "${release_ref}" ]; then
  if [[ ! "${release_ref}" =~ ^v([0-9]+\.[0-9]+\.[0-9]+)(-rc\.[0-9]+)?$ ]]; then
    echo "unsupported release tag format: ${release_ref}" >&2
    exit 1
  fi

  expected_version="${BASH_REMATCH[1]}"
  if [ "${package_version}" != "${expected_version}" ]; then
    echo "version mismatch: ${release_ref} expects ${expected_version}, project has ${package_version}" >&2
    exit 1
  fi
fi

printf 'version consistency OK: %s\n' "${package_version}"
