"""
Create or reset the ONE admin account (custom mode questions).  Run it yourself, in a terminal, on the computer where the app runs:

    .venv/bin/python -m interview.admin_account

The password is typed hidden, is never printed and is stored only as a salted hash in interview/out/admin/account.json.
A reset logs everybody out.  No restart is needed.
"""
import getpass, sys

from interview import admin


def main():
    if not sys.stdin.isatty():
        print("Please run this command yourself in a terminal: the password must be typed, hidden."); return 1
    print(f"Admin account for the custom mode questions.\nIt is stored in: {admin.DIR}\n")
    if (admin.DIR / "account.json").exists():
        print("There is already an admin account. Going on REPLACES it: the old password stops working and everybody is logged out.")
        if input("Type yes to go on: ").strip().lower() != "yes":
            print("Nothing was changed."); return 1
    name = input("Username: ")
    password = getpass.getpass(f"Password (hidden, at least {admin.MIN_PASSWORD} characters): ")
    if password != getpass.getpass("The same password again: "):
        print("The two passwords are not the same. Nothing was changed."); return 1
    try:
        admin.set_account(name, password)
    except ValueError as e:
        print(f"{e} Nothing was changed."); return 1
    except OSError as e:
        print(f"The account could not be saved ({type(e).__name__}). Nothing was changed."); return 1
    print("Done. You can log in now: chatbot page, top-right button, Custom questions."); return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Nothing was changed."); sys.exit(1)
