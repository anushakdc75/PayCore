from collections.abc import Callable
from uuid import UUID
import jwt
from fastapi import Depends, HTTPException, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from paycore.auth.security import decode_access_token
from paycore.db.session import get_session
from paycore.models.entities import User
from paycore.security.api_keys import authenticate_api_key

bearer_scheme = HTTPBearer(auto_error=False)

def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
                     x_api_key: str | None = Header(default=None, alias="X-API-Key"),
                     session: Session = Depends(get_session)) -> User:
    unauthorized = HTTPException(status_code=401, detail="Invalid or missing authentication credentials",
                                  headers={"WWW-Authenticate": "Bearer"})
    if x_api_key:
        user = authenticate_api_key(session, x_api_key)
        if user is None or not user.is_active:
            raise unauthorized
        return user
    if credentials is None:
        raise unauthorized
    try:
        claims = decode_access_token(credentials.credentials)
        if claims.get("type") != "access":
            raise unauthorized
        user_id = UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise unauthorized from None
    user = session.get(User, user_id)
    if user is None or not user.is_active or user.role != claims.get("role"):
        raise unauthorized
    return user

def require_roles(*roles: str) -> Callable:
    def role_dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user
    return role_dependency
