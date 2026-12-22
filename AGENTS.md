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
- `make version-check` checks that the three version strings agree. After editing the
  release scripts, run `bash -n scripts/release/*.sh` and shellcheck on them.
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
- `tests/test_release.py` tests the release scripts' version arithmetic, the metadata
  update and the bot check in a throwaway repository with none of the machine's git
  configuration, with a stand-in for `gh`.

## Release & Workflow Rules

- Stable tags are `v<major>.<minor>.<patch>` and release candidates
  `v<major>.<minor>.<patch>-rc.<n>`. The three version strings, `__version__` and each
  script's `PROGRAM_VERSION`, hold the stable version, so a candidate and the release it
  becomes are the same commit. `make version-check` (`check-version-consistency.sh`)
  checks that they agree and, given a tag, that they match it.
- `feat:` bumps the minor version; `fix:`, `perf:`, `revert:`, `build:`, `deps:`,
  `packaging:` and `release:` bump the patch; a `!` after the type or a `BREAKING CHANGE:`
  footer bumps the major. `docs:`, `ci:`, `chore:`, `test:` and `refactor:` don't cut a
  release, so pick the type for its release effect. `scripts/release/next-release.sh`
  decides, and `.github/release-drafter.yml` labels and drafts by the same rules, so change
  them together. With no stable tag yet, the first release is the version the files
  already say.
- Build and Validate runs on pull requests and pushes to `main`: formatting, lint, the
  version check, the tests, the smoke test and a build on Python 3.12, then the tests and
  smoke test on each Python from 3.12 to 3.15. It fails if `ansible-vault` isn't
  installed, because the tests that need it would skip and pass.
- Automated Release Candidate runs when Build and Validate passes on a push to `main`. If
  the version strings don't say the next release, it commits them
  (`update-release-metadata.sh`) and stops; validation of that commit starts it again,
  and then it tags `vX.Y.Z-rc.N`. Release Assets publishes each tag as a GitHub release
  with the sdist, the wheel and `sha256sums.txt`, a candidate as a prerelease.
- Once the candidate is published, the same run asks `automated-only.sh` whether every
  release-bearing commit since the last stable tag came from Dependabot, Renovate,
  `github-actions[bot]` or `soakes-automation[bot]`. A commit counts only when GitHub
  signed it as well as named it: its author email is one the script lists, GitHub's
  commits API reports it verified, and GitHub's `web-flow` committed it, as on a squash
  merge. The step needs `GH_TOKEN`, and a commit it gets no answer about counts as a
  person's. If every commit counts, the run tags the same commit stable and waits for
  Release Assets and Publish Homebrew Formula. Otherwise the candidate waits for Promote
  Release Candidate, run by hand with its tag, which is also how to finish a run that
  failed before the stable tag was pushed.
- Publish Homebrew Formula runs on stable tags. It renders `Formula/ansible-tools.rb`
  with `render_formula.py` from the release's sdist and its checksum in `sha256sums.txt`,
  and commits it to soakes/homebrew-tap, overwriting the tap's copy, so change the formula
  in `render_formula.py`. The sdist isn't byte-reproducible: if Release Assets is ever
  run again for a stable tag, run Publish Homebrew Formula for it afterwards, or the
  formula's checksum won't match the release.
- Workflows commit, tag, merge and write to the tap as the soakes-automation GitHub App
  (client ID `Iv23liVA7zbAFiS2iLc2`). Each job mints a token just before it needs one with
  `actions/create-github-app-token`, from `SOAKES_AUTOMATION_PRIVATE_KEY` in the `release`
  Environment, which admits only `main` and `v*` tags, and first checks that the key isn't
  empty. A commit or tag made with `GITHUB_TOKEN` starts no workflows, so metadata commits
  and stable tags fail without the App. The App needs Contents and Workflows write here
  and on the tap, and Pull requests write for the merge sweep. What it makes is authored
  `soakes-automation[bot] <372383869+soakes-automation[bot]@users.noreply.github.com>`;
  `automated-only.sh` trusts that email, so nobody uses the App's key by hand.
- The metadata commit to `main` and the formula commit to the tap go through GitHub's
  `createCommitOnBranch` (`github-commit.sh`), so GitHub signs them. Publish Homebrew
  Formula takes the script from the workflow's own commit and runs it in its clone of the
  tap with `GH_REPO` set to it. Never `git push` a commit to `main` or the tap from a
  workflow.
- Dependabot updates GitHub Actions as `ci:`, which doesn't release, and pip as `deps:`,
  which does. Its pip updates use `versioning-strategy: increase`, so each new release of
  a runtime dependency raises its lower bound in `pyproject.toml` and, with it, the
  formula's pin.
- Automation Auto Merge approves and squash-merges Dependabot's and GitHub Actions' pull
  requests once Build and Validate has passed for the current head, and only when
  `automated-pr.sh` finds every commit on the branch is a bot's that GitHub signed, since
  a squash would make a person's commit there the bot's. Anything else it leaves for a
  person. A problem that needs one goes in the issue "The merge sweep needs attention"
  (`automated-pr-issue.sh`), which closes itself once every pull request it names has
  merged, been closed or gone through a run cleanly. The weekly run (Sundays at 02:00
  UTC) and manual dispatches also merge `main` into Dependabot pull requests that fell
  behind it (`refresh-stale.sh`, `refresh-from-main.sh`), marked `[dependabot skip]` so
  Dependabot keeps managing them.
- `automated-only.sh`, `automated-pr.sh`, `automated-pr-issue.sh`, `refresh-stale.sh`,
  `refresh-from-main.sh`, `github-commit.sh`, `previous-tag.sh` and
  `wait-for-tag-workflow-runs.sh` in `scripts/release/` are byte-identical to
  soakes/zquota's copies. Change every copy together.
- Pull requests are squash-merged only. Merge commits and rebase merges keep each
  commit's own author, which would let a commit naming Dependabot reach `main`.
- This is a public repository. Its workflows run only on GitHub-hosted runners, keep
  least-privilege permissions, and validate pull requests without publishing anything.
  Publishing stays limited to `v*` tags on commits already in `main`, which Release
  Assets and Publish Homebrew Formula check before they publish.

## Commit & PR Rules

- Do not create commits unless the user explicitly asks for a commit in the current
  turn.
- Use Conventional Commit subjects with a body that says what changed and why.
- No AI attribution anywhere: no `Co-Authored-By` trailers, session links or
  "generated with" footers.
- Keep changes focused by concern, and give a bug found along the way its own pull
  request.
