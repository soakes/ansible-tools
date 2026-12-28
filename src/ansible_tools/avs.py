#!/usr/bin/env python3

"""ansible-inline-vault-set (avs).

Set one key in a YAML file to an inline ``!vault`` value, asking for it without echo. A dotted
path such as ``app.db.password`` sets a key inside nested mappings.
"""

import argparse
import copy
import getpass
import os
import re
import subprocess
import sys
import tempfile

import ruamel.yaml
from ruamel.yaml import YAMLError

PROGRAM_NAME = "ansible-inline-vault-set"
PROGRAM_VERSION = "1.1.0"
VAULT_OPTS = []
VAULT_ENV = os.environ.copy()
VAULT_ENV.setdefault("ANSIBLE_LOCAL_TEMP", "/tmp")
KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# A sequence under a key may start at the key's own indent.
SEQUENCE_ITEM_RE = re.compile(r"-(\s|$)")
# How much further in a new mapping's keys go than their parent.
NEW_INDENT = 2
# getpass prints this when it has no terminal and reads the password from stdin instead.
NO_TTY_WARNING = "Password input may be echoed"


class AvsError(Exception):
    """A failure whose message never holds the value."""


def _vault(args, data):
    """Run ansible-vault with the value on stdin; return stdout."""
    proc = subprocess.run(
        ["ansible-vault", *args, *VAULT_OPTS],
        input=data.encode("utf-8"),
        capture_output=True,
        env=VAULT_ENV,
        check=False,
    )
    if NO_TTY_WARNING in proc.stderr.decode("utf-8", "replace"):
        raise AvsError(
            "ansible-vault needs a vault password and has no terminal to ask on; "
            "pass --vault-password-file or --vault-id"
        )
    if proc.returncode != 0:
        lines = [line.strip() for line in proc.stderr.decode().splitlines() if line.strip()]
        raise AvsError(f"ansible-vault failed: {lines[-1] if lines else 'unknown error'}")
    return proc.stdout.decode("utf-8")


def _indent(line):
    """How far in the line starts."""
    return len(line) - len(line.lstrip(" \t"))


def _block_end(lines, start, indent=0):
    """Index after the key's own lines.

    Stops at the next key at the same indent or less, leaving blank lines and comments before it.
    """
    end = start + 1
    while end < len(lines) and (
        not lines[end].strip()
        or _indent(lines[end]) > indent
        or (_indent(lines[end]) == indent and SEQUENCE_ITEM_RE.match(lines[end][indent:]))
    ):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return end


def _load(text):
    """Parse YAML keeping !vault values as their ciphertext."""
    yaml_safe = ruamel.yaml.YAML(typ="safe")
    yaml_safe.Constructor.add_multi_constructor(
        "!vault", lambda _loader, _suffix, node: ("vault", node.value.strip())
    )
    data = yaml_safe.load(text)
    if not isinstance(data, dict):
        raise AvsError("the file isn't a YAML mapping")
    return data


def _read_text(path):
    """The file's text with its own line endings."""
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return handle.read()


def _key_starts(lines, key, indent=0, lo=0, hi=None):
    """Indexes of the lines in lines[lo:hi] that start key at exactly this indent."""
    start = re.compile(rf" {{{indent}}}{re.escape(key)}\s*:")
    return [i for i in range(lo, len(lines) if hi is None else hi) if start.match(lines[i])]


def _child_indent(lines, lo, hi, parent_indent):
    """The indent of the first key in a mapping's block."""
    for line in lines[lo:hi]:
        if line.strip() and not line.lstrip().startswith("#"):
            return _indent(line)
    return parent_indent + NEW_INDENT


def _locate(path, lines, keys):
    """Find the keys' lines; refuse a duplicate or a mapping avs can't edit in place.

    Returns how many of the keys exist, then either the last key's line and indent, or
    the line a new key goes before and the indent it takes.
    """
    indent, lo, hi, start = 0, 0, len(lines), 0
    for depth, key in enumerate(keys):
        name = ".".join(keys[: depth + 1])
        if depth:
            indent = _child_indent(lines, lo, hi, indent)
        starts = _key_starts(lines, key, indent, lo, hi)
        if len(starts) > 1:
            raise AvsError(f"{name} appears more than once in {path}")
        if not starts:
            return depth, hi, indent
        start = starts[0]
        if depth < len(keys) - 1 and not re.match(
            rf" {{{indent}}}{re.escape(key)}\s*:\s*(#.*)?$", lines[start].rstrip("\r\n")
        ):
            raise AvsError(f"{name} isn't written as an indented mapping, so avs can't edit it")
        lo, hi = start + 1, _block_end(lines, start, indent)
    return len(keys), start, indent


def _check_parents(data, keys):
    """Refuse a path through a value that isn't a mapping."""
    node = data
    for depth, key in enumerate(keys[:-1]):
        if key not in node:
            return
        node = node[key]
        if not isinstance(node, dict):
            raise AvsError(f"{'.'.join(keys[: depth + 1])} isn't a mapping")


def check_file(path, key):
    """Refuse before the value is asked for if the file can't take it."""
    text = _read_text(path)
    keys = key.split(".")
    _check_parents(_load(text), keys)
    _locate(path, text.splitlines(), keys)


def _read_value(from_file):
    """The secret, from a file exactly or typed twice without echo."""
    if from_file:
        value = _read_text(from_file)
    else:
        if not sys.stdin.isatty():
            raise AvsError("no terminal to ask on; use --from-file")
        value = getpass.getpass("Value (not shown): ").strip()
        if value != getpass.getpass("Again, to confirm: ").strip():
            raise AvsError("the two values didn't match; nothing was changed")
    if not value:
        raise AvsError("the value is empty; nothing was changed")
    return value


def set_key(path, key, value):  # pylint: disable=too-many-locals
    """Write key as an inline vaulted value, in place or at the end.

    Returns 'replaced' or 'added'.
    """
    path = os.path.realpath(path)
    text = _read_text(path)
    before = _load(text)
    keys = key.split(".")
    _check_parents(before, keys)
    lines = text.splitlines(keepends=True)
    found, at, indent = _locate(path, lines, keys)

    eol = "\r\n" if "\r\n" in text else "\n"
    block = _vault(["encrypt_string", "--stdin-name", keys[-1]], value)
    if not block.endswith("\n"):
        block += "\n"
    parents = keys[found:-1]
    leaf = indent + NEW_INDENT * len(parents)
    block = "".join(
        [f"{' ' * (indent + NEW_INDENT * i)}{k}:\n" for i, k in enumerate(parents)]
        + [" " * leaf + line for line in block.splitlines(keepends=True)]
    ).replace("\n", eol)
    if found == len(keys):
        lines[at : _block_end(lines, at, indent)] = [block]
        action = "replaced"
    else:
        if at and not lines[at - 1].endswith("\n"):
            lines[at - 1] += eol
        lines.insert(at, block)
        action = "added"
    new_text = "".join(lines)

    after = _load(new_text)
    stored = after
    for k in keys:
        stored = stored.get(k) if isinstance(stored, dict) else None
    expected = copy.deepcopy(before)
    node = expected
    for k in keys[:-1]:
        node = node.setdefault(k, {})
    node[keys[-1]] = stored
    if after != expected:
        raise AvsError("another key would have changed; nothing was changed")
    if not (isinstance(stored, tuple) and stored[0] == "vault"):
        raise AvsError("the new value didn't parse as !vault; nothing was changed")
    if _vault(["decrypt"], stored[1] + "\n") != value:
        raise AvsError("the new value didn't decrypt back; nothing was changed")

    mode = os.stat(path).st_mode
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".avs-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(new_text)
        os.chmod(tmp, mode & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return action


def parse_args():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description="Set a key in a YAML file to an inline !vault value.",
        epilog=(
            "Examples:\n"
            "  avs group_vars/all/secrets.yml db_password\n"
            "  avs group_vars/all/secrets.yml app.db.password\n"
            "  avs --from-file app.pem group_vars/all/secrets.yml app_private_key"
        ),
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument("file", help="YAML file to change.")
    parser.add_argument(
        "key", help="Key to set; a dotted path such as app.db.password sets a nested one."
    )
    parser.add_argument(
        "--from-file",
        dest="from_file",
        default=None,
        help="Read the value from this file, exactly.",
    )
    parser.add_argument(
        "--vault-password-file",
        dest="vault_password_file",
        default=None,
        help="Passed to ansible-vault.",
    )
    parser.add_argument(
        "--vault-id",
        dest="vault_ids",
        action="append",
        default=[],
        help="Passed to ansible-vault (repeatable).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {PROGRAM_VERSION}")
    return parser.parse_args()


def main():  # pylint: disable=too-many-return-statements
    """Program entrypoint."""
    try:
        args = parse_args()
        if not all(KEY_RE.match(k) for k in args.key.split(".")):
            raise AvsError(f"{args.key} isn't a plain key or a dotted path of them")
        if not os.path.isfile(args.file):
            print(f"error: file not found: {args.file} (cwd: {os.getcwd()})", file=sys.stderr)
            return 2
        if args.vault_password_file:
            VAULT_OPTS.extend(["--vault-password-file", args.vault_password_file])
        for vault_id in args.vault_ids:
            VAULT_OPTS.extend(["--vault-id", vault_id])
        check_file(args.file, args.key)
        action = set_key(args.file, args.key, _read_value(args.from_file))
        print(f"{args.key} {action} in {args.file}")
    except AvsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except EOFError:
        print("\nerror: no value given; nothing was changed", file=sys.stderr)
        return 1
    except YAMLError as exc:
        print(f"error: the file isn't valid YAML: {exc}", file=sys.stderr)
        return 3
    except UnicodeDecodeError:
        print("error: the file isn't UTF-8 text", file=sys.stderr)
        return 3
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
