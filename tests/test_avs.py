import os

from support import AnsibleVaultTest

# Several lines with a trailing newline, the shape of a PEM key, and two identical first
# lines, which an ansible-vault with no password source would take as its password.
SECRET = "same line\nsame line\nthe rest of a throwaway secret\n"
VARS = "# Settings\napp_user: deploy\napp_password: old\n\n# Lists\nhosts:\n- one\n- two\nlast: 1\n"
NESTED = (
    "app:\n"
    "  user: deploy\n"
    "  db:\n"
    "    password: old\n"
    "    hosts:\n"
    "    - one\n"
    "  # Kept by hand\n"
    "  note: hi\n"
    "other:\n"
    "  password: keep\n"
)


class AvsTest(AnsibleVaultTest):
    def set(self, name: str, key: str, value: str = SECRET, **kwargs):
        self.write("value.txt", value)
        return self.run_tool("avs", "--from-file", "value.txt", name, key, **kwargs)

    def assert_only_key_changed(self, before: str, after: str, key: str, old: str) -> None:
        start = before.index(f"{key}:")
        self.assertTrue(after.startswith(before[:start]))
        self.assertTrue(after.endswith(before[start + len(old) :]))

    def test_replaces_a_key_in_place_and_reads_back(self) -> None:
        self.write("vars.yml", VARS)
        result = self.set("vars.yml", "app_password")
        self.assertEqual(
            (result.returncode, result.stdout), (0, "app_password replaced in vars.yml\n")
        )
        after = (self.dir / "vars.yml").read_text()
        self.assertNotIn("throwaway", after)
        self.assert_only_key_changed(VARS, after, "app_password", "app_password: old\n")
        shown = self.run_tool("avv", "vars.yml").stdout
        self.assertIn(
            'app_password: "same line\\nsame line\\nthe rest of a throwaway secret\\n"\n', shown
        )

    def test_replaces_a_sequence_that_starts_at_column_zero(self) -> None:
        self.write("vars.yml", VARS)
        result = self.set("vars.yml", "hosts", "throwaway")
        self.assertEqual(result.returncode, 0, result.stderr)
        after = (self.dir / "vars.yml").read_text()
        self.assert_only_key_changed(VARS, after, "hosts", "hosts:\n- one\n- two\n")

    def test_adds_a_new_key_at_the_end(self) -> None:
        self.write("vars.yml", VARS)
        result = self.set("vars.yml", "new_key", "throwaway")
        self.assertEqual(result.stdout, "new_key added in vars.yml\n")
        after = (self.dir / "vars.yml").read_text()
        self.assertTrue(after.startswith(VARS + "new_key: !vault |\n"))

    def test_keeps_a_symlink_and_crlf_line_endings(self) -> None:
        self.write("real.yml", VARS.replace("\n", "\r\n"))
        os.symlink("real.yml", self.dir / "link.yml")
        result = self.set("link.yml", "app_password", "throwaway")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.dir / "link.yml").is_symlink())
        after = (self.dir / "real.yml").read_bytes()
        self.assertEqual(after.count(b"\n"), after.count(b"\r\n"))
        self.assertIn(b"app_password: !vault |\r\n", after)

    def test_checks_the_file_before_asking_for_the_value(self) -> None:
        for text in ("a: [\n", "app_password: 1\napp_password: 2\n"):
            self.write("vars.yml", text)
            result = self.run_tool("avs", "vars.yml", "app_password")
            self.assertNotIn("no terminal", result.stderr)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((self.dir / "vars.yml").read_text(), text)

    def test_refuses_with_no_password_and_no_terminal(self) -> None:
        self.write("vars.yml", VARS)
        result = self.set("vars.yml", "app_password", password=False, start_new_session=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("no terminal to ask on", result.stderr)
        self.assertNotIn("same line", result.stdout + result.stderr)
        self.assertEqual((self.dir / "vars.yml").read_text(), VARS)

    def test_replaces_a_nested_key_in_place(self) -> None:
        self.write("vars.yml", NESTED)
        result = self.set("vars.yml", "app.db.password")
        self.assertEqual(
            (result.returncode, result.stdout), (0, "app.db.password replaced in vars.yml\n")
        )
        after = (self.dir / "vars.yml").read_text()
        head, tail = NESTED.split("    password: old\n")
        self.assertTrue(after.startswith(head + "    password: !vault |\n"))
        self.assertTrue(after.endswith(tail))
        shown = self.run_tool("avv", "vars.yml").stdout
        self.assertIn(
            '    password: "same line\\nsame line\\nthe rest of a throwaway secret\\n"\n', shown
        )
        self.assertIn("  password: keep\n", shown)

    def test_replaces_a_nested_sequence_at_its_keys_indent(self) -> None:
        self.write("vars.yml", NESTED)
        result = self.set("vars.yml", "app.db.hosts", "throwaway")
        self.assertEqual(result.returncode, 0, result.stderr)
        after = (self.dir / "vars.yml").read_text()
        head, tail = NESTED.split("    hosts:\n    - one\n")
        self.assertTrue(after.startswith(head + "    hosts: !vault |\n"))
        self.assertTrue(after.endswith(tail))

    def test_adds_after_the_siblings_and_makes_missing_parents(self) -> None:
        self.write("vars.yml", NESTED)
        for key in ("app.db.port", "app.cache.token", "new.deep.key"):
            result = self.set("vars.yml", key, "throwaway")
            self.assertEqual(
                (result.returncode, result.stdout), (0, f"{key} added in vars.yml\n"), result.stderr
            )
        after = (self.dir / "vars.yml").read_text()
        self.assertIn("    - one\n    port: !vault |\n", after)
        self.assertIn("  note: hi\n  cache:\n    token: !vault |\n", after)
        self.assertIn("\nnew:\n  deep:\n    key: !vault |\n", after)
        shown = self.run_tool("avv", "vars.yml")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(shown.stdout.count("throwaway"), 3)

    def test_refuses_a_path_it_cannot_follow(self) -> None:
        cases = (
            ("app: 1\n", "app.password"),
            ("app:\n- one\n", "app.password"),
            ("app: {password: old}\n", "app.password"),
            ("app:\n  password: 1\n  password: 2\n", "app.password"),
            ("app:\n  password: old\n", "app..password"),
        )
        for text, key in cases:
            with self.subTest(key=key, text=text):
                self.write("vars.yml", text)
                result = self.set("vars.yml", key)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("same line", result.stdout + result.stderr)
                self.assertEqual((self.dir / "vars.yml").read_text(), text)
