from functools import lru_cache
from typing import Any, Literal

from langchain_groq import ChatGroq
from pydantic import BaseModel, ConfigDict, Field, field_validator

from twiggy.app_config import APP_CONFIG
from twiggy.guardrails import DATASET_ALLERGENS
from twiggy.settings import settings


IntentType = Literal[
    "smalltalk",
    "search",
    "select_dish",
    "edit_cart",
    "confirm",
    "decline",
    "clarify",
]


class IntentExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: IntentType = "search"
    language: Literal["en", "hinglish"] = "en"
    query_keywords: list[str] = Field(default_factory=list)
    selection_index: int | None = Field(default=None, ge=1, le=5)
    show_menu: bool = False
    veg_filter: bool | None = None
    city: str | None = Field(default=None, max_length=80)
    cuisine: str | None = Field(default=None, max_length=80)
    item_query: str | None = Field(default=None, max_length=120)
    wants_recommendation: bool = False
    requested_diet: Literal["veg", "nonveg", "jain", "eggetarian"] | None = None
    additional_allergens: list[str] | None = Field(default_factory=list)
    budget_limit: int | None = Field(default=None, gt=0)
    quantity: int | None = Field(default=None, ge=1, le=100)
    max_eta_minutes: int | None = Field(default=None, ge=1, le=240)
    min_spice_level: int | None = Field(default=None, ge=1, le=5)
    max_spice_level: int | None = Field(default=None, ge=1, le=5)
    is_affirmative: bool = False
    is_negative: bool = False

    def to_structured_intent(self) -> dict[str, Any]:
        """Return the normalized intent summary."""
        return {
            "intent": self.intent,
            "query_keywords": list(self.query_keywords),
            "selection_index": self.selection_index,
            "show_menu": self.show_menu,
            "veg_filter": self.veg_filter,
            "quantity": self.quantity,
            "constraints": {
                "city": self.city,
                "cuisine": self.cuisine,
                "budget_limit": self.budget_limit,
                "max_eta_minutes": self.max_eta_minutes,
                "min_spice_level": self.min_spice_level,
                "max_spice_level": self.max_spice_level,
                "additional_allergens": list(self.additional_allergens or []),
            },
        }

    @field_validator("additional_allergens", mode="before")
    @classmethod
    def normalize_empty_allergens(cls, values: object) -> object:
        return [] if values is None else values

    @field_validator("additional_allergens")
    @classmethod
    def validate_allergens(cls, values: list[str]) -> list[str]:
        unsupported = sorted(set(values) - DATASET_ALLERGENS)
        if unsupported:
            raise ValueError(f"Unsupported allergens: {', '.join(unsupported)}")
        return values


@lru_cache(maxsize=2)
def get_intent_model(model_name: str | None = None) -> ChatGroq:
    if settings.groq_api_key is None:
        raise RuntimeError("GROQ_API_KEY is required for LLM intent extraction.")
    configured_model = model_name or APP_CONFIG.get("groq_model")
    if not isinstance(configured_model, str) or not configured_model:
        raise ValueError("groq_model must be configured in config/app.yaml.")
    return ChatGroq(
        model=configured_model,
        api_key=settings.groq_api_key.get_secret_value(), # type: ignore
        temperature=0,
    )


def build_intent_extractor(model: ChatGroq | None = None) -> Any:
    """Build the Groq-compatible strict JSON Schema intent extractor."""
    intent_model = model or get_intent_model()
    return intent_model.with_structured_output(
        IntentExtraction,
        method="json_schema",
        strict=True,
    )


def eval_model_names() -> list[str]:
    models = APP_CONFIG.get("groq_eval_models")
    if (
        not isinstance(models, list)
        or len(models) < 2
        or any(not isinstance(model, str) or not model for model in models)
    ):
        raise ValueError("At least two groq_eval_models must be configured.")
    return list(models)