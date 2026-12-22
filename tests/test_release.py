import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from support import TempDirTest

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "scripts" / "release"
VERSION_FILES = (
    "src/ansible_tools/__init__.py",
    "src/ansible_tools/avv.py",
    "src/ansible_tools/avs.py",
)
# The fixture's version files always say this, whatever the repository's say now.
VERSION = "1.0.0"
VERSION_LINE = re.compile(r'^(__version__|PROGRAM_VERSION) = "[^"]*"$', re.MULTILINE)
PERSON = "person@example.invalid"
DEPENDABOT = "49699333+dependabot[bot]@users.noreply.github.com"

# Answers GitHub's commits API as it would for a commit it signed as web-flow when the commit is
# listed in $SIGNED, and for one it didn't otherwise.
FAKE_GH = """#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" != api || "$2" != repos/*/commits/* || "$3" != --jq ]]; then
  echo "unexpected gh call: $*" >&2
  exit 1
fi
if grep -qx "${2##*/}" "${SIGNED}"; then
  answer='{"commit": {"verification": {"verified": true},
    "committer": {"email": "noreply@github.com"}}, "committer": {"login": "web-flow"}}'
else
  answer='{"commit": {"verification": {"verified": false},
    "committer": {"email": "a@example.invalid"}}, "committer": null}'
fi
jq -r "$4" <<<"${answer}"
"""


class ReleaseRepoTest(TempDirTest):
    """A throwaway repository holding the package's version files, with none of the machine's git
    configuration, so nothing is signed or pushed."""

    def setUp(self) -> None:
        super().setUp()
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for name in VERSION_FILES:
            (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
            self.set_version(name, VERSION, (ROOT / name).read_text(encoding="utf-8"))
        self.git("init", "-q", "-b", "main")
        self.git("add", ".")
        self.commit("feat: add avv and avs")

    def set_version(self, name: str, version: str, text: str) -> None:
        text, count = VERSION_LINE.subn(rf'\1 = "{version}"', text, count=1)
        self.assertEqual(count, 1, name)
        (self.dir / name).write_text(text, encoding="utf-8")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=self.dir, env=self.env, capture_output=True, text=True, check=True
        ).stdout.strip()

    def commit(self, message: str, email: str = PERSON) -> str:
        identity = ["-c", f"user.email={email}", "-c", "user.name=Someone"]
        self.git(*identity, "commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def script(self, name: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(RELEASE / name), *args],
            cwd=self.dir,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )

    def outputs(self, name: str, *args: str) -> dict[str, str]:
        result = self.script(name, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return dict(line.split("=", 1) for line in result.stdout.splitlines())


class NextReleaseTest(ReleaseRepoTest):
    def test_the_first_release_is_the_version_the_package_says(self) -> None:
        for tags in ([], [f"v{VERSION}-rc.1"]):
            with self.subTest(tags=tags):
                for tag in tags:
                    self.git("tag", tag)
                release = self.outputs("next-release.sh")
                self.assertEqual(
                    (release["release_required"], release["next_tag"], release["bump"]),
                    ("true", f"v{VERSION}", "bootstrap"),
                )

    def test_commit_types_decide_the_next_release(self) -> None:
        self.git("tag", "v1.0.0")
        cases = (
            (["docs: x", "ci: x", "chore: x", "test: x", "refactor: x"], ""),
            (["fix: x"], "v1.0.1"),
            (["deps: bump ruamel-yaml from 0.19.1 to 0.19.2"], "v1.0.1"),
            (["build: x"], "v1.0.1"),
            (["fix: x", "feat: y", "docs: z"], "v1.1.0"),
            (["fix: x", "feat!: y"], "v2.0.0"),
            (["fix: x\n\nBREAKING CHANGE: y"], "v2.0.0"),
        )
        for messages, expected in cases:
            with self.subTest(messages=messages):
                self.git("checkout", "-q", "-B", "case", "v1.0.0")
                for message in messages:
                    self.commit(message)
                release = self.outputs("next-release.sh")
                self.assertEqual(release["release_required"], "true" if expected else "false")
                self.assertEqual(
                    (release["previous_tag"], release["next_tag"]), ("v1.0.0", expected)
                )

    def test_a_released_head_needs_no_release(self) -> None:
        self.git("tag", "v1.0.0")
        release = self.outputs("next-release.sh")
        self.assertEqual((release["release_required"], release["commit_count"]), ("false", "0"))


class VersionMetadataTest(ReleaseRepoTest):
    def versions(self) -> list[str]:
        return [
            line.split('"')[1]
            for name in VERSION_FILES
            for line in (self.dir / name).read_text(encoding="utf-8").splitlines()
            if line.startswith(("__version__ = ", "PROGRAM_VERSION = "))
        ]

    def test_the_metadata_update_sets_all_three_versions(self) -> None:
        result = self.script("update-release-metadata.sh", "v1.2.0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.versions(), ["1.2.0", "1.2.0", "1.2.0"])
        self.assertEqual(self.git("diff", "--name-only").splitlines(), sorted(VERSION_FILES))

    def test_the_check_refuses_any_version_out_of_step(self) -> None:
        self.assertEqual(
            self.script("check-version-consistency.sh", f"v{VERSION}-rc.2").returncode, 0
        )
        self.assertNotEqual(self.script("check-version-consistency.sh", "v1.0.1").returncode, 0)
        for name in VERSION_FILES:
            with self.subTest(name=name):
                text = (self.dir / name).read_text(encoding="utf-8")
                self.set_version(name, "1.0.1", text)
                self.assertNotEqual(self.script("check-version-consistency.sh").returncode, 0)
                self.set_version(name, VERSION, text)


@unittest.skipUnless(shutil.which("jq"), "no jq")
class AutomatedOnlyTest(ReleaseRepoTest):
    def setUp(self) -> None:
        super().setUp()
        (self.dir / "bin").mkdir()
        gh = self.write("bin/gh", FAKE_GH)
        gh.chmod(0o755)
        self.signed = self.write("signed", "")
        self.env |= {
            "PATH": f"{gh.parent}{os.pathsep}{self.env['PATH']}",
            "SIGNED": str(self.signed),
            "GH_REPO": "owner/ansible-tools",
        }
        self.git("tag", "v1.0.0")

    def sign(self, commit: str) -> None:
        with self.signed.open("a", encoding="utf-8") as handle:
            handle.write(f"{commit}\n")

    def test_bot_updates_github_signed_release_by_themselves(self) -> None:
        self.sign(self.commit("deps: bump ruamel-yaml from 0.19.1 to 0.19.2", DEPENDABOT))
        self.commit("docs: say what a release contains")
        self.assertEqual(
            self.outputs("automated-only.sh", "v1.0.0"),
            {"automated_only": "true", "human_commits": "0"},
        )
        self.commit("fix: keep the key's line")
        self.assertEqual(
            self.outputs("automated-only.sh", "v1.0.0"),
            {"automated_only": "false", "human_commits": "1"},
        )

    def test_a_bot_email_on_a_commit_github_did_not_sign_is_a_person(self) -> None:
        forged = self.commit("deps: bump ruamel-yaml from 0.19.1 to 0.19.2", DEPENDABOT)
        self.assertEqual(
            self.outputs("automated-only.sh", "v1.0.0"),
            {"automated_only": "false", "human_commits": "1"},
        )
        self.assertEqual(self.script("automated-only.sh", "--commit", forged).returncode, 1)
        self.sign(forged)
        self.assertEqual(self.script("automated-only.sh", "--commit", forged).returncode, 0)


if __name__ == "__main__":
    unittest.main()
