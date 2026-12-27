import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from twiggy.guardrails import DATASET_ALLERGENS

Diet = Literal["veg", "nonveg", "jain", "eggetarian"]


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: SecretStr = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address")
        return normalized


class LoginRequest(SignupRequest):
    pass


class UserProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    diet: Diet
    allergens: list[str]
    budget: int | None
    address: str | None
    city: str | None


class LoginResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserProfile


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Diet | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(default=None, gt=0, strict=True)
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=80)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        unsupported = sorted(set(values) - DATASET_ALLERGENS)
        if unsupported:
            raise ValueError(f"Unsupported allergens: {', '.join(unsupported)}")
        if len(values) != len(set(values)):
            raise ValueError("Allergens must not contain duplicates")
        return values


class AddressCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=80)
    address: str = Field(min_length=1, max_length=500)
    is_default: bool = False

    @field_validator("label", "address")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field cannot be empty")
        return normalized


class AddressResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    address: str
    is_default: bool


class CartAddRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=8)
    quantity: int = Field(default=1, ge=1, le=100, strict=True)
    replace_dish_id: str | None = Field(default=None, min_length=1, max_length=8)
    additional_allergens: list[str] = Field(default_factory=list)

    @field_validator("additional_allergens")
    @classmethod
    def validate_additional_allergens(cls, values: list[str]) -> list[str]:
        unsupported = sorted(set(values) - DATASET_ALLERGENS)
        if unsupported:
            raise ValueError(f"Unsupported allergens: {', '.join(unsupported)}")
        if len(values) != len(set(values)):
            raise ValueError("Allergens must not contain duplicates")
        return values


class CartQuantityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=1, le=100, strict=True)


class PreviewOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_lat: float = Field(ge=-90, le=90)
    user_lng: float = Field(ge=-180, le=180)
    budget_limit: int | None = Field(default=None, gt=0, strict=True)


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(min_length=43, max_length=43)
    confirm_high_value: bool = False