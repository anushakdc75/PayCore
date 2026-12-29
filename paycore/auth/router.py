from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from paycore.auth.dependencies import get_current_user
from paycore.auth.schemas import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from paycore.auth.security import create_access_token
from paycore.auth.service import EmailAlreadyRegistered, InvalidCredentials, authenticate_user, register_user
from paycore.db.session import get_session
from paycore.models.entities import User

router = APIRouter(prefix="/v1/auth", tags=["authentication"])

@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, session: Session = Depends(get_session)):
    try:
        user = register_user(session, payload.email, payload.password)
    except EmailAlreadyRegistered:
        raise HTTPException(status_code=409, detail="Email is already registered") from None
    return UserResponse(id=str(user.id), email=user.email, role=user.role)

@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, session: Session = Depends(get_session)):
    try:
        user = authenticate_user(session, payload.email, payload.password)
    except InvalidCredentials:
        raise HTTPException(status_code=401, detail="Invalid email or password",
                            headers={"WWW-Authenticate": "Bearer"}) from None
    return TokenResponse(access_token=create_access_token(user.id, user.role),
                         user=UserResponse(id=str(user.id), email=user.email, role=user.role))

@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return UserResponse(id=str(user.id), email=user.email, role=user.role)
