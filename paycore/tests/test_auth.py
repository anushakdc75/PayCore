from uuid import uuid4
import pytest
from fastapi import HTTPException
from paycore.auth.security import create_access_token, decode_access_token, hash_password, verify_password
from paycore.auth.tenancy import get_customer_for_merchant
from paycore.models.entities import Customer, User

def test_password_hash_is_argon2_and_verifies():
    encoded = hash_password("correct-horse-battery-staple")
    assert encoded.startswith("$argon2id$")
    assert verify_password("correct-horse-battery-staple", encoded)
    assert not verify_password("wrong-password", encoded)

def test_password_minimum_length():
    with pytest.raises(ValueError):
        hash_password("short")

def test_jwt_contains_subject_and_role():
    user_id = uuid4()
    claims = decode_access_token(create_access_token(user_id, "merchant"))
    assert claims["sub"] == str(user_id)
    assert claims["role"] == "merchant"
    assert claims["type"] == "access"

def test_jwt_rejects_tampering():
    with pytest.raises(Exception):
        decode_access_token(create_access_token(uuid4(), "merchant") + "tampered")

def test_cross_merchant_customer_lookup_returns_404(sqlite_session):
    owner = User(email="owner@example.com", password_hash="not-used", role="merchant")
    other = User(email="other@example.com", password_hash="not-used", role="merchant")
    sqlite_session.add_all([owner, other])
    sqlite_session.flush()
    customer = Customer(user_id=owner.id, email="customer@example.com")
    sqlite_session.add(customer)
    sqlite_session.commit()
    with pytest.raises(HTTPException) as exc:
        get_customer_for_merchant(sqlite_session, customer.id, other.id)
    assert exc.value.status_code == 404


def test_register_and_authenticate_user(sqlite_session):
    from paycore.auth.service import authenticate_user, register_user

    user = register_user(sqlite_session, "NewMerchant@example.com", "a-very-long-password")
    assert user.email == "newmerchant@example.com"
    assert authenticate_user(sqlite_session, "newmerchant@example.com", "a-very-long-password").id == user.id


def test_duplicate_registration_is_rejected(sqlite_session):
    from paycore.auth.service import EmailAlreadyRegistered, register_user

    register_user(sqlite_session, "duplicate@example.com", "a-very-long-password")
    with pytest.raises(EmailAlreadyRegistered):
        register_user(sqlite_session, "duplicate@example.com", "another-long-password")


def test_invalid_login_does_not_disclose_user_existence(sqlite_session):
    from paycore.auth.service import InvalidCredentials, authenticate_user

    with pytest.raises(InvalidCredentials):
        authenticate_user(sqlite_session, "missing@example.com", "incorrect-password")
