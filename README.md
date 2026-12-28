<p align="center">
  <img src="assets/ansible-tools-readme-hero.svg" width="960" alt="ansible-tools - read every secret, change one in place. avv prints a vars file with each !vault value decrypted, and avs sets one without an editor.">
</p>

<p align="center">
  <a href="https://github.com/soakes/homebrew-tap"><img src="https://img.shields.io/badge/Homebrew-tap-FBB040?style=flat-square&logo=homebrew&logoColor=black" alt="Homebrew tap"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-2EA043?style=flat-square" alt="License"></a>
</p>

---

ansible-tools is a pair of commands for YAML files that keep their secrets as inline
`!vault` values, the way `ansible-vault encrypt_string` writes them. `avv` prints a file
with every one of those values decrypted, so you can read it or grep it for the one you
need. `avs` sets a single key to a new vaulted value without opening an editor: it asks
for the value twice without showing it, encrypts it, and puts it back where the old one
was, leaving every other line of the file as it was.

Both commands run `ansible-vault` for the encryption, so they use the same vault password
as the rest of your Ansible work, whether that comes from `ansible.cfg`, an environment
variable or the options below. A value never goes on a command line or into a temporary
file; `ansible-vault` reads it on its standard input.

**Quick links:** [Install](#install) · [Try it](#try-it) · [avv](#avv) · [avs](#avs) · [Vault passwords](#vault-passwords) · [Exit codes](#exit-codes)

## Install

```bash
brew install soakes/tap/ansible-tools
```

> Recent Homebrew won't install from a third-party tap until you trust it. If the install is refused, run `brew trust soakes/tap` once and try again.

Homebrew installs Ansible with it if you don't have it yet. Anywhere else, install it
with `uv` or `pipx`, and make sure `ansible-vault` is on your `PATH`:

```bash
uv tool install git+https://github.com/soakes/ansible-tools
```

Each [release](https://github.com/soakes/ansible-tools/releases) has the sdist and the
wheel, with their SHA-256 sums in `sha256sums.txt`, if you'd rather install a particular
version from its wheel.

## Try it

This makes a throwaway vault password and vars file, sets a vaulted key in it, and reads
it back:

```bash
printf 'a throwaway password\n' > vault-password
printf 'app_user: deploy\n' > vars.yml
printf 'not a real secret' > secret.txt
avs --vault-password-file vault-password --from-file secret.txt vars.yml app_password
cat vars.yml
avv --vault-password-file vault-password vars.yml
```

```text
app_password added in vars.yml
app_user: deploy
app_password: !vault |
          $ANSIBLE_VAULT;1.1;AES256
          32393936643061643964343132333138663464326166613431353961323031333438393532373338
          6133663665643030336562363031623939386639613766300a663064306233653262306136633433
          37646362633330666664323366383261623366663065383962356463643534623062646232373666
          3234333037353161380a363763323732386561323836326333663135386431363339336131383532
          66393336306264376461393033363861383834633934376362393339633332313632
app_user: deploy
app_password: not a real secret
```

In a repository whose `ansible.cfg` sets `vault_password_file`, you don't need the
option: `avs vars.yml app_password` asks for the value, and `avv vars.yml` shows it.

## avv

```text
avv [--vault-password-file FILE] [--vault-id ID]... [FILE]
```

`avv` reads `FILE`, or standard input when it's `-` or missing, and prints it as YAML
with each `!vault` value replaced by its plaintext. `!vault-encrypted` values are
decrypted too, and `!unsafe` values are shown as plain values. The output is the file's
data rather than its text, so comments and blank lines don't appear in it. Every value
stays on its key's line, however long it is, and one that spans several lines, such as a
private key, is printed as a quoted string with `\n` between them. That keeps grep useful:

```bash
avv group_vars/all/secrets.yml | grep db_password
```

Since the output holds your secrets in the clear, grep for what you need rather than
printing the whole file where someone else can see it.

## avs

```text
avs [--vault-password-file FILE] [--vault-id ID]... [--from-file FILE] FILE KEY
```

`avs` sets `KEY` in `FILE` to an inline `!vault` value. `KEY` is a top-level name such as
`app_db_password`, or a dotted path such as `app.db.password` for a key inside nested
mappings; each part is letters, digits and underscores. Without `--from-file`, it asks for
the value twice and doesn't echo what you type; leading and trailing spaces are dropped,
so a pasted newline doesn't end up in the secret. With
`--from-file`, the value is that file's contents exactly, including any trailing newline,
which suits keys and certificates.

If `KEY` is already in the file, its lines are replaced where they are: the key's own
line and every line indented further after it, along with any sequence items at the
key's own indent that belong to it. Comments and blank lines just before the next key stay where they
are. Otherwise the key is added at the end of its parent's mapping, indented like the keys
beside it, with any parent mappings it needs, or at the end of the file for a new
top-level key.

Before writing anything, `avs` checks that every other key in the file still parses to
the same value, and that the new value decrypts back to the one you gave it. It writes the
change in one step, keeps the file's permissions and line endings, and follows a symlink
to the file it points at.

`avs` checks the file before it asks for the value, and won't change one that isn't a
YAML mapping or has a duplicate key, or where the path runs through a value that isn't a
mapping or a mapping written on one line, such as `app: {user: deploy}`. Nothing is
changed when it refuses.

## Vault passwords

Both commands hand their vault options straight to `ansible-vault`:

| Option | What it does |
|---|---|
| `--vault-password-file FILE` | Read the vault password from `FILE`. |
| `--vault-id ID` | Use a vault identity, such as `prod@~/.vault-prod`. Repeat it for more than one. |

With none of them, `ansible-vault` falls back to `ANSIBLE_VAULT_PASSWORD_FILE`, then to
`vault_password_file` or `vault_identity_list` in the `ansible.cfg` it finds, which is
usually the one in the current directory. If none of those is set, it asks for the
password at your terminal every time it runs, and `avv` runs it once for each value.
Without a terminal to ask on, both commands stop with an error instead, because
`ansible-vault` would take the password from the value or ciphertext it was handed.

## Exit codes

| Code | Meaning |
|---:|---|
| `0` | Success |
| `1` | `avs` refused the change, or `ansible-vault` failed while it ran |
| `2` | A command line that doesn't parse, or a file that isn't there |
| `3` | The input isn't valid YAML or UTF-8 text, or `avv` couldn't decrypt a value |
| `4` | Any other error reading or writing a file |
| `130` | Interrupted with Ctrl-C |

## Development

You need Python 3.12 or newer. Create a virtual environment and install the package with
its development tools, which include `ansible-core` for the tests:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -e '.[dev]'
```

Then run these before you open a pull request:

```bash
make fmt-check
make lint
make test
make smoke
```

`make fmt` formats the code with black. The tests run the real `ansible-vault` with a
throwaway password and ignore your own Ansible configuration, so they never touch a real
vault. One of them drives `avs` through a pseudo-terminal to check that typed values
aren't echoed.

Issues and pull requests are welcome.

## License

Copyright © 2026 [Simon Oakes](https://github.com/soakes). Released under the
[MIT License](LICENSE).

ansible-tools is an independent project and isn't affiliated with or endorsed by Red Hat
or the Ansible project.
