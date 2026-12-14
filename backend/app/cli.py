import argparse
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.core.admin_bootstrap import create_initial_admin
from app.db.session import SessionFactory


def main() -> int:
    parser = argparse.ArgumentParser(prog="gas-forecast")
    commands = parser.add_subparsers(dest="command", required=True)
    create_admin = commands.add_parser("create-admin", help="Create the first administrator")
    create_admin.add_argument("--email", required=True)
    arguments = parser.parse_args()

    password = getpass("Administrator password (12-128 characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        parser.error("Passwords do not match")

    try:
        with SessionFactory() as session:
            admin_id = create_initial_admin(session, arguments.email, password)
    except (IntegrityError, ValidationError, ValueError) as error:
        parser.error(str(error))

    print(f"Administrator created: {admin_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())