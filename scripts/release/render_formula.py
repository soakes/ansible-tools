#!/usr/bin/env python3
"""Print the Homebrew formula for a release of ansible-tools.

Usage: python3 scripts/release/render_formula.py <tarball url> <tarball sha256>

Each runtime dependency in pyproject.toml becomes a resource pinned to the version its
lower bound names, with that release's sdist and sha256 from PyPI, so the formula's pins
move only when pyproject.toml does.
"""

import json
import re
import sys
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REQUIREMENT = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*>=\s*([0-9][^,;\s]*)")
SHA256 = re.compile(r"[0-9a-f]{64}")
USER_AGENT = "ansible-tools-release"

FORMULA = """\
class AnsibleTools < Formula
  include Language::Python::Virtualenv

  desc "View and set inline !vault values in Ansible YAML files"
  homepage "https://github.com/soakes/ansible-tools"
  url "{url}"
  sha256 "{sha256}"
  license "MIT"

  depends_on "ansible"
  depends_on "python@3.15"
{resources}
  def install
    virtualenv_install_with_resources
  end

  test do
    assert_match "avv #{{version}}", shell_output("#{{bin}}/avv --version")
    (testpath/"vault-password").write "a throwaway password\\n"
    (testpath/"value").write "not a real secret"
    (testpath/"vars.yml").write "app_user: deploy\\n"
    vault = ["--vault-password-file", testpath/"vault-password"]
    system bin/"avs", *vault, "--from-file", testpath/"value", testpath/"vars.yml", "app_password"
    assert_match "app_password: !vault |", (testpath/"vars.yml").read
    assert_match "app_password: not a real secret",
                 shell_output("#{{bin}}/avv #{{vault.join(" ")}} #{{testpath}}/vars.yml")
  end
end
"""

RESOURCE = """
  resource "{name}" do
    url "{url}"
    sha256 "{sha256}"
  end
"""


def fail(message: str) -> None:
    print(f"render_formula: {message}", file=sys.stderr)
    sys.exit(1)


def pypi_sdist(name: str, version: str) -> tuple[str, str]:
    request = urllib.request.Request(
        f"https://pypi.org/pypi/{name}/{version}/json", headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        release = json.load(response)
    needs = [dep for dep in release["info"].get("requires_dist") or [] if "extra ==" not in dep]
    if needs:
        fail(f"{name} {version} needs {', '.join(needs)}; add them as resources by hand")
    for file in release["urls"]:
        if file["packagetype"] == "sdist":
            return file["url"], file["digests"]["sha256"]
    return fail(f"{name} {version} has no sdist on PyPI")


def resources() -> str:
    with open(ROOT / "pyproject.toml", "rb") as handle:
        dependencies = tomllib.load(handle)["project"]["dependencies"]
    blocks = []
    for dependency in dependencies:
        match = REQUIREMENT.fullmatch(dependency.strip())
        if not match:
            fail(f"can't pin {dependency!r}; write runtime dependencies as name>=version")
        url, sha256 = pypi_sdist(*match.groups())
        blocks.append(RESOURCE.format(name=match[1], url=url, sha256=sha256))
    return "".join(blocks)


def main() -> None:
    if len(sys.argv) != 3:
        fail("usage: render_formula.py <tarball url> <tarball sha256>")
    url, sha256 = sys.argv[1:]
    if not url.startswith(("https://", "file://")):
        fail(f"not an https or file URL: {url}")
    if not SHA256.fullmatch(sha256):
        fail(f"not a sha256: {sha256}")
    print(FORMULA.format(url=url, sha256=sha256, resources=resources()), end="")


if __name__ == "__main__":
    main()
