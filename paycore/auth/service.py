from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from paycore.auth.security import hash_password, verify_password
from paycore.models.entities import User

class EmailAlreadyRegistered(Exception):
    pass

class InvalidCredentials(Exception):
    pass

def register_user(session: Session, email: str, password: str) -> User:
    user = User(email=email.strip().lower(), password_hash=hash_password(password), role="merchant")
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise EmailAlreadyRegistered from exc
    session.refresh(user)
    return user

def authenticate_user(session: Session, email: str, password: str) -> User:
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not verify_password(password, user.password_hash) or not user.is_active:
        raise InvalidCredentials
    return user
