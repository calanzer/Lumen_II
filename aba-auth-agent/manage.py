"""Manage who can sign in. Run it on the machine that runs the app.

    python manage.py add-user jane --name "Jane Doe" --role admin
    python manage.py list-users
    python manage.py reset-password jane     # new temporary password, signs them out
    python manage.py reset-phone jane        # lost phone: they link a new one next time
    python manage.py set-role jane clinician
    python manage.py remove-user jane
"""

import argparse
import re
import secrets
import sys

from dotenv import load_dotenv

load_dotenv()

from auth_config import ROLES, edit_auth_config, hash_password, load_auth_config  # noqa: E402
from data import store  # noqa: E402

USERNAME = re.compile(r"[A-Za-z0-9._@-]{2,64}")


def _users(config: dict) -> dict:
    return config["credentials"]["usernames"]


def _existing(config: dict, username: str) -> dict:
    user = _users(config).get(username)
    if user is None:
        sys.exit(f"There is no user called {username}.")
    return user


def _set_temporary_password(user: dict) -> str:
    password = secrets.token_urlsafe(12)
    user["password"] = hash_password(password)
    user["must_change_password"] = True
    return password


def _show_password(username: str, password: str) -> None:
    print(f"Temporary password for {username}: {password}")
    print("It is shown only once. They choose their own when they first sign in.")


def add_user(args) -> None:
    if not USERNAME.fullmatch(args.username):
        sys.exit("Use 2 to 64 letters, numbers, dots, dashes, underscores or @ for the username.")
    with edit_auth_config() as config:
        if args.username in _users(config):
            sys.exit(f"{args.username} already exists.")
        user = _users(config)[args.username] = {"name": args.name or args.username, "role": args.role}
        password = _set_temporary_password(user)
    store.record_activity(f"Added user {args.username} ({args.role})", "server")
    _show_password(args.username, password)


def list_users(_) -> None:
    users = _users(load_auth_config())
    if not users:
        print("No users yet. Add one with: python manage.py add-user <username>")
    for username, user in sorted(users.items()):
        phone = "phone linked" if user.get("totp_secret") else "no phone linked"
        print(f"{username}  {user.get('name', username)}  {user.get('role', 'clinician')}  {phone}")


def reset_password(args) -> None:
    with edit_auth_config() as config:
        password = _set_temporary_password(_existing(config, args.username))
    store.end_user_sessions(args.username)
    store.record_activity(f"Reset the password of {args.username}", "server")
    _show_password(args.username, password)


def reset_phone(args) -> None:
    with edit_auth_config() as config:
        _existing(config, args.username).pop("totp_secret", None)
    store.end_user_sessions(args.username)
    store.record_activity(f"Unlinked the phone of {args.username}", "server")
    print(f"{args.username} will link a new phone at the next sign-in.")


def set_role(args) -> None:
    with edit_auth_config() as config:
        _existing(config, args.username)["role"] = args.role
    store.record_activity(f"Made {args.username} {args.role}", "server")
    print(f"{args.username} is now {args.role}.")


def remove_user(args) -> None:
    with edit_auth_config() as config:
        _existing(config, args.username)
        del _users(config)[args.username]
    store.end_user_sessions(args.username)
    store.record_activity(f"Removed user {args.username}", "server")
    print(f"Removed {args.username}. Their past activity stays in the log.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name, run, takes_user=True):
        sub = commands.add_parser(name)
        if takes_user:
            sub.add_argument("username")
        sub.set_defaults(run=run)
        return sub

    add = command("add-user", add_user)
    add.add_argument("--name")
    add.add_argument("--role", choices=ROLES, default="clinician")
    command("list-users", list_users, takes_user=False)
    command("reset-password", reset_password)
    command("reset-phone", reset_phone)
    command("set-role", set_role).add_argument("role", choices=ROLES)
    command("remove-user", remove_user)

    args = parser.parse_args(argv)
    store.init_db()
    load_auth_config()
    args.run(args)


if __name__ == "__main__":
    main()
