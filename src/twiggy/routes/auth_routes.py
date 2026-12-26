from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from twiggy.auth import (
    create_access_token,
    get_client_ip,
    get_current_user,
    hash_password,
    login_rate_limiter,
    verify_password,
)
from twiggy.db import get_db
from twiggy.models import AccessToken, User
from twiggy.schemas import (
    LoginRequest,
    LoginResponse,
    ProfileUpdate,
    SignupRequest,
    UserProfile,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=UserProfile, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> User:
    if db.scalar(select(User).where(User.email == payload.email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password.get_secret_value()),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        ) from None
    db.refresh(user)
    return user


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> LoginResponse:
    login_rate_limiter.check_and_record(get_client_ip(request))
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(
        user.password_hash,
        payload.password.get_secret_value(),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, token_hash = create_access_token()
    db.add(AccessToken(user_id=user.id, token_hash=token_hash))
    db.commit()
    return LoginResponse(
        access_token=token,
        user=UserProfile.model_validate(user),
    )


@router.get("/profile", response_model=UserProfile)
def read_profile(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.get("/profile/{user_id}", response_model=UserProfile)
def read_profile_by_id(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    user = db.scalar(
        select(User).where(User.id == user_id, User.id == current_user.id)
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")
    return user


@router.patch("/profile", response_model=UserProfile)
def update_profile(
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    updates = payload.model_dump(exclude_unset=True)
    if any(updates.get(field) is None for field in ("diet", "allergens") if field in updates):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Diet and allergens cannot be null",
        )
    for field, value in updates.items():
        setattr(current_user, field, value)
    db.commit()
    db.refresh(current_user)
    return current_user