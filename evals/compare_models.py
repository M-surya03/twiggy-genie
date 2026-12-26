import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from twiggy.agent.llm import IntentExtraction, eval_model_names, get_intent_model
from twiggy.agent.prompts import SYSTEM_PROMPT
from twiggy.settings import settings
from evals.model_checker import score_case, summarize_results

_ROOT = Path(__file__).resolve().parents[1]
_INTENTS_PATH = _ROOT / "data" / "intents.json"


async def evaluate_model(
    model_name: str,
    cases: list[dict[str, Any]],
) -> dict[str, Any]:
    model = get_intent_model(model_name).with_structured_output(IntentExtraction)
    results = []
    for case in cases:
        prompt = json.dumps(
            {
                "message": case["text"],
                "profile": case["profile"],
                "prior_constraints": {},
            },
            ensure_ascii=False,
        )
        extraction = await asyncio.to_thread(
            model.invoke,
            [
                SystemMessage(
                    content=(
                        SYSTEM_PROMPT
                        + "\nExtract the user's order intent into the supplied schema. "
                        "Do not invent a specific dish when the request is vague."
                    )
                ),
                HumanMessage(content=prompt),
            ],
        )
        parsed = IntentExtraction.model_validate(extraction).model_dump()
        results.append(
            {
                "intent_id": case["id"],
                "extraction": parsed,
                "scores": score_case(case, parsed),
            }
        )
    return {
        "model": model_name,
        "summary": summarize_results(results),
        "results": results,
    }


async def run_evaluation() -> dict[str, Any]:
    if settings.groq_api_key is None:
        raise RuntimeError(
            "GROQ_API_KEY is not configured; no live two-model evaluation was run."
        )
    cases = json.loads(_INTENTS_PATH.read_text(encoding="utf-8"))
    reports = []
    for model_name in eval_model_names():
        reports.append(await evaluate_model(model_name, cases))
    return {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "results_file": str(_INTENTS_PATH),
        "models": reports,
        "selected_model": max(
            reports,
            key=lambda report: report["summary"]["overall_accuracy"],
        )["model"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Groq models on Twiggy intents.")
    parser.add_argument(
        "--output",
        type=Path,
        default=_ROOT / "evals" / "results" / "model-comparison.json",
    )
    args = parser.parse_args()
    report = asyncio.run(run_evaluation())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({key: report[key] for key in ("models", "selected_model")}, indent=2))


if __name__ == "__main__":
    main()
