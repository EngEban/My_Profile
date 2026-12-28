import argparse
from getpass import getpass

from sqlalchemy import inspect

from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.models import AdminUser


def main():
    parser = argparse.ArgumentParser(description="Create the first administrator account")
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = getpass("Password (minimum 12 characters): ")
    confirm = getpass("Confirm password: ")
    if password != confirm:
        raise SystemExit("Passwords do not match")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters")
    if not inspect(engine).has_table("admin_users"):
        raise SystemExit("Database schema is missing. Run `python -m alembic upgrade head` first.")
    db = SessionLocal()
    try:
        email = args.email.strip().lower()
        if db.query(AdminUser).filter(AdminUser.email == email).first():
            raise SystemExit("An admin with this email already exists")
        db.add(AdminUser(email=email, password_hash=hash_password(password)))
        db.commit()
        print(f"Administrator created: {email}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
