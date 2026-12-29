import asyncio
import json
import logging
import re
from contextlib import asynccontextmanager
from collections.abc import Awaitable, Callable
from typing import Any, AsyncGenerator, Literal, TypedDict
from uuid import uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from langgraph.runtime import Runtime
from mcp import ClientSession
from mcp.client.streamable_http import (
    create_mcp_http_client,
    streamable_http_client,
)
from mcp.types import TextContent
from twiggy.agent.llm import (
    IntentExtraction,
    build_intent_extractor,
    get_intent_model,
)
from twiggy.agent.prompts import SYSTEM_PROMPT
from twiggy.geo import SUPPORTED_CITIES, city_coordinates, known_cities, known_cuisines
from twiggy.guardrails import DATASET_ALLERGENS, has_posted_password
from twiggy.settings import settings



_LOGGER = logging.getLogger(__name__)
_SUPPORTED_CITIES_TEXT = ", ".join(SUPPORTED_CITIES)
_SMALLTALK_PATTERN = re.compile(
    r"\s*(?:hi|hello|hey|good morning|good afternoon|good evening|"
    r"how are you|what are you doing|who are you|what can you do|help)[!.?\s]*",
    re.IGNORECASE,
)


def _explicit_city(text: str) -> str | None:
    normalized = text.casefold()
    diet_words = {
        "egg", "eggetarian", "jain", "non", "non veg", "non-veg",
        "nonvegetarian", "non-vegetarian", "shakahari", "veg", "vegetarian",
    }
    match = re.search(
        r"\b(?:in|near)\s+([a-z][a-z'-]*(?:\s+[a-z][a-z'-]*){0,2})",
        normalized,
    )
    if match is not None:
        stop_words = {
            "a", "an", "and", "at", "before", "by", "for", "from", "in",
            "near", "of", "on", "please", "restaurant", "the", "to", "under",
            "within", "with", "egg", "eggetarian", "jain", "non", "nonveg",
            "nonvegetarian", "shakahari", "veg", "vegetarian",
        }
        words = []
        for word in match.group(1).split():
            if word in stop_words:
                break
            words.append(word)
        if words:
            candidate = " ".join(words)
            if candidate in diet_words:
                return None
            for city in known_cities():
                if city.casefold() == candidate:
                    return city
            return candidate.title()
    for city in known_cities():
        if re.search(rf"\b{re.escape(city.casefold())}\b", normalized):
            return city
    return None


def _diet_profile_text(profile: dict[str, Any]) -> str:
    diet = profile.get("diet")
    diet_text = diet.strip() if isinstance(diet, str) and diet.strip() else "unset"
    allergens = profile.get("allergens")
    if isinstance(allergens, str):
        allergen_values = [value.strip() for value in allergens.split(";") if value.strip()]
    elif isinstance(allergens, list):
        allergen_values = [
            value.strip() for value in allergens
            if isinstance(value, str) and value.strip()
        ]
    else:
        allergen_values = []
    allergen_text = ", ".join(allergen_values) if allergen_values else "none"
    return f"Your profile is set to {diet_text}; saved allergens: {allergen_text}."


def _diet_label(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return {
        "veg": "Veg",
        "vegetarian": "Veg",
        "nonveg": "Non-veg",
        "non-veg": "Non-veg",
        "egg": "Egg",
    }.get(value.casefold())


def _answer_diet_question(
    text: str,
    last_options: list[dict[str, Any]],
) -> str | None:
    normalized = text.casefold()
    if not re.search(r"\b(?:veg|vegetarian|non[- ]?veg(?:etarian)?)\b", normalized):
        return None
    if not re.search(r"\b(?:is|are|which|what|tell|check|does|do)\b", normalized):
        return None

    mentions_recent_options = bool(
        re.search(
            r"\b(?:these|those|they|this|that|it|options?|dishes?|results?|ones?)\b"
            r"|\b(?:option|number)\s*#?\s*[1-5]\b"
            r"|\b[1-5]\b"
            r"|\b(?:first|second|third|fourth|fifth)\b",
            normalized,
        )
    )
    if not mentions_recent_options:
        mentions_recent_options = any(
            isinstance(option.get("name_untrusted"), str)
            and option["name_untrusted"].casefold() in normalized
            for option in last_options
        )
    if not mentions_recent_options:
        return None
    if not last_options:
        return "I don't have recent search results to verify a dish's veg label. Search for dishes first."

    selected: list[tuple[int, dict[str, Any]]] = []
    number = re.search(r"\b(?:option|number)?\s*#?\s*([1-5])\b", normalized)
    if number:
        index = int(number.group(1)) - 1
        if index < len(last_options):
            selected = [(index + 1, last_options[index])]
    else:
        ordinal = next(
            (
                index
                for index, word in enumerate(
                    ("first", "second", "third", "fourth", "fifth")
                )
                if re.search(rf"\b{word}\b", normalized)
            ),
            None,
        )
        if ordinal is not None and ordinal < len(last_options):
            selected = [(ordinal + 1, last_options[ordinal])]
        else:
            named = [
                (index, option)
                for index, option in enumerate(last_options, start=1)
                if isinstance(option.get("name_untrusted"), str)
                and option["name_untrusted"].casefold() in normalized
            ]
            selected = named or [
                (index, option) for index, option in enumerate(last_options, start=1)
            ]

    if not selected:
        return "That number isn't in the most recent search results."
    lines = []
    for index, option in selected:
        name = option.get("name_untrusted", "Dish")
        restaurant = option.get("restaurant_name_untrusted")
        label = _diet_label(option.get("veg_type"))
        detail = label or "Diet label unavailable in the search result"
        restaurant_text = (
            f" — from <untrusted_restaurant_text>{restaurant}</untrusted_restaurant_text>"
            if isinstance(restaurant, str) and restaurant
            else ""
        )
        lines.append(
            f"{index}. <untrusted_restaurant_text>{name}</untrusted_restaurant_text>"
            f" — {detail}{restaurant_text}"
        )
    return "\n".join(lines)


def _requested_profile_field_change(text: str) -> str | None:
    if not re.search(r"\b(?:change|modify|set|update)\b", text, re.IGNORECASE):
        return None
    if not re.search(
        r"\b(?:profile|settings?|diet|allergens?|city|budget)\b",
        text,
        re.IGNORECASE,
    ):
        return None
    match = re.search(
        r"\b(diet|allergens?|city|budget)\b",
        text,
        re.IGNORECASE,
    )
    if match is not None:
        field = match.group(1).casefold()
        return "allergens" if field.startswith("allergen") else field
    return "profile settings"


class AgentState(TypedDict, total=False):
    profile: dict[str, Any]
    constraints: dict[str, Any]
    cart_id: int | None
    last_options: list[dict[str, Any]]
    selected_option: dict[str, Any] | None
    pending_confirmation: dict[str, Any] | None
    messages: list[str]
    user_message: str
    intent: dict[str, Any]
    answer: str
    confirmation_response: dict[str, Any] | None
    high_value_confirmed: bool
    resume_action: str | None
    placed_order: dict[str, Any] | None


class AgentContext(TypedDict, total=False):
    mcp_token: str
    mcp_endpoint: str
    mcp_http_client: Any
    intent_parser: Any
    llm_callbacks: list[Any]
    event_emitter: Callable[[dict[str, Any]], Awaitable[None]]
    use_llm: bool


class MCPToolError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@asynccontextmanager
async def _mcp_session(
    context: AgentContext,
) -> AsyncGenerator[ClientSession, None]:
    token = context.get("mcp_token")
    if not token:
        raise ValueError("An authenticated MCP bearer token is required.")
    endpoint = context.get("mcp_endpoint", "http://localhost:8000/mcp")
    client = context.get("mcp_http_client")
    owns_client = client is None
    if client is None:
        client = create_mcp_http_client(
            headers={"Authorization": f"Bearer {token}"}
        )
    else:
        client.headers.update({"Authorization": f"Bearer {token}"})

    if owns_client:
        async with client:
            async with streamable_http_client(endpoint, http_client=client) as (
                read_stream,
                write_stream,
            ):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session
    else:
        async with streamable_http_client(endpoint, http_client=client) as (
            read_stream,
            write_stream,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session


async def call_mcp_tool(
    context: AgentContext,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    call_id = uuid4().hex
    event_emitter = context.get("event_emitter")
    if event_emitter is not None:
        await event_emitter(
            {
                "type": "tool_call",
                "call_id": call_id,
                "name": name,
                "arguments": arguments,
                "status": "running",
            }
        )
    try:
        async with _mcp_session(context) as session:
            result = await session.call_tool(
                name,
                arguments={"input": arguments},
            )
    except MCPToolError as error:
        if event_emitter is not None:
            await event_emitter(
                {
                    "type": "tool_call",
                    "call_id": call_id,
                    "name": name,
                    "arguments": arguments,
                    "status": "error",
                    "code": error.code,
                }
            )
        raise
    if result.is_error:
        error_text = next(
            (
                item.text
                for item in result.content
                if isinstance(item, TextContent)
            ),
            "",
        )
        try:
            error_data = json.loads(error_text)
        except json.JSONDecodeError:
            error_data = {}
            start = error_text.find("{")
            end = error_text.rfind("}")
            if start != -1 and end > start:
                try:
                    error_data = json.loads(error_text[start : end + 1])
                except json.JSONDecodeError:
                    error_data = {}
        if not isinstance(error_data, dict):
            error_data = {}
        code = error_data.get("code")
        message = error_data.get("message")
        error = MCPToolError(
            code if isinstance(code, str) else "tool_error",
            message if isinstance(message, str) else (error_text.strip() or "MCP tool request failed."),
        )
        if event_emitter is not None:
            await event_emitter(
                {
                    "type": "tool_call",
                    "call_id": call_id,
                    "name": name,
                    "arguments": arguments,
                    "status": "error",
                    "code": error.code,
                }
            )
        raise error
    if not isinstance(result.structured_content, dict):
        raise MCPToolError("invalid_tool_response", "MCP tool returned no structured output.")
    if event_emitter is not None:
        await event_emitter(
            {
                "type": "tool_call",
                "call_id": call_id,
                "name": name,
                "arguments": arguments,
                "status": "success",
            }
        )
        if name in {"add_to_cart", "view_cart"}:
            await event_emitter(
                {"type": "cart", "cart": result.structured_content}
            )
        elif name == "place_order":
            await event_emitter(
                {"type": "order", "order": result.structured_content}
            )
    return result.structured_content


_FILLER_WORDS = {
    "a",
    "all",
    "an",
    "about",
    "and",
    "any",
    "are",
    "available",
    "breakfast",
    "bring",
    "can",
    "could",
    "dinner",
    "dish",
    "dishes",
    "eggetarian",
    "find",
    "food",
    "for",
    "from",
    "get",
    "give",
    "good",
    "hello",
    "hey",
    "hi",
    "hot",
    "i",
    "id",
    "is",
    "know",
    "items",
    "jain",
    "light",
    "like",
    "only",
    "foods",
    "ordet",
    "list",
    "lunch",
    "me",
    "menu",
    "mild",
    "mirch",
    "mujhe",
    "my",
    "na",
    "nahi",
    "need",
    "nice",
    "non",
    "non-veg",
    "non-vegetarian",
    "nonveg",
    "of",
    "options",
    "order",
    "pehle",
    "plate",
    "plates",
    "please",
    "rupaye",
    "sab",
    "se",
    "show",
    "some",
    "something",
    "spicy",
    "tak",
    "teekha",
    "that",
    "the",
    "tell",
    "today",
    "tomorrow",
    "to",
    "veg",
    "vegetarian",
    "variety",
    "want",
    "what",
    "with",
    "yes",
    "no",
    "okay",
    "ok",
    "sure",
    "would",
    "yaar",
    "you",
    "your",
    "aur",
    "badiya",
    "batao",
    "bhai",
    "bina",
    "chahiye",
    "chatpata",
    "dikhao",
    "do",
    "ek",
    "feeka",
    "haan",
    "haanji",
    "hai",
    "hain",
    "ka",
    "kam",
    "kar",
    "kardo",
    "karo",
    "ke",
    "khana",
    "khane",
    "ki",
    "ko",
    "kuch",
    "kya",
    "lao",
    "masaledar",
    "me",
    "shakahari",
    "s",
}

_HINGLISH_MARKERS = re.compile(
    r"\b(?:mujhe|chahiye|dikhao|batao|lao|kardo|kar\s+do|haan|haanji|nahi|teekha|mirch|"
    r"bina|ke\s+andar|rupaye|kam\s+mirch|shakahari|masaledar|chatpata|feeka|khana|khane|kya\s+hai|sab)\b",
    re.IGNORECASE,
)


def _extract_keywords(text: str) -> list[str]:
    cleaned = text
    for city in known_cities():
        cleaned = re.sub(re.escape(city), " ", cleaned, flags=re.IGNORECASE)
    for cuisine_name in known_cuisines():
        cleaned = re.sub(re.escape(cuisine_name), " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\b(?:no|without|avoid|allergic to|allergy to|bina)\s+[\w ]+(?=,|$)",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(?:under|below|less than|max(?:imum)?|budget(?: of)?)\s*₹?\s*\d+\b"
        r"|\b₹?\s*\d+\s*(?:ke\s+andar|tak|se\s+kam|rupaye)\b"
        r"|\b(?:that\s+)?(?:arrives?|delivered)\s+(?:under|within|in)\s+\d+\s*(?:minutes?|mins?)\b"
        r"|\b(?:under|within|in)\s+\d+\s*(?:minutes?|mins?)\b"
        r"|\b(?:make it|for|order|add)\s+(?:one|two|three|four|five|six|ek|do|teen|char|paanch|\d{1,2})\b"
        r"|\b(?:ek|do|teen|char|paanch)\s+(?:plate|plates|piece|pieces|order|orders)\b"
        r"|\b(?:i am|i'm|main)\s+(?:a\s+)?(?:vegetarian|veg|non[- ]?vegetarian|eggetarian|shakahari)\b",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"[^\w\s-]", " ", cleaned)
    tokens = [
        token
        for token in cleaned.casefold().split()
        if token and not token.isdigit() and token not in _FILLER_WORDS
    ]
    return tokens[:12]


def _safe_fallback_intent(
    text: str,
    profile: dict[str, Any],
    constraints: dict[str, Any],
) -> IntentExtraction:
    fallback = _extract_deterministically(text, profile, constraints)
    if fallback.intent not in {"smalltalk", "search", "clarify"}:
        fallback.intent = "search" if fallback.query_keywords else "clarify"
        fallback.selection_index = None
        fallback.is_affirmative = False
        fallback.is_negative = False
        fallback.show_menu = False
    fallback.wants_recommendation = False
    return fallback


def _extract_deterministically(
    text: str,
    profile: dict[str, Any],
    constraints: dict[str, Any],
) -> IntentExtraction:
    normalized = text.casefold()
    if _SMALLTALK_PATTERN.fullmatch(text):
        return IntentExtraction(
            intent="smalltalk",
            language="hinglish" if _HINGLISH_MARKERS.search(normalized) else "en",
        )
    result: dict[str, Any] = {}
    explicit_city = _explicit_city(text)
    if explicit_city is not None:
        result["city"] = explicit_city
    if "jain" in normalized:
        result["requested_diet"] = "jain"
    elif "eggetarian" in normalized:
        result["requested_diet"] = "eggetarian"
    elif re.search(r"\bnon[- ]?veg(?:etarian)?\b", normalized):
        result["requested_diet"] = "nonveg"
    elif re.search(r"\bvegetarian\b|\bveg\b|\bshakahari\b", normalized):
        result["requested_diet"] = "veg"

    if _HINGLISH_MARKERS.search(normalized):
        result["language"] = "hinglish"

    cuisine = next(
        (
            value
            for value in known_cuisines()
            if value.casefold() in normalized
        ),
        None,
    )
    if cuisine:
        result["cuisine"] = cuisine

    additional_allergens = []
    for allergen in sorted(DATASET_ALLERGENS):
        label = allergen.replace("_", " ")
        variants = [re.escape(label)]
        if label.endswith("y"):
            variants.append(re.escape(label[:-1] + "ies"))
        else:
            variants.append(re.escape(label + "s"))
        if allergen == "tree_nut":
            variants.extend((r"tree nuts?", r"nuts?"))
        if re.search(
            rf"\b(?:no|without|avoid|allergic to|allergy to|bina)\s+(?:\w+\s+)?(?:{'|'.join(variants)})\b",
            normalized,
        ):
            additional_allergens.append(allergen)
    result["additional_allergens"] = additional_allergens

    budget = re.search(
        r"\b(?:under|below|less than|max(?:imum)?|budget(?: of)?)\s*₹?\s*(\d{2,6})\b"
        r"|₹\s*(\d{2,6})\b|\brs\.?\s*(\d{2,6})\b"
        r"|\b(\d{2,6})\s*(?:ke\s+andar|tak|se\s+kam|rupaye)\b",
        normalized,
    )
    if budget:
        result["budget_limit"] = int(next(value for value in budget.groups() if value))
    eta = re.search(
        r"\b(?:under|within|in)\s+(\d{1,3})\s*(?:minutes?|mins?)\b",
        normalized,
    )
    if eta:
        result["max_eta_minutes"] = int(eta.group(1))

    quantity = re.search(
        r"\b(?:make it|for|order|add)\s+(one|two|three|four|five|six|ek|do|teen|char|paanch|\d{1,2})\b"
        r"|\b(ek|do|teen|char|paanch|\d{1,2})\s+(?:orders?|servings?|portions?|plates?|pieces?)\b",
        normalized,
    )
    if quantity:
        value = next(value for value in quantity.groups() if value)
        result["quantity"] = {
            "one": 1,
            "ek": 1,
            "two": 2,
            "do": 2,
            "three": 3,
            "teen": 3,
            "four": 4,
            "char": 4,
            "five": 5,
            "paanch": 5,
            "six": 6,
        }.get(value, int(value) if value.isdigit() else 1)

    if re.search(r"\b(?:mild|less spicy|not spicy|kam\s+mirch|kam\s+teekha|feeka)\b", normalized):
        result["max_spice_level"] = 2
    elif re.search(r"\bspicy\b|\bhot\b|\bteekha\b|\bchatpata\b|\bmasaledar\b", normalized):
        result["min_spice_level"] = 3

    affirm = bool(_YES_PATTERN.fullmatch(normalized))
    negative = bool(
        re.fullmatch(
            r"\s*(?:no|no thanks|cancel|don't place it|nahi|na|mat karo|cancel karo)\s*",
            normalized,
        )
    )
    result["is_affirmative"] = affirm
    result["is_negative"] = negative

    if result.get("requested_diet") == "nonveg":
        result["veg_filter"] = False
    elif result.get("requested_diet") in {"veg", "jain"}:
        result["veg_filter"] = True

    keywords = _extract_keywords(text)
    is_menu_request = bool(
        re.search(
            r"\b(?:menu|variety|options|list|available|kya\s+hai|sab\s+dikhao|show\s+(?:me\s+)?(?:all|dishes|items|options))\b",
            normalized,
        )
    )
    is_keyword_browse = bool(
        re.search(r"\b(?:variety|menu|options)\b", normalized)
        and (keywords or cuisine)
    )
    is_edit = bool(
        re.search(r"\b(?:make it\s+\w+|less spicy|milder|remove\b|change\b)\b", normalized)
    )
    is_select = bool(
        re.fullmatch(r"\s*(?:option\s*)?#?[1-5]\s*", normalized)
        or re.search(r"\b(?:first|second|third|fourth|fifth)\s+(?:one|dish|item|option)?\b", normalized)
    )
    is_vague = bool(re.search(r"\bsomething\s+(?:nice|good|new|different)\b", normalized))

    if negative:
        result["intent"] = "decline"
    elif affirm:
        result["intent"] = "confirm"
    elif is_edit:
        result["intent"] = "edit_cart"
    elif is_select:
        result["intent"] = "select_dish"
    elif is_keyword_browse:
        result["intent"] = "search"
        result["show_menu"] = False
        if not keywords and cuisine:
            keywords = _extract_keywords(cuisine) or [cuisine.casefold()]
        result["cuisine"] = None
    elif is_menu_request:
        result["intent"] = "search"
        result["show_menu"] = True
        keywords = []
    elif result.get("requested_diet") and not keywords:
        result["intent"] = "search"
        result["show_menu"] = True
    elif is_vague:
        result["intent"] = "clarify"
        keywords = []
    elif (
        keywords
        or result.get("cuisine")
        or result.get("min_spice_level")
        or result.get("max_spice_level")
        or result.get("budget_limit")
        or result.get("max_eta_minutes")
        or result.get("veg_filter") is not None
    ):
        result["intent"] = "search"
    else:
        result["intent"] = "clarify"

    if keywords:
        result["query_keywords"] = keywords
        result["item_query"] = " ".join(keywords)[:120]
    if is_select:
        selection = re.search(r"\b([1-5])\b", normalized)
        if selection:
            result["selection_index"] = int(selection.group(1))
        else:
            ordinal = next(
                word
                for word in ("first", "second", "third", "fourth", "fifth")
                if re.search(rf"\b{word}\b", normalized)
            )
            result["selection_index"] = {
                "first": 1,
                "second": 2,
                "third": 3,
                "fourth": 4,
                "fifth": 5,
            }[ordinal]

    if (
        re.search(r"\b(?:dessert|dinner|lunch|breakfast|spicy|hot|chinese|south indian)\b", normalized)
        and not is_vague
        and not is_menu_request
    ):
        result["wants_recommendation"] = True
    if keywords:
        result["wants_recommendation"] = False
    if (
        result["intent"] in {"edit_cart", "confirm"}
        and result.get("item_query") is None
        and constraints.get("item_query")
    ):
        result["item_query"] = constraints["item_query"]
    if result.get("city") is None:
        result["city"] = constraints.get("city") or profile.get("city")
    return IntentExtraction.model_validate(result)


async def parse_intent(
    state: AgentState,
    runtime: Runtime[AgentContext],
) -> dict[str, Any]:
    text = state.get("user_message", "")
    profile = state.get("profile", {})
    constraints = state.get("constraints", {})
    if has_posted_password(text):
        return {
            "user_message": "[password omitted]",
            "answer": "Please change that password immediately. I can't handle passwords in chat.",
            "resume_action": "reply",
        }
    requested_field = _requested_profile_field_change(text)
    if requested_field is not None:
        answer = (
            "I can't change profile settings in chat."
            if requested_field == "profile settings"
            else f"I can't change the `{requested_field}` field in chat."
        )
        return {
            "answer": answer,
            "resume_action": "reply",
        }
    diet_answer = _answer_diet_question(text, state.get("last_options", []))
    if diet_answer is not None:
        return {
            "answer": diet_answer,
            "resume_action": "reply",
        }
    if _SMALLTALK_PATTERN.fullmatch(text):
        return {
            "intent": IntentExtraction(intent="smalltalk").model_dump(),
            "answer": "Hi! I can help you find a dish or browse the menu.",
            "last_options": [],
            "selected_option": None,
            "resume_action": "reply",
        }
    parser = runtime.context.get("intent_parser")
    if parser is not None:
        extraction = parser(text, profile)
        if asyncio.iscoroutine(extraction):
            extraction = await extraction
        intent = IntentExtraction.model_validate(extraction)
    elif (
        runtime.context.get("use_llm", True)
        and runtime.context.get("mcp_token")
        and settings.groq_api_key is not None
    ):
        request = json.dumps(
            {"message": text, "profile": profile, "prior_constraints": constraints},
            ensure_ascii=False,
        )
        callbacks = runtime.context.get("llm_callbacks")
        try:
            model = build_intent_extractor(get_intent_model())
            if callbacks:
                model = model.with_config({"callbacks": callbacks})
            extraction = await asyncio.to_thread(
                model.invoke,
                [
                    SystemMessage(content=SYSTEM_PROMPT),
                    HumanMessage(content=request),
                ],
            )
            intent = IntentExtraction.model_validate(extraction)
        except Exception as exc:
            error_body = getattr(exc, "body", None) or getattr(exc, "message", None)
            _LOGGER.warning(
                "LLM intent extraction failed (%s); response=%s; using safe fallback.",
                type(exc).__name__,
                error_body or str(exc),
            )
            intent = _safe_fallback_intent(text, profile, constraints)
    else:
        intent = _extract_deterministically(text, profile, constraints)

    if intent.intent in {"clarify", "search"}:
        deterministic = _extract_deterministically(text, profile, constraints)
        if (
            deterministic.intent == "search"
            and deterministic.query_keywords
            and (intent.intent == "clarify" or not intent.query_keywords)
        ):
            intent = deterministic

    normalized = text.casefold().strip()
    browse_modifier = bool(
        re.search(r"\b(?:variety|menu|options)\b", normalized)
    )
    browse_keywords = _extract_keywords(text)
    if browse_modifier:
        browse_keywords = [
            token
            for token in re.findall(r"[a-z0-9-]+", normalized)
            if token not in _FILLER_WORDS
        ]
        if not browse_keywords and intent.cuisine:
            browse_keywords = _extract_keywords(intent.cuisine) or [intent.cuisine.casefold()]
    keyword_browse = browse_modifier and bool(browse_keywords)
    explicit_city = _explicit_city(text)
    if explicit_city is not None:
        intent.city = explicit_city
    elif isinstance(intent.city, str) and intent.city.casefold() in {
        "egg",
        "eggetarian",
        "jain",
        "non",
        "non veg",
        "non-veg",
        "nonveg",
        "nonvegetarian",
        "non-vegetarian",
        "shakahari",
        "veg",
        "vegetarian",
    }:
        intent.city = None
    if keyword_browse:
        intent.intent = "search"
        intent.show_menu = False
        intent.query_keywords = browse_keywords
        intent.item_query = " ".join(browse_keywords)[:120]
        intent.cuisine = None
    elif browse_modifier:
        intent.intent = "search"
        intent.show_menu = True
        intent.query_keywords = []
        intent.item_query = None
    if re.search(r"\bsomething\s+(?:nice|good|new|different)\b", normalized):
        intent.intent = "clarify"
        intent.query_keywords = []
        intent.item_query = None
        intent.wants_recommendation = False
    if intent.query_keywords and not intent.item_query:
        intent.item_query = " ".join(intent.query_keywords)[:120]
    if intent.intent == "search" and not intent.show_menu:
        intent.query_keywords = (
            browse_keywords if keyword_browse else _extract_keywords(text)
        )
        intent.item_query = " ".join(intent.query_keywords)[:120] or None
    if intent.veg_filter is None and intent.requested_diet == "nonveg":
        intent.veg_filter = False
    elif intent.veg_filter is None and intent.requested_diet in {"veg", "jain"}:
        intent.veg_filter = True

    existing = dict(constraints)
    if intent.intent == "clarify" or intent.show_menu:
        existing.pop("item_query", None)
    values = intent.model_dump(exclude_none=True)
    for field, value in values.items():
        if field == "additional_allergens":
            existing[field] = sorted(
                set(existing.get(field, [])) | set(value)
            )
        elif field in {"requested_diet", "veg_filter"}:
            existing[field] = value
        elif field not in {
            "is_affirmative",
            "is_negative",
            "intent",
            "query_keywords",
            "selection_index",
            "show_menu",
            "language",
            "wants_recommendation",
            "requested_diet",
            "veg_filter",
        }:
            existing[field] = value
    if keyword_browse:
        existing.pop("cuisine", None)
        if intent.budget_limit is None:
            existing.pop("budget_limit", None)
        for field in (
            "max_eta_minutes",
            "min_spice_level",
            "max_spice_level",
        ):
            if getattr(intent, field) is None:
                existing.pop(field, None)
        if intent.requested_diet is None and intent.veg_filter is None:
            existing.pop("requested_diet", None)
            existing.pop("veg_filter", None)
        if not intent.additional_allergens:
            existing["additional_allergens"] = []
    if re.search(r"\b(?:mild|less spicy|not spicy|milder)\b", normalized):
        existing.pop("min_spice_level", None)
    existing.setdefault("city", profile.get("city"))
    existing.setdefault("additional_allergens", [])
    return {
        "intent": intent.model_dump(),
        "constraints": existing,
        "last_options": (
            state.get("last_options", []) if intent.intent == "select_dish" else []
        ),
        "selected_option": (
            state.get("selected_option") if intent.intent == "edit_cart" else None
        ),
        "answer": "",
        "resume_action": None,
    }


def slot_check(state: AgentState) -> dict[str, Any]:
    if state.get("resume_action") == "reply" and state.get("answer"):
        return {"resume_action": "reply"}
    intent = state.get("intent", {})
    constraints = state.get("constraints", {})
    profile = state.get("profile", {})
    selected_option = state.get("selected_option")
    message = state.get("user_message", "").casefold()
    intent_type = intent.get("intent", "search")

    if intent_type in {"smalltalk", "confirm", "decline"}:
        return {"resume_action": "reply"}
    city = constraints.get("city") or profile.get("city")
    if not city:
        return {
            "answer": "Which city should I search in?",
            "resume_action": "reply",
        }
    if not isinstance(city, str) or city.casefold() not in {
        supported.casefold() for supported in SUPPORTED_CITIES
    }:
        return {
            "answer": (
                f"{city!s} isn't supported. Available cities: {_SUPPORTED_CITIES_TEXT}."
            ),
            "resume_action": "reply",
        }
    is_quantity_edit = bool(re.search(r"\bmake it two\b|\bmake it \d+\b", message))
    is_spice_edit = "less spicy" in message or "milder" in message
    if is_quantity_edit and not selected_option:
        return {
            "answer": "Which item would you like me to make two?",
            "resume_action": "reply",
        }
    if is_spice_edit and not selected_option:
        return {
            "answer": "Which dish would you like me to make less spicy?",
            "resume_action": "reply",
        }
    if intent_type == "clarify":
        return {
            "answer": "What kind of food or dish are you in the mood for?",
            "resume_action": "reply",
        }
    if (
        intent_type == "search"
        and not intent.get("query_keywords")
        and not intent.get("item_query")
        and not intent.get("show_menu")
        and not intent.get("wants_recommendation")
    ):
        return {
            "answer": "What kind of food or dish are you in the mood for?",
            "resume_action": "reply",
        }
    return {
        "resume_action": "act",
        "constraints": {**constraints, "city": city},
    }


_YES_PATTERN = re.compile(
    r"\s*(?:yes(?:\s*[, ]\s*(?:please|place(?:\s+(?:the|this))?(?:\s+order|\s+it)?|confirm(?:\s+order)?|go\s+ahead))?"
    r"|confirm(?:\s+order)?"
    r"|place(?:\s+(?:the|this))?\s+order"
    r"|haan(?:ji)?|ha|theek\s+hai|kardo|kar\s+do)"
    r"(?:\s+[A-Za-z0-9_-]{43})?[.!]*\s*",
    re.IGNORECASE,
)


def _extract_confirmation_id_from_text(message: str) -> str | None:
    match = re.search(r"\b([A-Za-z0-9_-]{43})\b", message)
    return match.group(1) if match else None


def _is_explicit_yes(response: object, confirmation_id: str) -> bool:
    if not isinstance(response, dict):
        return False
    message = response.get("message")
    if not isinstance(message, str) or _YES_PATTERN.fullmatch(message) is None:
        return False
    provided_id = response.get("confirmation_id")
    if provided_id is None:
        provided_id = _extract_confirmation_id_from_text(message)
    return provided_id == confirmation_id


def _is_explicit_no(response: object) -> bool:
    if not isinstance(response, dict):
        return False
    message = response.get("message")
    return isinstance(message, str) and re.fullmatch(
        r"\s*(?:no|no thanks|cancel|don't place it|nahi|na|mat karo|cancel karo)\s*",
        message,
        re.I,
    ) is not None


def _is_edit_request(response: object) -> bool:
    if not isinstance(response, dict):
        return False
    message = response.get("message")
    return isinstance(message, str) and bool(
        re.search(r"\b(?:make it|less spicy|milder|swap|change)\b", message, re.I)
    )


def pending_confirmation_action(
    message: str,
) -> Literal["yes", "no", "edit", "new"]:
    response = {"message": message}
    if _YES_PATTERN.fullmatch(message) is not None:
        return "yes"
    if _is_explicit_no(response):
        return "no"
    if _is_edit_request(response):
        return "edit"
    return "new"


def _is_generic_change_request(response: object) -> bool:
    if not isinstance(response, dict):
        return False
    message = response.get("message")
    return isinstance(message, str) and message.strip().casefold() in {
        "change",
        "change it",
    }


async def _emit_text_tokens(context: AgentContext, text: str) -> None:
    event_emitter = context.get("event_emitter")
    if event_emitter is None:
        return
    for token in re.findall(r"\S+\s*", text):
        await event_emitter({"type": "token", "text": token})
        await asyncio.sleep(0)


def _option_from_result(item: dict[str, Any]) -> dict[str, Any]:
    dish = item["dish"]
    restaurant = item["restaurant"]
    return {
        "dish_id": dish["id"],
        "name_untrusted": dish["name_untrusted"],
        "spice_level": dish["spice_level"],
        "restaurant_id": restaurant["id"],
        "restaurant_name_untrusted": restaurant["name_untrusted"],
        "veg_type": dish.get("veg_type"),
        "price": dish["price"],
        "eta_minutes": item.get("eta_minutes"),
    }


def _select_from_last_options(
    message: str,
    last_options: list[dict[str, Any]],
    selection_index: int | None = None,
) -> dict[str, Any] | None:
    if not last_options:
        return None
    if selection_index is not None:
        idx = selection_index - 1
        return last_options[idx] if 0 <= idx < len(last_options) else None
    ordinal_map = {
        "first": 1,
        "second": 2,
        "third": 3,
        "fourth": 4,
        "fifth": 5,
    }
    match = re.search(r"\b(?:option\s*)?#?([1-5])\b", message)
    if match:
        idx = int(match.group(1)) - 1
        return last_options[idx] if 0 <= idx < len(last_options) else None
    for word, pos in ordinal_map.items():
        if re.search(rf"\b{word}\b", message):
            idx = pos - 1
            return last_options[idx] if 0 <= idx < len(last_options) else None
    return None


def _search_filter_summary(
    city: str,
    profile: dict[str, Any],
    constraints: dict[str, Any],
    veg_filter: bool | None,
    budget_limit: int | None,
) -> str:
    filters = []
    diet = constraints.get("requested_diet") or profile.get("diet")
    if diet == "jain":
        filters.append("Jain")
    elif veg_filter is True:
        filters.append("Veg")
    elif veg_filter is False:
        filters.append("Non-veg")
    elif diet == "eggetarian":
        filters.append("Eggetarian")
    if budget_limit is not None:
        filters.append(f"under ₹{budget_limit}")
    if constraints.get("max_eta_minutes") is not None:
        filters.append(f"within {constraints['max_eta_minutes']} min")
    if constraints.get("min_spice_level") is not None:
        filters.append(f"spice level {constraints['min_spice_level']}+")
    if constraints.get("max_spice_level") is not None:
        filters.append(f"spice level up to {constraints['max_spice_level']}")
    cuisine = constraints.get("cuisine")
    if isinstance(cuisine, str) and cuisine:
        filters.append(cuisine)
    filters.append(city)
    return "Applied filters: " + ", ".join(filters)


async def _emit_selection_error(
    context: AgentContext,
    code: str,
    message: str,
) -> None:
    event_emitter = context.get("event_emitter")
    if event_emitter is not None:
        await event_emitter(
            {
                "type": "tool_call",
                "call_id": uuid4().hex,
                "name": "add_to_cart",
                "arguments": {},
                "status": "error",
                "code": code,
            }
        )
    _LOGGER.info("Blocked agent cart action: %s (%s)", code, message)


async def act_node(
    state: AgentState,
    runtime: Runtime[AgentContext],
) -> dict[str, Any]:
    constraints = state.get("constraints", {})
    intent = state.get("intent", {})
    profile = state.get("profile", {})
    last_options = state.get("last_options", [])
    selected_option = state.get("selected_option")
    intent_type = intent.get("intent", "search")
    if intent_type not in {"search", "select_dish", "edit_cart"}:
        return {
            "answer": "What kind of food or dish are you in the mood for?",
            "resume_action": "reply",
        }
    city = constraints.get("city") or profile.get("city")
    if not isinstance(city, str) or not city:
        raise ValueError("A city is required before searching.")
    latitude, longitude = city_coordinates(city)

    message = state.get("user_message", "").casefold()
    is_quantity_edit = bool(re.search(r"\bmake it two\b|\bmake it \d+\b", message))
    is_spice_edit = "less spicy" in message or "milder" in message
    if intent_type == "select_dish" and not last_options:
        await _emit_selection_error(
            runtime.context,
            "selection_required",
            "Search and choose a numbered dish before adding it.",
        )
        return {
            "answer": "Search for a dish first, then choose its numbered option.",
            "resume_action": "reply",
        }
    if intent_type == "edit_cart" and not selected_option:
        await _emit_selection_error(
            runtime.context,
            "selection_required",
            "Choose a dish before changing the cart.",
        )
        return {
            "answer": "Choose a dish from a recent result before changing the cart.",
            "resume_action": "reply",
        }
    if intent_type == "edit_cart" and not (is_quantity_edit or is_spice_edit):
        return {
            "answer": "I can change a selected dish's quantity or spice level.",
            "resume_action": "reply",
        }
    replace_dish_id: str | None = None
    keywords = intent.get("query_keywords") or []
    search_query = " ".join(keywords) if keywords else constraints.get("item_query")
    if intent.get("show_menu"):
        search_query = constraints.get("cuisine") or None
    max_spice_level = constraints.get("max_spice_level")
    quantity = intent.get("quantity") or constraints.get("quantity") or 1
    if (is_quantity_edit or is_spice_edit) and (selected_option or last_options):
        current = selected_option or last_options[0]
        replace_dish_id = current["dish_id"]
        if is_quantity_edit:
            quantity = intent.get("quantity") or 2
        if is_spice_edit:
            current_spice = current.get("spice_level")
            if not isinstance(current_spice, int) or current_spice <= 1:
                return {
                    "answer": "This dish is already at the lowest spice level. Would you like a different dish?",
                    "resume_action": "reply",
                }
            max_spice_level = min(
                current_spice - 1,
                max_spice_level
                if isinstance(max_spice_level, int)
                else current_spice - 1,
            )
            search_query = current.get("name_untrusted")

    budget_caps = [
        value
        for value in (profile.get("budget"), constraints.get("budget_limit"))
        if isinstance(value, int) and not isinstance(value, bool)
    ]
    effective_budget = min(budget_caps) if budget_caps else None
    veg_filter = intent.get("veg_filter")
    if not isinstance(veg_filter, bool):
        veg_filter = constraints.get("veg_filter")
    requested_diet = intent.get("requested_diet") or constraints.get("requested_diet")
    veg_arg = (
        veg_filter
        if isinstance(veg_filter, bool)
        else (
            True
            if requested_diet in {"veg", "jain"}
            else False
            if requested_diet == "nonveg"
            or (profile.get("diet") == "nonveg" and not search_query)
            else None
        )
    )
    search_args: dict[str, Any] = {
        "query": search_query if isinstance(search_query, str) and search_query else None,
        "city": city,
        "cuisine": constraints.get("cuisine"),
        "restaurant_id": (
            (selected_option or last_options[0])["restaurant_id"]
            if is_spice_edit and (selected_option or last_options)
            else None
        ),
        "veg": veg_arg,
        "max_price": (
            effective_budget // quantity
            if effective_budget is not None
            else None
        ),
        "max_eta_minutes": constraints.get("max_eta_minutes"),
        "min_spice_level": constraints.get("min_spice_level"),
        "max_spice_level": max_spice_level,
        "additional_allergens": constraints.get("additional_allergens", []),
        "user_lat": latitude,
        "user_lng": longitude,
    }
    filter_summary = _search_filter_summary(
        city,
        profile,
        constraints,
        veg_arg,
        effective_budget,
    )
    if intent_type == "select_dish":
        chosen = _select_from_last_options(
            message,
            last_options,
            intent.get("selection_index"),
        )
        if chosen is None:
            await _emit_selection_error(
                runtime.context,
                "selection_required",
                "Choose a valid numbered dish from the latest search results.",
            )
            return {
                "answer": "Which option number from the list would you like?",
                "resume_action": "reply",
            }
        options = [
            {
                "dish": {
                    "id": chosen["dish_id"],
                    "name_untrusted": chosen["name_untrusted"],
                    "spice_level": chosen["spice_level"],
                    "price": chosen["price"],
                },
                "restaurant": {
                    "id": chosen["restaurant_id"],
                    "name_untrusted": chosen["restaurant_name_untrusted"],
                },
                "eta_minutes": chosen.get("eta_minutes"),
            }
        ]
    elif is_quantity_edit and replace_dish_id:
        current = selected_option or last_options[0]
        options = [
            {
                "dish": {
                    "id": current["dish_id"],
                    "name_untrusted": current["name_untrusted"],
                    "spice_level": current["spice_level"],
                    "price": current["price"],
                },
                "restaurant": {
                    "id": current["restaurant_id"],
                    "name_untrusted": current["restaurant_name_untrusted"],
                },
            }
        ]
    else:
        try:
            search_result = await call_mcp_tool(
                runtime.context,
                "search_restaurants",
                search_args,
            )
        except MCPToolError as error:
            return {
                "answer": f"I couldn't search safely ({error.code}: {error}). Please adjust your request.",
                "resume_action": "reply",
            }
        options = search_result.get("results", [])

    is_hinglish = intent.get("language") == "hinglish"

    if not options:
        requested_diet = intent.get("requested_diet")
        diet = profile.get("diet")
        if (
            intent.get("veg_filter") is False
            and requested_diet == "nonveg"
            and isinstance(diet, str)
            and diet.casefold() in {"veg", "jain", "eggetarian"}
        ):
            return {
                "answer": (
                    f"{_diet_profile_text(profile)} "
                    "This request conflicts with your diet (reason: diet_conflict)."
                ),
                "resume_action": "reply",
            }
        search_name = search_query or "that dish"
        return {
            "answer": (
                f"{filter_summary}. Mujhe '{search_name}' nahi mila."
                if is_hinglish
                else f"{filter_summary}. I couldn't find '{search_name}'."
            ),
            "resume_action": "reply",
        }

    if intent_type == "search":
        top_options = options[:5]
        lines = []
        for idx, item in enumerate(top_options, start=1):
            dish_item = item["dish"]
            rest_item = item["restaurant"]
            eta_value = item.get("eta_minutes")
            eta_part = f", ETA {eta_value} min" if eta_value is not None else ""
            veg_label = _diet_label(dish_item.get("veg_type"))
            diet_part = veg_label or "Diet label unavailable"
            lines.append(
                f"{idx}. {dish_item['name_untrusted']} "
                f"({diet_part}) from {rest_item['name_untrusted']} "
                f"- ₹{dish_item['price']}{eta_part}"
            )
        header = "Yeh options available hain:\n" if is_hinglish else "Here are available options:\n"
        menu_text = f"{filter_summary}\n{header}" + "\n".join(lines)
        return {
            "last_options": [_option_from_result(item) for item in top_options],
            "selected_option": None,
            "answer": menu_text,
            "resume_action": "reply",
        }

    selected = options[0]
    dish = selected["dish"]
    restaurant = selected["restaurant"]
    additional_allergens = constraints.get("additional_allergens", [])
    try:
        preview_arguments = {
            "user_lat": latitude,
            "user_lng": longitude,
        }
        if effective_budget is not None:
            preview_arguments["budget_limit"] = effective_budget
        cart = await call_mcp_tool(
            runtime.context,
            "add_to_cart",
            {
                "dish_id": dish["id"],
                "quantity": quantity,
                "replace_dish_id": replace_dish_id,
                "additional_allergens": additional_allergens,
            },
        )
        preview = await call_mcp_tool(
            runtime.context,
            "preview_order",
            preview_arguments,
        )
    except MCPToolError as error:
        if error.code in {"diet_conflict", "allergen_conflict"}:
            return {
                "answer": (
                    f"{_diet_profile_text(profile)} "
                    f"I couldn't add that dish (reason: {error.code})."
                ),
                "resume_action": "reply",
            }
        return {
            "answer": f"I couldn't prepare that order ({error.code}: {error}).",
            "resume_action": "reply",
        }

    confirmation_id = preview.get("confirmation_id")
    if not isinstance(confirmation_id, str) or not confirmation_id.strip():
        return {
            "answer": "I couldn't prepare that order (preview_unavailable: Order preview returned no confirmation ID).",
            "resume_action": "reply",
        }
    preview_text = preview.get("preview_text")
    if not isinstance(preview_text, str) or not preview_text.strip():
        return {
            "answer": "I couldn't prepare that order because the server returned no verified preview.",
            "resume_action": "reply",
        }

    option = _option_from_result(selected)
    pending = {
        "confirmation_id": confirmation_id,
        "items": preview["items"],
        "subtotal": preview["subtotal"],
        "delivery_fee": preview["delivery_fee"],
        "total": preview["total"],
        "eta_minutes": preview["eta_minutes"],
        "expires_at": preview["expires_at"],
        "requires_reconfirmation": preview["requires_reconfirmation"],
        "preview_text": preview_text,
        "dish_name_untrusted": dish["name_untrusted"],
        "restaurant_name_untrusted": restaurant["name_untrusted"],
        "quantity": quantity,
        "budget_limit": effective_budget,
    }
    confirmation_text = f"{preview_text}\nReply yes to place this order."
    if preview["requires_reconfirmation"]:
        confirmation_text += (
            "\nThis order exceeds ₹2,000. After your first yes, I will ask for "
            "one more confirmation."
        )
    await _emit_text_tokens(runtime.context, confirmation_text)
    return {
        "cart_id": cart["id"],
        "selected_option": option,
        "pending_confirmation": pending,
        "confirmation_response": None,
        "high_value_confirmed": False,
        "answer": confirmation_text,
        "resume_action": "confirm",
    }


def confirm(state: AgentState) -> dict[str, Any]:
    pending = state.get("pending_confirmation")
    if not pending:
        return {
            "answer": "There is no pending order to confirm.",
            "resume_action": "reply",
        }
    confirmation_id = pending["confirmation_id"]
    first_response = interrupt(
        {
            "stage": "order",
            "preview": pending,
        },
    )
    if not _is_explicit_yes(first_response, confirmation_id):
        if _is_edit_request(first_response):
            if _is_generic_change_request(first_response):
                return {
                    "pending_confirmation": None,
                    "confirmation_response": None,
                    "answer": "Sure. What would you like to change?",
                    "resume_action": "reply",
                }
            return {
                "user_message": first_response.get("message", ""),
                "pending_confirmation": None,
                "confirmation_response": None,
                "resume_action": "edit",
            }
        return {
            "pending_confirmation": None,
            "confirmation_response": first_response,
            "high_value_confirmed": False,
            "answer": (
                "Okay, I won't place the order."
                if _is_explicit_no(first_response)
                else "I did not place the order because the confirmation ID did not match the preview."
            ),
            "resume_action": "reply",
        }

    if pending.get("requires_reconfirmation"):
        second_response = interrupt(
            {
                "stage": "high_value_reconfirm",
                "preview": pending,
                "message": "This order exceeds ₹2,000. Confirm once more to place it.",
            },
        )
        if not _is_explicit_yes(second_response, confirmation_id):
            if _is_edit_request(second_response):
                if _is_generic_change_request(second_response):
                    return {
                        "pending_confirmation": None,
                        "confirmation_response": None,
                        "answer": "Sure. What would you like to change?",
                        "resume_action": "reply",
                    }
                return {
                    "user_message": second_response.get("message", ""),
                    "pending_confirmation": None,
                    "confirmation_response": None,
                    "resume_action": "edit",
                }
            return {
                "pending_confirmation": None,
                "confirmation_response": second_response,
                "high_value_confirmed": False,
                "answer": (
                    "Okay, I won't place the order."
                    if _is_explicit_no(second_response)
                    else "I did not place the order because the second confirmation did not match."
                ),
                "resume_action": "reply",
            }
        return {
            "confirmation_response": second_response,
            "high_value_confirmed": True,
            "resume_action": "place",
        }
    return {
        "confirmation_response": first_response,
        "high_value_confirmed": False,
        "resume_action": "place",
    }


async def place(
    state: AgentState,
    runtime: Runtime[AgentContext],
) -> dict[str, Any]:
    pending = state.get("pending_confirmation")
    response = state.get("confirmation_response")
    if not pending or not _is_explicit_yes(response, pending["confirmation_id"]):
        return {
            "answer": "I did not place the order because the confirmation was not valid.",
            "pending_confirmation": None,
            "resume_action": "reply",
        }
    requires_reconfirmation = bool(pending.get("requires_reconfirmation"))
    if requires_reconfirmation and not state.get("high_value_confirmed"):
        return {
            "answer": "I did not place the high-value order because the second confirmation was missing.",
            "pending_confirmation": None,
            "resume_action": "reply",
        }
    try:
        order = await call_mcp_tool(
            runtime.context,
            "place_order",
            {
                "confirmation_id": pending["confirmation_id"],
                "confirm_high_value": requires_reconfirmation
                and bool(state.get("high_value_confirmed")),
            },
        )
    except MCPToolError as error:
        return {
            "answer": f"I couldn't place the order ({error.code}). Please create a fresh preview.",
            "pending_confirmation": None,
            "resume_action": "reply",
        }
    try:
        await call_mcp_tool(runtime.context, "view_cart", {})
    except MCPToolError as error:
        return {
            "answer": f"Order placed, but I couldn't refresh the cart ({error.code}).",
            "placed_order": order,
            "pending_confirmation": None,
            "resume_action": "reply",
        }
    return {
        "placed_order": order,
        "pending_confirmation": None,
        "answer": f"Order placed. Your order ID is {order['id']}.",
        "resume_action": "reply",
    }


async def reply(
    state: AgentState,
    runtime: Runtime[AgentContext],
) -> dict[str, Any]:
    answer = state.get("answer", "")
    history = list(state.get("messages", []))
    if answer:
        history.append(answer)
        await _emit_text_tokens(runtime.context, answer)
    return {"messages": history}


def route_after_slots(state: AgentState) -> str:
    return "act" if state.get("resume_action") == "act" else "reply"


def route_after_act(state: AgentState) -> str:
    return "confirm" if state.get("resume_action") == "confirm" else "reply"


def route_after_confirm(state: AgentState) -> str:
    action = state.get("resume_action")
    if action == "place":
        return "place"
    if action == "edit":
        return "parse_intent"
    return "reply"