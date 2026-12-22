import os
import pty
import select
import signal
import sys
import time

from support import AnsibleVaultTest

TYPED = "typed-throwaway-value"
PROMPTS = (b"(not shown): ", b"to confirm: ")


class PromptTest(AnsibleVaultTest):
    def type_into_avs(self, *answers: str) -> tuple[int, str]:
        """Run avs on a terminal of its own, answer its prompts in turn, and return its exit
        code and everything the terminal showed."""
        args = [sys.executable, "-m", "ansible_tools.avs"]
        args += ["--vault-password-file", str(self.password), "vars.yml", "app_secret"]
        pid, fd = pty.fork()
        if pid == 0:
            try:
                os.chdir(self.dir)
                os.execve(sys.executable, args, self.env)
            finally:
                os._exit(127)
        shown, answered = b"", 0
        deadline = time.monotonic() + 60
        while True:
            ready, _, _ = select.select([fd], [], [], max(0.0, deadline - time.monotonic()))
            if not ready:
                os.kill(pid, signal.SIGKILL)
                self.fail(f"avs stopped responding; it showed {shown!r}")
            try:
                chunk = os.read(fd, 1024)
            except OSError:
                break
            if not chunk:
                break
            shown += chunk
            if answered < min(len(answers), sum(shown.count(p) for p in PROMPTS)):
                os.write(fd, answers[answered].encode() + b"\n")
                answered += 1
        _, status = os.waitpid(pid, 0)
        os.close(fd)
        return os.waitstatus_to_exitcode(status), shown.decode()

    def test_asks_twice_without_echo(self) -> None:
        self.write("vars.yml", "app_user: deploy\n")
        code, shown = self.type_into_avs(TYPED, TYPED)
        self.assertEqual(code, 0, shown)
        self.assertIn("app_secret added in vars.yml", shown)
        self.assertNotIn(TYPED, shown)
        result = self.run_tool("avv", "vars.yml")
        self.assertIn(f"app_secret: {TYPED}\n", result.stdout)

    def test_a_mismatch_changes_nothing(self) -> None:
        self.write("vars.yml", "app_user: deploy\n")
        code, shown = self.type_into_avs(TYPED, TYPED + "x")
        self.assertEqual(code, 1, shown)
        self.assertIn("didn't match", shown)
        self.assertEqual((self.dir / "vars.yml").read_text(), "app_user: deploy\n")
