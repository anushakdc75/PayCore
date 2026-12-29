import pytest
from pydantic import ValidationError
from paycore.core.config import Settings

def test_production_rejects_development_jwt_secret():
    with pytest.raises(ValidationError):
        Settings(environment="production",jwt_secret="development-only-secret-change-this-32-byte-key")

def test_production_accepts_unique_long_jwt_secret():
    settings=Settings(environment="production",jwt_secret="unique-production-secret-which-is-long-enough")
    assert settings.environment=="production"
