# Repository Guidelines

## Project Structure & Ownership

- ansible-tools is one Python package, `src/ansible_tools/`, with one console script
  per command in `pyproject.toml`: `avv` (`avv.py`) and `avs` (`avs.py`). A new helper
  joins the same package, version and formula as another console script; it doesn't get
  a repository or formula of its own.
- `avv.py` and `avs.py` are Simon's own small standalone scripts, and staying simple is
  the point of them. Fix a bug where it is, in the script's existing style. Don't
  restructure them, split them into modules or share code between them.
- The package version is `__version__` in `src/ansible_tools/__init__.py`, which
  `pyproject.toml` reads. Each script's `--version` prints its own `PROGRAM_VERSION`.
- `scripts/release/render_formula.py <url> <sha256>` prints the Homebrew formula. Each
  runtime dependency becomes a resource pinned to the version its lower bound in
  `pyproject.toml` names, with that release's sdist from PyPI, so keep runtime
  dependencies as `name>=version` and raise the bound to move the pin. It refuses a
  dependency that has dependencies of its own, which have to be added as resources by
  hand. The formula depends on Homebrew's `ansible`, and on the `python@3.x` that
  formula uses: move `depends_on "python@3.15"` when Homebrew's `ansible` moves.
- This repository is Simon's own and public. Nothing in it names or links to any
  company, host or infrastructure: examples, tests and docs use made-up paths such as
  `group_vars/all/secrets.yml` and throwaway values.
- When options, output, refusals or exit codes change, update the README's matching
  section in the same change.

## Behaviour that must hold

- Simon uses both commands daily, so their options, output and messages are muscle
  memory, and `avv FILE | grep KEY` is how he reads one secret. Keep every value on its
  key's line in `avv`'s output, and treat a changed option or output format as a
  breaking change.
- A value or plaintext never goes on a command line, into a temporary file, or into an
  error message. `ansible-vault` gets it on stdin and gives it back on stdout.
- `avv` parses first and decrypts after (`VaultText`, then `decrypt_all`). A parser error
  quotes the values around it, and with decryption inside the parse it quoted plaintext.
- When `ansible-vault` has no terminal, it reads its password from stdin, which holds
  the value or ciphertext, and can even succeed. Both scripts treat getpass's "Password
  input may be echoed" line on stderr as a failure whatever the exit code; keep it.
- `avs` checks the whole file before it asks for the value, verifies that only the key
  changed and that the value decrypts back, and writes atomically through any symlink,
  keeping the mode and line endings. It refuses rather than guessing, and a refusal
  changes nothing.

## README Banner and Social Card

- `assets/ansible-tools-readme-hero.svg` and `assets/ansible-tools-social-card.png` come
  from `scripts/readme/build_readme_hero.py`. Change the generator, never the files, and
  rebuild with `make readme-hero`, which needs `uv` and Chrome or Chromium (set `CHROME`
  if it isn't found). After changing the headline's words, measure them again with
  `scripts/readme/measure_headline.py` and update `ADVANCE`.
- The fonts and fontTools are pinned, so a rebuild with unchanged copy leaves both files
  byte-identical. If they change anyway, something's wrong; don't commit them.
- GitHub has no API for social previews, so whenever the card changes, the owner uploads
  it by hand under Settings → General → Social preview. That step stays out of the README.

## Build, Lint, and Test Commands

- Set up: `python3 -m venv .venv`, `. .venv/bin/activate`,
  `python3 -m pip install -e '.[dev]'`. The dev extra brings `ansible-core`, so the
  tests use that `ansible-vault` rather than whatever is on the machine.
- `make fmt-check`, `make lint` (ruff, then pylint, which must stay at 10.00/10),
  `make test` and `make smoke`. `make fmt` runs black.
- In an interactive shell, an `avv` or `avs` alias or an older install on `PATH` can
  shadow the one you're testing, so run `.venv/bin/avv` or `python -m ansible_tools.avv`.
- Render the formula against a local build to check it:
  ```bash
  python3 -m build --sdist --outdir /tmp/ansible-tools-dist
  python3 scripts/release/render_formula.py "file:///tmp/ansible-tools-dist/ansible_tools-<version>.tar.gz" "$(shasum -a 256 /tmp/ansible-tools-dist/ansible_tools-<version>.tar.gz | cut -c1-64)"
  ```

## Testing Expectations

- Tests use stdlib `unittest`. `tests/support.py` has `AnsibleVaultTest`, which runs the
  commands as subprocesses against the real
  `ansible-vault` with a throwaway password, an empty `ANSIBLE_CONFIG` and no
  `ANSIBLE_*` variables from the environment. Any test that runs `ansible-vault` goes
  through it, so a test started inside a real Ansible checkout can never use that
  checkout's vault password.
- Never run `avv` against a real file with secrets, and never print a secret, in a test
  or anywhere else.
- Test what would be silent or costly if it broke: how `avs` finds and replaces a key's
  lines, its refusals, the round trip through `ansible-vault`, that a prompt doesn't
  echo (`tests/test_prompt.py`, on a pseudo-terminal), and that no error carries a
  secret. Help text and wording don't get tests.

## Release & Workflow Rules

- The release pipeline isn't wired yet, and Actions is off until it is. It follows
  soakes/zquota's: the soakes-automation GitHub App's token from the `release`
  Environment, workflow commits and tags as
  `soakes-automation[bot] <372383869+soakes-automation[bot]@users.noreply.github.com>`,
  soakes' copy of `automated-only.sh`, and stable releases publishing
  `Formula/ansible-tools.rb` into soakes/homebrew-tap with `render_formula.py`. Nobody
  commits or tags as the App by hand.
- The pipeline's `dependabot.yml` should give pip updates `versioning-strategy: increase`,
  so each new release of a runtime dependency raises its lower bound in `pyproject.toml`
  and, with it, the formula's pin. Until then, raise the bound by hand.
- `feat:`, `fix:`, `deps:` and `build:` commits will cut releases; `docs:`, `ci:`,
  `chore:` and `test:` won't. Pick the type for its release effect.
- Pull requests are squash-merged only.

## Commit & PR Rules

- Do not create commits unless the user explicitly asks for a commit in the current
  turn.
- Use Conventional Commit subjects with a body that says what changed and why.
- No AI attribution anywhere: no `Co-Authored-By` trailers, session links or
  "generated with" footers.
- Keep changes focused by concern, and give a bug found along the way its own pull
  request.
