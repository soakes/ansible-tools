from support import AnsibleVaultTest

LONG = "k" * 1500


class AvvTest(AnsibleVaultTest):
    def test_prints_each_value_whole_on_its_key_line(self) -> None:
        self.write(
            "vars.yml",
            "app_user: deploy\n"
            + self.encrypt("long_token", LONG)
            + "template: !unsafe '{{ not_expanded }}'\n",
        )
        result = self.run_tool("avv", "vars.yml")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            f"app_user: deploy\nlong_token: {LONG}\ntemplate: '{{{{ not_expanded }}}}'\n",
        )

    def test_a_duplicate_key_never_shows_a_value(self) -> None:
        self.write(
            "vars.yml",
            self.encrypt("db_password", "first-throwaway")
            + self.encrypt("db_password", "second-throwaway"),
        )
        result = self.run_tool("avv", "vars.yml")
        self.assertEqual(result.returncode, 3)
        self.assertNotIn("throwaway", result.stdout + result.stderr)

    def test_a_wrong_password_fails_with_no_output(self) -> None:
        self.write("vars.yml", self.encrypt("db_password", "throwaway"))
        self.password.write_text("not the password\n")
        result = self.run_tool("avv", "vars.yml")
        self.assertEqual((result.returncode, result.stdout), (3, ""))
        self.assertIn("failed to decrypt !vault value", result.stderr)

    def test_refuses_with_no_password_and_no_terminal(self) -> None:
        self.write("vars.yml", self.encrypt("db_password", "throwaway"))
        result = self.run_tool("avv", "vars.yml", password=False, start_new_session=True)
        self.assertEqual((result.returncode, result.stdout), (3, ""))
        self.assertIn("no terminal to ask on", result.stderr)
