#!/usr/bin/env python3

"""ansible-inline-vault-view (avv).

Render YAML files that contain inline ``!vault`` values with decrypted output.
"""

import argparse
import os
import subprocess
import sys

import ruamel.yaml
from ruamel.yaml import YAMLError
from ruamel.yaml.nodes import MappingNode, SequenceNode

PROGRAM_NAME = "ansible-inline-vault-view"
PROGRAM_VERSION = "1.0.1"
VAULT_CMD = ["ansible-vault", "decrypt"]
VAULT_ENV = os.environ.copy()
VAULT_ENV.setdefault("ANSIBLE_LOCAL_TEMP", "/tmp")
# getpass prints this when it has no terminal and reads the password from stdin instead.
NO_TTY_WARNING = "Password input may be echoed"


class VaultText(str):
    """An inline !vault value's ciphertext, decrypted only after the whole file has parsed."""


def _clean_cli_error(stderr):
    """Return a compact, user-facing error from CLI stderr."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    if not lines:
        return "unknown error"
    priority = [line for line in lines if line.startswith("[ERROR]") or line.startswith("ERROR:")]
    if priority:
        return priority[-1]
    return lines[-1]


def _vault_hint(stderr):
    """Return an actionable hint for common ansible-vault failures."""
    lower = stderr.lower()
    if "vault password file" in lower and "not found" in lower:
        return (
            "hint: provide a valid --vault-password-file, "
            "or configure a working default vault password file."
        )
    if "no vault secrets found" in lower:
        return "hint: pass --vault-id and/or --vault-password-file for the vault used by this file."
    return None


def _normalize_vault_blob(blob):
    """Normalize inline !vault text for ansible-vault stdin decryption."""
    lines = blob.splitlines()
    non_empty = [line for line in lines if line.strip()]
    if not non_empty:
        return ""
    min_indent = min(len(line) - len(line.lstrip()) for line in non_empty)
    normalized = "\n".join(line[min_indent:] for line in lines).strip() + "\n"
    return normalized


def decrypt_vault_value(ciphertext):
    """Decrypt a single inline !vault scalar value."""
    vault_blob = _normalize_vault_blob(ciphertext)
    proc = subprocess.run(
        VAULT_CMD,
        input=vault_blob.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        env=VAULT_ENV,
    )
    if NO_TTY_WARNING in proc.stderr.decode("utf-8", "replace"):
        raise YAMLError(
            "ansible-vault needs a vault password and has no terminal to ask on\n"
            "hint: pass --vault-password-file or --vault-id."
        )
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", "replace").strip()
        hint = _vault_hint(stderr)
        message = _clean_cli_error(stderr)
        if hint:
            raise YAMLError(f"failed to decrypt !vault value: {message}\n{hint}")
        raise YAMLError(f"failed to decrypt !vault value: {message}")
    return proc.stdout.decode("utf-8", "replace")


def decrypt_all(data):
    """Return data with every !vault value decrypted."""
    if isinstance(data, VaultText):
        return decrypt_vault_value(data)
    if isinstance(data, dict):
        return {key: decrypt_all(value) for key, value in data.items()}
    if isinstance(data, list):
        return [decrypt_all(item) for item in data]
    return data


def construct_unsafe(loader, node):
    """Load an Ansible !unsafe value as if it had no tag."""
    if isinstance(node, MappingNode):
        return loader.construct_mapping(node, deep=True)
    if isinstance(node, SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_scalar(node)


def parse_args():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description="View YAML files containing inline !vault values as decrypted plaintext.",
        epilog=(
            "Examples:\n"
            "  avv group_vars/all/secrets.yml\n"
            "  avv --vault-password-file .ansible-vault-password vars.yml\n"
            "  cat vars.yml | avv -"
        ),
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "input",
        nargs="?",
        default="-",
        help="Input YAML file path, or '-' for stdin.",
    )
    parser.add_argument(
        "--vault-password-file",
        dest="vault_password_file",
        default=None,
        help="Path to vault password file passed to ansible-vault.",
    )
    parser.add_argument(
        "--vault-id",
        dest="vault_ids",
        action="append",
        default=[],
        help="Vault ID to pass through (may be specified multiple times).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {PROGRAM_VERSION}",
    )
    return parser.parse_args()


def load_yaml(stream):
    """Load YAML from a stream and decrypt inline !vault nodes.

    Decrypting after parsing means a parse error, such as a duplicate key, can only quote
    ciphertext.
    """
    yaml_safe = ruamel.yaml.YAML(typ="safe")
    yaml_safe.Constructor.add_multi_constructor(
        "!vault", lambda _loader, _suffix, node: VaultText(node.value)
    )
    yaml_safe.Constructor.add_constructor("!unsafe", construct_unsafe)
    return decrypt_all(yaml_safe.load(stream))


def dump_yaml(data):
    """Write YAML data to stdout with stable formatting."""
    yaml_out = ruamel.yaml.YAML()
    yaml_out.indent(mapping=2, sequence=4, offset=2)
    yaml_out.width = sys.maxsize
    yaml_out.dump(data, sys.stdout)
    sys.stdout.flush()


def main():  # pylint: disable=too-many-return-statements
    """Program entrypoint."""
    try:
        args = parse_args()
        if args.vault_password_file:
            VAULT_CMD.extend(["--vault-password-file", args.vault_password_file])
        for vault_id in args.vault_ids:
            VAULT_CMD.extend(["--vault-id", vault_id])

        if args.input == "-":
            data = load_yaml(sys.stdin)
        else:
            try:
                with open(args.input, "r", encoding="utf-8") as handle:
                    text = handle.read()
            except FileNotFoundError:
                print(
                    f"error: file not found: {args.input} (cwd: {os.getcwd()})",
                    file=sys.stderr,
                )
                return 2
            data = load_yaml(text)

        dump_yaml(data)
    except YAMLError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except UnicodeDecodeError:
        print("error: the input isn't UTF-8 text", file=sys.stderr)
        return 3
    except BrokenPipeError:
        # The reader went away, as with `| head`; quietly drop the rest of the output.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
