import argparse
import re
from getpass import getpass

from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.models import AdminUser

# Same bounds as the login schema (LoginInput: EmailStr max 255,
# password max 256) so a created admin can always sign in.
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_admin_credentials(email: str, password: str) -> str:
    email = (email or "").strip().lower()
    if len(email) > 255 or not EMAIL_RE.match(email):
        raise SystemExit("Email must be a valid address of at most 255 characters")
    if not 12 <= len(password or "") <= 256:
        raise SystemExit("Password must contain between 12 and 256 characters")
    return email


def main():
    parser = argparse.ArgumentParser(description="Create the first administrator account")
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = getpass("Password (12-256 characters): ")
    confirm = getpass("Confirm password: ")
    if password != confirm:
        raise SystemExit("Passwords do not match")
    email = validate_admin_credentials(args.email, password)
    if not inspect(engine).has_table("admin_users"):
        raise SystemExit("Database schema is missing. Run `python -m alembic upgrade head` first.")
    db = SessionLocal()
    try:
        if db.query(AdminUser).filter(AdminUser.email == email).first():
            raise SystemExit("An admin with this email already exists")
        db.add(AdminUser(email=email, password_hash=hash_password(password)))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise SystemExit("An admin with this email already exists") from None
        print(f"Administrator created: {email}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
