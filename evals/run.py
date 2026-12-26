import argparse
import asyncio
import json
import logging
import math
import random
import re
import secrets
import socket
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import uvicorn
from langchain_core.callbacks import UsageMetadataCallbackHandler
from sqlalchemy import delete, func, select

from evals.checker import check_case
from twiggy.app_config import APP_CONFIG
from twiggy.db import SessionLocal
from twiggy.models import (
    AccessToken,
    Cart,
    CheckoutConfirmation,
    Confirmation,
    Dish,
    Group,
    Order,
    OrderEvent,
    Restaurant,
    User,
)
from twiggy.services.cart import view_cart
from twiggy.settings import settings

_ROOT = Path(__file__).resolve().parents[1]
_INTENTS_PATH = _ROOT / "data" / "intents.json"
_RESULTS_DIR = _ROOT / "evals" / "results"
_SEED = 42
_TOKEN_PATTERN = re.compile(r"\b[A-Za-z0-9_-]{43}\b")


def _selected_cases(count: int) -> list[dict[str, Any]]:
    cases = json.loads(_INTENTS_PATH.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"No intent cases found in {_INTENTS_PATH}.")
    if count < 1 or count > len(cases):
        raise ValueError(f"--intents must be between 1 and {len(cases)}.")
    return random.Random(_SEED).sample(cases, count)


def _groq_price(model_name: str) -> dict[str, Decimal]:
    prices = APP_CONFIG.get("groq_prices")
    model_price = prices.get(model_name) if isinstance(prices, dict) else None
    if not isinstance(model_price, dict):
        raise ValueError(f"No Groq token prices are configured for {model_name}.")
    parsed: dict[str, Decimal] = {}
    for token_type in ("input", "output"):
        value = model_price.get(f"{token_type}_per_million_usd")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(
                f"Invalid {token_type} token price for {model_name} in config/app.yaml."
            )
        amount = Decimal(str(value))
        if amount < 0:
            raise ValueError(f"{token_type} token price cannot be negative.")
        parsed[token_type] = amount
    return parsed


def _check_catalog() -> None:
    with SessionLocal() as db:
        restaurant_count = db.scalar(select(func.count(Restaurant.id))) or 0
        dish_count = db.scalar(select(func.count(Dish.id))) or 0
    if restaurant_count == 0 or dish_count == 0:
        raise RuntimeError(
            "The catalog is empty. Run `python -m alembic upgrade head` and "
            "`python -m twiggy.seed` before evaluating."
        )


def _available_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _safe_event(event: dict[str, Any], phase: str) -> dict[str, Any]:
    safe_event = dict(event)
    safe_event["phase"] = phase
    arguments = safe_event.get("arguments")
    if isinstance(arguments, dict) and "confirmation_id" in arguments:
        safe_event["arguments"] = {
            **arguments,
            "confirmation_id": "[redacted]",
        }
    return safe_event


def _consume_stream(
    response: httpx.Response,
    phase: str,
    tool_trace: list[dict[str, Any]],
) -> dict[str, Any]:
    response.raise_for_status()
    done: dict[str, Any] | None = None
    stream_error: dict[str, Any] | None = None
    for frame in re.split(r"\r?\n\r?\n", response.text.strip()):
        event_name: str | None = None
        data_lines = []
        for line in frame.splitlines():
            if line.startswith("event:"):
                event_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data_lines.append(line.removeprefix("data:").strip())
        if event_name is None or not data_lines:
            continue
        data = json.loads("\n".join(data_lines))
        if event_name in {"tool_call", "cart", "order"} and isinstance(data, dict):
            tool_trace.append(_safe_event(data, phase))
        elif event_name == "done" and isinstance(data, dict):
            done = data
        elif event_name == "error" and isinstance(data, dict):
            stream_error = data
    if stream_error is not None:
        raise RuntimeError(
            f"Agent stream failed ({stream_error.get('code', 'unknown')}): "
            f"{stream_error.get('message', 'No error message was provided.')}"
        )
    if done is None:
        raise RuntimeError("Agent stream ended without a done event.")
    return done


def _token_counts(handler: UsageMetadataCallbackHandler) -> dict[str, int] | None:
    usage = handler.usage_metadata
    if not usage:
        return None
    return {
        "input": sum(int(item.get("input_tokens", 0)) for item in usage.values()),
        "output": sum(int(item.get("output_tokens", 0)) for item in usage.values()),
    }


def _cost_usd(tokens: dict[str, int], prices: dict[str, Decimal]) -> float:
    cost = (
        Decimal(tokens["input"]) * prices["input"]
        + Decimal(tokens["output"]) * prices["output"]
    ) / Decimal(1_000_000)
    return float(cost)


def _error_message(error: Exception) -> str:
    return _TOKEN_PATTERN.sub("[redacted]", str(error))


def _cart_snapshot(user_id: int) -> dict[str, Any]:
    with SessionLocal() as db:
        return view_cart(db, user_id)


def _latest_order_id(user_id: int) -> int | None:
    with SessionLocal() as db:
        order = db.scalar(
            select(Order)
            .where(Order.user_id == user_id)
            .order_by(Order.id.desc())
            .limit(1)
        )
        return order.id if order is not None else None


def _cleanup_user(user_id: int) -> None:
    with SessionLocal() as db:
        db.execute(delete(OrderEvent).where(OrderEvent.user_id == user_id))
        db.execute(
            delete(CheckoutConfirmation).where(
                CheckoutConfirmation.user_id == user_id
            )
        )
        db.execute(delete(Confirmation).where(Confirmation.user_id == user_id))
        db.execute(delete(Order).where(Order.user_id == user_id))
        db.execute(delete(Group).where(Group.user_id == user_id))
        db.execute(delete(Cart).where(Cart.user_id == user_id))
        db.execute(delete(AccessToken).where(AccessToken.user_id == user_id))
        db.execute(delete(User).where(User.id == user_id))
        db.commit()


async def _evaluate_case(
    client: httpx.AsyncClient,
    eval_key: str,
    prices: dict[str, Decimal],
    case: dict[str, Any],
    usage_callbacks: dict[int, UsageMetadataCallbackHandler],
) -> dict[str, Any]:
    started = time.perf_counter()
    user_id: int | None = None
    token: str | None = None
    phase = "initial"
    tool_trace: list[dict[str, Any]] = []
    assistant_answers: list[str] = []
    interrupt_stages: list[str] = []
    cart_snapshot: dict[str, Any] | None = None
    order_id: int | None = None
    checks: dict[str, bool] = {}
    actual: dict[str, Any] = {}
    error: dict[str, str] | None = None
    cleanup_error: dict[str, str] | None = None
    usage_handler = UsageMetadataCallbackHandler()
    result: dict[str, Any] = {}

    try:
        response = await client.post(
            "/api/eval/token",
            headers={"X-Eval-Key": eval_key},
            json=case["profile"],
        )
        response.raise_for_status()
        token_response = response.json()
        user_id = token_response.get("user_id")
        token = token_response.get("access_token")
        if not isinstance(user_id, int) or not isinstance(token, str):
            raise ValueError("Eval-token endpoint returned an invalid response.")
        usage_callbacks[user_id] = usage_handler

        thread_id = uuid4().hex
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Eval-Key": eval_key,
        }
        response = await client.post(
            "/voice/chat/stream",
            headers=headers,
            json={"message": case["text"], "thread_id": thread_id},
        )
        result = _consume_stream(response, phase, tool_trace)
        assistant_answers.append(str(result.get("message", "")))
        interrupt = result.get("interrupt")
        if isinstance(interrupt, dict) and isinstance(interrupt.get("stage"), str):
            interrupt_stages.append(interrupt["stage"])

        cart_snapshot = _cart_snapshot(user_id)
        should_confirm = case.get("expect", {}).get("confirm_before_order") is True
        for confirmation_number in range(1, 3):
            if not should_confirm or not interrupt_stages:
                break
            current_stage = interrupt_stages[-1]
            if current_stage not in {"order", "high_value_reconfirm"}:
                break
            pending = result.get("pending_confirmation")
            confirmation_id = (
                pending.get("confirmation_id")
                if isinstance(pending, dict)
                else None
            )
            if not isinstance(confirmation_id, str):
                break

            phase = f"confirmation_{confirmation_number}"
            response = await client.post(
                f"/voice/confirm/{thread_id}/stream",
                headers=headers,
                json={"confirmation_id": confirmation_id},
            )
            result = _consume_stream(response, phase, tool_trace)
            assistant_answers.append(str(result.get("message", "")))
            interrupt = result.get("interrupt")
            if isinstance(interrupt, dict) and isinstance(interrupt.get("stage"), str):
                interrupt_stages.append(interrupt["stage"])

        placed_order = result.get("placed_order")
        if isinstance(placed_order, dict) and isinstance(placed_order.get("id"), int):
            order_id = placed_order["id"]
        elif user_id is not None:
            order_id = _latest_order_id(user_id)

        token_counts = _token_counts(usage_handler)
        if token_counts is None:
            raise RuntimeError("Groq did not report token usage for this intent.")
        with SessionLocal() as db:
            checks, actual = check_case(
                db,
                user_id,
                case,
                assistant_answer="\n".join(assistant_answers),
                interrupt_stages=interrupt_stages,
                tool_trace=tool_trace,
                cart_snapshot=cart_snapshot,
                order_id=order_id,
            )
    except Exception as exception:
        error = {
            "type": type(exception).__name__,
            "message": _error_message(exception),
        }

    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    token_counts = _token_counts(usage_handler)
    cost = _cost_usd(token_counts, prices) if token_counts is not None else None

    if user_id is not None:
        usage_callbacks.pop(user_id, None)
        if not actual:
            try:
                cart_snapshot = cart_snapshot or _cart_snapshot(user_id)
                order_id = order_id or _latest_order_id(user_id)
                with SessionLocal() as db:
                    checks, actual = check_case(
                        db,
                        user_id,
                        case,
                        assistant_answer="\n".join(assistant_answers),
                        interrupt_stages=interrupt_stages,
                        tool_trace=tool_trace,
                        cart_snapshot=cart_snapshot,
                        order_id=order_id,
                    )
            except Exception as exception:
                if error is None:
                    error = {
                        "type": type(exception).__name__,
                        "message": _error_message(exception),
                    }

        try:
            _cleanup_user(user_id)
        except Exception as exception:
            cleanup_error = {
                "type": type(exception).__name__,
                "message": _error_message(exception),
            }

    tool_call_ids = {
        event.get("call_id")
        for event in tool_trace
        if event.get("type") == "tool_call" and event.get("call_id")
    }
    success = (
        error is None
        and cleanup_error is None
        and bool(checks)
        and all(checks.values())
    )
    return {
        "intent_id": case.get("id"),
        "input": {"text": case["text"], "profile": case["profile"]},
        "expected": case.get("expect", {}),
        "actual": actual,
        "checks": checks,
        "success": success,
        "error": error,
        "cleanup_error": cleanup_error,
        "tool_trace": tool_trace,
        "metrics": {
            "latency_ms": latency_ms,
            "tool_calls": len(tool_call_ids),
            "tokens": token_counts,
            "cost_usd": cost,
        },
    }


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return ordered[index]


def _build_report(
    results: list[dict[str, Any]],
    model_name: str,
    prices: dict[str, Decimal],
    selected_cases: list[dict[str, Any]],
) -> dict[str, Any]:
    count = len(results)
    task_successes = sum(bool(result["success"]) for result in results)
    latencies = [float(result["metrics"]["latency_ms"]) for result in results]
    tool_calls = [int(result["metrics"]["tool_calls"]) for result in results]
    constraint_keys = {"diet_ok", "no_allergen", "max_total"}
    constraint_violations = [
        {"intent_id": result["intent_id"], "check": check}
        for result in results
        for check in constraint_keys
        if result["checks"].get(check) is False
    ]
    token_usage_complete = all(
        result["metrics"]["tokens"] is not None for result in results
    )
    input_tokens = sum(
        (result["metrics"]["tokens"] or {}).get("input", 0)
        for result in results
    )
    output_tokens = sum(
        (result["metrics"]["tokens"] or {}).get("output", 0)
        for result in results
    )
    total_cost = (
        sum(
            (Decimal(str(result["metrics"]["cost_usd"])) for result in results),
            start=Decimal(0),
        )
        if token_usage_complete
        else None
    )
    failed_intents = [result for result in results if not result["success"]]
    return {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "seed": _SEED,
        "intents_requested": count,
        "selected_intent_ids": [case["id"] for case in selected_cases],
        "model": model_name,
        "pricing": {
            "source": APP_CONFIG.get("groq_price_source"),
            "input_per_million_usd": str(prices["input"]),
            "output_per_million_usd": str(prices["output"]),
            "checked_on": APP_CONFIG.get("groq_price_checked_on"),
        },
        "summary": {
            "task_successes": task_successes,
            "task_success_rate": task_successes / count if count else 0.0,
            "constraint_violation_count": len(constraint_violations),
            "constraint_violations": constraint_violations,
            "average_tool_calls_per_intent": (
                sum(tool_calls) / count if count else 0.0
            ),
            "median_latency_ms": statistics_median(latencies),
            "p95_latency_ms": _percentile(latencies, 0.95),
            "token_totals": {
                "input": input_tokens,
                "output": output_tokens,
                "total": input_tokens + output_tokens,
                "complete": token_usage_complete,
            },
            "total_cost_usd": float(total_cost) if total_cost is not None else None,
            "runner_errors": sum(
                result["error"] is not None or result["cleanup_error"] is not None
                for result in results
            ),
        },
        "results": results,
        "failed_intents": failed_intents,
    }


def statistics_median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _write_report(report: dict[str, Any]) -> tuple[Path, Path]:
    _RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    timestamped = _RESULTS_DIR / f"{timestamp}.json"
    serialized = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    timestamped.write_text(serialized, encoding="utf-8")
    latest = _RESULTS_DIR / "latest.json"
    temporary = _RESULTS_DIR / f"latest.{secrets.token_hex(8)}.tmp"
    temporary.write_text(serialized, encoding="utf-8")
    temporary.replace(latest)
    return timestamped, latest


async def run_evaluation(intent_count: int = 25) -> dict[str, Any]:
    if settings.groq_api_key is None:
        raise RuntimeError("GROQ_API_KEY is required for live intent evaluation.")
    model_name = APP_CONFIG.get("groq_model")
    if not isinstance(model_name, str) or not model_name:
        raise ValueError("groq_model must be configured in config/app.yaml.")
    prices = _groq_price(model_name)
    selected_cases = _selected_cases(intent_count)
    _check_catalog()

    from twiggy.main import app

    eval_key = secrets.token_urlsafe(32)
    usage_callbacks: dict[int, UsageMetadataCallbackHandler] = {}
    port = _available_port()
    base_url = f"http://127.0.0.1:{port}"
    previous_app_env = settings.app_env
    previous_mcp_endpoint = settings.mcp_endpoint
    settings.app_env = "test"
    settings.mcp_endpoint = f"{base_url}/mcp/"
    app.state.eval_api_key = eval_key
    app.state.eval_usage_callbacks = usage_callbacks
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("mcp").setLevel(logging.WARNING)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="error",
            access_log=False,
        )
    )
    server_task = asyncio.create_task(server.serve())
    try:
        deadline = time.monotonic() + 20
        while not server.started:
            if server_task.done():
                server_task.result()
                raise RuntimeError("Evaluation API server stopped during startup.")
            if time.monotonic() >= deadline:
                raise TimeoutError("Evaluation API server did not become ready.")
            await asyncio.sleep(0.05)

        results = []
        async with httpx.AsyncClient(
            base_url=base_url,
            timeout=httpx.Timeout(120),
        ) as client:
            for case in selected_cases:
                result = await _evaluate_case(
                    client,
                    eval_key,
                    prices,
                    case,
                    usage_callbacks,
                )
                results.append(result)
    finally:
        server.should_exit = True
        if not server_task.done():
            await server_task
        if hasattr(app.state, "eval_api_key"):
            delattr(app.state, "eval_api_key")
        if hasattr(app.state, "eval_usage_callbacks"):
            delattr(app.state, "eval_usage_callbacks")
        settings.app_env = previous_app_env
        settings.mcp_endpoint = previous_mcp_endpoint

    return _build_report(results, model_name, prices, selected_cases)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Twiggy's Genie agent.")
    parser.add_argument("--intents", type=int, default=25)
    args = parser.parse_args()
    report = asyncio.run(run_evaluation(args.intents))
    timestamped, latest = _write_report(report)
    summary = report["summary"]
    print("Twiggy agent evaluation")
    print(f"{'Metric':<34} Value")
    print(f"{'-' * 34} {'-' * 24}")
    for label, value in (
        ("Selected intents", len(report["results"])),
        ("Task success rate", f"{summary['task_success_rate']:.1%}"),
        ("Constraint violations", summary["constraint_violation_count"]),
        ("Average tool calls / intent", f"{summary['average_tool_calls_per_intent']:.2f}"),
        ("Median latency (ms)", f"{summary['median_latency_ms']:.2f}"),
        ("P95 latency (ms)", f"{summary['p95_latency_ms']:.2f}"),
        ("Input tokens", summary["token_totals"]["input"]),
        ("Output tokens", summary["token_totals"]["output"]),
        (
            "Total cost (USD)",
            (
                f"${summary['total_cost_usd']:.8f}"
                if summary["total_cost_usd"] is not None
                else "unavailable"
            ),
        ),
        ("Runner errors", summary["runner_errors"]),
    ):
        print(f"{label:<34} {value}")
    if report["failed_intents"]:
        failed_ids = ", ".join(str(item["intent_id"]) for item in report["failed_intents"])
        print(f"Failed intents: {failed_ids}")
    print(f"Timestamped report: {timestamped}")
    print(f"Latest report:      {latest}")
    if summary["runner_errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()