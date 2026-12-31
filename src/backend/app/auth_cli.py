"""Manage the accounts of a shared deployment.

    python -m app.auth_cli set NAME [--password-stdin]   create an account, or change its password
    python -m app.auth_cli remove NAME
    python -m app.auth_cli list

The password is asked for on the terminal, never taken as an argument (arguments are visible to other processes).
"""

from __future__ import annotations

import argparse
import getpass
import sys

from app.core.config import get_settings
from app.services.auth_service import AuthService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.auth_cli", description="Manage sign-in accounts.")
    commands = parser.add_subparsers(dest="command", required=True)
    set_cmd = commands.add_parser("set", help="create an account, or change its password (ends its sessions)")
    set_cmd.add_argument("name")
    set_cmd.add_argument("--password-stdin", action="store_true", help="read the password from the first line of stdin")
    commands.add_parser("remove", help="remove an account and end its sessions").add_argument("name")
    commands.add_parser("list", help="list the account names")
    args = parser.parse_args(argv)

    auth = AuthService(get_settings().resolved_auth_db)
    if args.command == "list":
        print("\n".join(auth.usernames()) or "No accounts yet.")
        return 0
    if args.command == "remove":
        if not auth.remove_user(args.name):
            print(f"No account named {args.name}.", file=sys.stderr)
            return 1
        print(f"Removed {args.name}.")
        return 0
    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("Password: ")
        if getpass.getpass("Password again: ") != password:
            print("The passwords do not match.", file=sys.stderr)
            return 1
    try:
        created = auth.set_password(args.name, password)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Created {args.name}." if created else f"Changed the password of {args.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
