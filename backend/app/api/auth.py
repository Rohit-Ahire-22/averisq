
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.user import UserCreate, UserRead, UserLogin, TokenResponse
from app.services.rate_limit import (
    LOGIN_POLICY,
    REGISTER_POLICY,
    enforce_ip_rate_limit,
)
from app.services.auth import register_user, authenticate_user

from app.core.security import create_access_token

router = APIRouter(
    prefix="/api/v1/auth",
    tags=["Authentication"]
)


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_409_CONFLICT: {
            "description": "Email already registered"
        },
    },
)
def register(
    user_data: UserCreate,
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(enforce_ip_rate_limit(REGISTER_POLICY)),
):
    try:
        user = register_user(db, user_data)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return user

@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Invalid email or password"
        },
    },
)
def login(
    user_data: UserLogin,
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(enforce_ip_rate_limit(LOGIN_POLICY)),
):
    try:
        user = authenticate_user(db, user_data)

        access_token = create_access_token(
            user_id=user.id
        )

        return TokenResponse(
            access_token=access_token,
            token_type="bearer",
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
