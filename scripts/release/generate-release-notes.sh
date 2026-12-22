#!/usr/bin/env bash
set -euo pipefail

previous_tag="${1:-}"
release_sha="${2:-HEAD}"
output="${3:-release-notes.md}"
release_ref="${4:-}"

if [ -z "${release_ref}" ]; then
  release_ref="$(git describe --tags --exact-match "${release_sha}" 2>/dev/null || git rev-parse --short "${release_sha}")"
fi

range="${release_sha}"
if [ -n "${previous_tag}" ]; then
  range="${previous_tag}..${release_sha}"
fi

mkdir -p "$(dirname "${output}")"
# A candidate is built from the version it will be released as, so its files carry that version.
package_version="${release_ref#v}"
package_version="${package_version%%-rc.*}"

{
  printf "## Included Changes\n\n"

  changes="$(git log --reverse --pretty=format:'- %s (%h)' "${range}" || true)"
  if [ -n "${changes}" ]; then
    printf "%s\n\n" "${changes}"
  else
    printf "No commit summary was available for this release.\n\n"
  fi

  printf "## Published Artifacts\n\n"
  printf -- "- Source distribution \`ansible_tools-%s.tar.gz\`\n" "${package_version}"
  printf -- "- Wheel \`ansible_tools-%s-py3-none-any.whl\`\n" "${package_version}"
  printf -- "- The Homebrew formula in soakes/homebrew-tap for stable releases\n"
  printf -- "- \`sha256sums.txt\`\n"
} > "${output}"
