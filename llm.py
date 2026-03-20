from __future__ import annotations

import json
import logging
from typing import Any

from langchain.output_parsers import OutputFixingParser, PydanticOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from openai import OpenAI

from config import HACKCLUB_API_KEY, HACKCLUB_PROXY_BASE_URL, LLM_MODEL, LLM_TEMPERATURE
from schema import QuizOutput, SOPStructure, TrainingContent

logger = logging.getLogger(__name__)


def _openai_client() -> OpenAI:
    return OpenAI(api_key=HACKCLUB_API_KEY, base_url=HACKCLUB_PROXY_BASE_URL)


def generate_structured_json(sop_text: str) -> SOPStructure:
    parser = PydanticOutputParser(pydantic_object=SOPStructure)
    llm = ChatOpenAI(
        model=LLM_MODEL,
        temperature=LLM_TEMPERATURE,
        api_key=HACKCLUB_API_KEY,
        base_url=HACKCLUB_PROXY_BASE_URL,
    )
    fixing_parser = OutputFixingParser.from_llm(parser=parser, llm=llm)

    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "You are an expert technical writer. Convert the SOP into structured JSON exactly.",
            ),
            (
                "human",
                "SOP Text:\n{sop_text}\n\n{format_instructions}",
            ),
        ]
    )

    chain = prompt | llm

    last_err: Exception | None = None
    for attempt in range(2):
        try:
            raw = chain.invoke(
                {
                    "sop_text": sop_text,
                    "format_instructions": parser.get_format_instructions(),
                }
            )
            content = raw.content if hasattr(raw, "content") else str(raw)
            return fixing_parser.parse(content)
        except Exception as exc:
            last_err = exc
            logger.warning("generate_structured_json attempt %s failed: %s", attempt + 1, exc)

    raise RuntimeError(f"generate_structured_json failed after retry: {last_err}")


def _safe_json_loads(payload: str) -> Any:
    cleaned = payload.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.replace("json", "", 1).strip()
    return json.loads(cleaned)


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "t", "yes", "y"}:
            return True
        if lowered in {"false", "f", "no", "n"}:
            return False
    return False


def _normalize_mcq_options(raw_options: Any) -> dict[str, str]:
    if isinstance(raw_options, dict):
        return {
            "A": str(raw_options.get("A") or raw_options.get("a") or "[Not specified]"),
            "B": str(raw_options.get("B") or raw_options.get("b") or "[Not specified]"),
            "C": str(raw_options.get("C") or raw_options.get("c") or "[Not specified]"),
            "D": str(raw_options.get("D") or raw_options.get("d") or "[Not specified]"),
        }
    if isinstance(raw_options, list):
        padded = (raw_options + ["[Not specified]"] * 4)[:4]
        return {
            "A": str(padded[0]),
            "B": str(padded[1]),
            "C": str(padded[2]),
            "D": str(padded[3]),
        }
    return {
        "A": "[Not specified]",
        "B": "[Not specified]",
        "C": "[Not specified]",
        "D": "[Not specified]",
    }


def _normalize_quiz_payload(data: dict[str, Any]) -> dict[str, Any]:
    mcq_candidates = (
        data.get("mcqs")
        or data.get("multiple_choice_questions")
        or data.get("multiple_choice")
        or []
    )

    normalized_mcqs: list[dict[str, Any]] = []
    if isinstance(mcq_candidates, list):
        for item in mcq_candidates[:3]:
            if not isinstance(item, dict):
                continue
            answer_value = str(
                item.get("answer") or item.get("correct_answer") or item.get("correct") or "A"
            ).strip().upper()
            answer_letter = answer_value[0] if answer_value else "A"
            normalized_mcqs.append(
                {
                    "question": str(item.get("question") or item.get("prompt") or "[Not specified]"),
                    "options": _normalize_mcq_options(item.get("options")),
                    "answer": answer_letter if answer_letter in {"A", "B", "C", "D"} else "A",
                }
            )

    while len(normalized_mcqs) < 3:
        normalized_mcqs.append(
            {
                "question": "[Not specified]",
                "options": {
                    "A": "[Not specified]",
                    "B": "[Not specified]",
                    "C": "[Not specified]",
                    "D": "[Not specified]",
                },
                "answer": "A",
            }
        )

    scenario_raw = (
        data.get("scenario")
        or data.get("scenario_question")
        or data.get("scenario_based_question")
        or {}
    )
    if not isinstance(scenario_raw, dict):
        scenario_raw = {}

    true_false_raw = data.get("true_false") or data.get("true_false_question") or {}
    if not isinstance(true_false_raw, dict):
        true_false_raw = {}

    return {
        "mcqs": normalized_mcqs[:3],
        "scenario": {
            "question": str(scenario_raw.get("question") or scenario_raw.get("prompt") or "[Not specified]"),
            "answer": str(scenario_raw.get("answer") or scenario_raw.get("model_answer") or "[Not specified]"),
        },
        "true_false": {
            "statement": str(
                true_false_raw.get("statement")
                or true_false_raw.get("question")
                or "[Not specified]"
            ),
            "answer": _to_bool(true_false_raw.get("answer")),
            "explanation": str(true_false_raw.get("explanation") or "[Not specified]"),
        },
    }


def generate_training_content(structured: SOPStructure) -> TrainingContent:
    client = _openai_client()
    system_prompt = (
        "You are a corporate trainer. Write for new employees. Plain language. "
        "Return valid JSON only with keys: step_by_step, beginner_explanation, key_takeaways."
    )
    user_prompt = (
        "Generate training content from this SOP JSON:\n"
        f"{structured.model_dump_json(indent=2)}\n"
        "step_by_step should be clear action lines."
    )

    try:
        response = client.chat.completions.create(
            model=LLM_MODEL,
            temperature=LLM_TEMPERATURE,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = response.choices[0].message.content or "{}"
        data = _safe_json_loads(content)
        return TrainingContent.model_validate(data)
    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning("generate_training_content parse fallback used: %s", exc)
        fallback_steps = structured.steps[:]
        fallback_takeaways = [
            "Follow the SOP sequence exactly.",
            "Escalate immediately if any warning condition appears.",
            "Document completion and exceptions clearly.",
        ]
        return TrainingContent(
            step_by_step=fallback_steps,
            beginner_explanation=(
                "Start from the objective, complete each step in order, "
                "and check warnings before moving forward."
            ),
            key_takeaways=fallback_takeaways,
        )
    except Exception as exc:
        raise RuntimeError(f"generate_training_content failed: {exc}") from exc


def generate_quiz(structured: SOPStructure) -> QuizOutput:
    client = _openai_client()
    system_prompt = (
        "You are an assessment designer. Return valid JSON only. "
        "Create exactly 3 MCQs, 1 scenario question, and 1 true/false question."
    )
    user_prompt = (
        "Build quiz content from this SOP JSON:\n"
        f"{structured.model_dump_json(indent=2)}\n"
        "MCQ answers must be one of A, B, C, D."
    )

    try:
        response = client.chat.completions.create(
            model=LLM_MODEL,
            temperature=LLM_TEMPERATURE,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = response.choices[0].message.content or "{}"
        data = _safe_json_loads(content)
        if isinstance(data, dict):
            data = _normalize_quiz_payload(data)
        quiz = QuizOutput.model_validate(data)

        if len(quiz.mcqs) != 3:
            raise ValueError("Quiz must include exactly 3 MCQs")
        for item in quiz.mcqs:
            if item.answer not in {"A", "B", "C", "D"}:
                raise ValueError("MCQ answer must be A/B/C/D")

        return quiz
    except Exception as exc:
        raise RuntimeError(f"generate_quiz failed: {exc}") from exc
