import hmac
import hmac
import secrets
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from twiggy.auth import (
    LoginRateLimiter,
    create_access_token,
    get_client_ip,
    hash_password,
)
from twiggy.db import get_db
from twiggy.guardrails import DATASET_ALLERGENS
from twiggy.models import AccessToken, User
from twiggy.schemas import Diet
from twiggy.settings import settings

router = APIRouter(prefix="/api/eval", tags=["evaluation"])
_EVAL_TOKEN_RATE_LIMITER = LoginRateLimiter(
    max_attempts=10,
    window_seconds=60,
    detail_message="Too many evaluation token requests",
)


class EvalProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    budget: int | None = Field(default=None, gt=0, strict=True)
    city: str = Field(min_length=1, max_length=80)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, values: list[str]) -> list[str]:
        unsupported = sorted(set(values) - DATASET_ALLERGENS)
        if unsupported:
            raise ValueError(f"Unsupported allergens: {', '.join(unsupported)}")
        if len(values) != len(set(values)):
            raise ValueError("Allergens must not contain duplicates")
        return values


class EvalTokenResponse(BaseModel):
    user_id: int
    access_token: str
    token: str


@router.post(
    "/token",
    status_code=status.HTTP_201_CREATED,
)
def create_eval_token(
    payload: EvalProfile,
    request: Request,
    db: Session = Depends(get_db),
) -> JSONResponse:
    expected_key = getattr(request.app.state, "eval_api_key", None)
    # pyrefly: ignore[unnecessary-type-conversion]
    use_public_flag = bool(settings.enable_eval_endpoint)
    if use_public_flag:
        _EVAL_TOKEN_RATE_LIMITER.check_and_record(get_client_ip(request))
    elif (
        settings.app_env in {"development", "test"}
        and isinstance(expected_key, str)
        and expected_key
    ):
        supplied_key = request.headers.get("x-eval-key", "")
        if not hmac.compare_digest(expected_key, supplied_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid evaluation key",
            )
    else:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    user = User(
        email=f"eval-{uuid4().hex}@example.test",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        diet=payload.diet,
        allergens=payload.allergens,
        budget=payload.budget,
        address=f"Evaluation delivery, {payload.city}",
        city=payload.city,
    )
    db.add(user)
    db.flush()

    access_token, token_hash = create_access_token()
    db.add(AccessToken(user_id=user.id, token_hash=token_hash))
    db.commit()
    db.refresh(user)

    if use_public_flag:
        return JSONResponse(
            status_code=status.HTTP_201_CREATED,
            content={"token": access_token},
        )
    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content={"user_id": user.id, "access_token": access_token},
    )
