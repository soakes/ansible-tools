import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BIN = Path(sys.executable).parent
PASSWORD = "throwaway-test-password\n"


class TempDirTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="ansible-tools-test-"))
        self.addCleanup(shutil.rmtree, self.dir)

    def write(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_bytes(text.encode())
        return path


@unittest.skipUnless(
    (BIN / "ansible-vault").exists() or shutil.which("ansible-vault"), "no ansible-vault"
)
class AnsibleVaultTest(TempDirTest):
    """Runs the commands as a person would, with a throwaway password and no Ansible
    configuration from the machine, whatever directory the tests start in."""

    def setUp(self) -> None:
        super().setUp()
        self.password = self.write("vault-password", PASSWORD)
        self.write("ansible.cfg", "")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("ANSIBLE_")}
        self.env["ANSIBLE_CONFIG"] = str(self.dir / "ansible.cfg")
        self.env["PATH"] = f"{BIN}{os.pathsep}{self.env.get('PATH', '')}"

    def run_tool(
        self, tool: str, *args: str, password: bool = True, **kwargs
    ) -> subprocess.CompletedProcess:
        options = ["--vault-password-file", str(self.password)] if password else []
        return subprocess.run(
            [sys.executable, "-m", f"ansible_tools.{tool}", *options, *args],
            cwd=self.dir,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
            **kwargs,
        )

    def encrypt(self, key: str, value: str) -> str:
        """The `key: !vault |` block ansible-vault writes for value."""
        return subprocess.run(
            ["ansible-vault", "encrypt_string", "--vault-password-file", str(self.password)]
            + ["--stdin-name", key],
            input=value,
            cwd=self.dir,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
