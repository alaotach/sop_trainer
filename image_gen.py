from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from typing import List

import requests
from openai import OpenAI

from config import (
    HACKCLUB_API_KEY,
    HACKCLUB_PROXY_BASE_URL,
    IMAGE_CACHE_DIR,
    IMAGEN_MODEL,
    LLM_MODEL,
    LLM_TEMPERATURE,
)
from schema import QuizOutput, SOPStructure, SlideImagePrompt, TrainingContent

logger = logging.getLogger(__name__)


def _safe_json_loads(payload: str):
    cleaned = (payload or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.replace("json", "", 1).strip()
    return json.loads(cleaned)


def _chunk(items: list[str], size: int = 5) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)] or [[]]


def _extract_base64_image_from_payload(payload: dict) -> str | None:
    def _from_data_url(value: str) -> str | None:
        prefix = "data:image"
        if value.startswith(prefix) and "," in value:
            return value.split(",", 1)[1]
        return None

    stack = [payload]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, value in current.items():
                if key in {"b64_json", "image_base64", "base64", "base64_image"} and isinstance(value, str):
                    return value
                if key in {"image_url", "url"} and isinstance(value, str):
                    parsed = _from_data_url(value)
                    if parsed:
                        return parsed
                if isinstance(value, (dict, list)):
                    stack.append(value)
        elif isinstance(current, list):
            for item in current:
                if isinstance(item, (dict, list)):
                    stack.append(item)

    return None


def _build_slide_manifest(
    structured: SOPStructure,
    training: TrainingContent,
    quiz: QuizOutput,
) -> list[dict[str, str]]:
    manifest: list[dict[str, str]] = []
    manifest.append({"slide_title": "SOP Training", "summary": structured.title})
    manifest.append({"slide_title": "Objective", "summary": structured.objective})

    step_chunks = _chunk(structured.steps or ["[Not specified]"])
    for idx, chunk in enumerate(step_chunks, start=1):
        manifest.append(
            {
                "slide_title": f"Steps {idx} of {len(step_chunks)}",
                "summary": " | ".join(chunk),
            }
        )

    if structured.warnings:
        warning_chunks = _chunk(structured.warnings)
        for idx, chunk in enumerate(warning_chunks, start=1):
            title = "Warnings" if len(warning_chunks) == 1 else f"Warnings {idx} of {len(warning_chunks)}"
            manifest.append({"slide_title": title, "summary": " | ".join(chunk)})

    manifest.append({"slide_title": "Summary", "summary": structured.summary})

    training_chunks = _chunk(training.step_by_step or ["[Not specified]"])
    for idx, chunk in enumerate(training_chunks, start=1):
        manifest.append(
            {
                "slide_title": f"Training Steps {idx} of {len(training_chunks)}",
                "summary": " | ".join(chunk),
            }
        )

    takeaway_chunks = _chunk(training.key_takeaways or ["[Not specified]"])
    for idx, chunk in enumerate(takeaway_chunks, start=1):
        title = (
            "Key Takeaways"
            if len(takeaway_chunks) == 1
            else f"Key Takeaways {idx} of {len(takeaway_chunks)}"
        )
        manifest.append({"slide_title": title, "summary": " | ".join(chunk)})

    manifest.append(
        {
            "slide_title": "Beginner's Guide",
            "summary": training.beginner_explanation,
        }
    )

    for idx, mcq in enumerate(quiz.mcqs, start=1):
        manifest.append(
            {
                "slide_title": f"Quiz MCQ {idx}",
                "summary": mcq.question,
            }
        )

    manifest.append({"slide_title": "Quiz Scenario", "summary": quiz.scenario.question})
    manifest.append({"slide_title": "Quiz True/False", "summary": quiz.true_false.statement})
    manifest.append({"slide_title": "Thank You", "summary": "Closing slide"})
    return manifest


def generate_slide_image(prompt: str, slide_index: int, slide_text: str = "") -> str | None:
    """
    Generates a complete slide image via Hack Club AI proxy.
    Returns local file path to the saved PNG.
    Uses file-based cache; if same prompt was used before, returns cached image.
    """
    try:
        os.makedirs(IMAGE_CACHE_DIR, exist_ok=True)
        final_prompt = (
            "Create a complete 16:9 corporate training slide image. "
            "Render all provided slide text exactly as readable on-slide text with clear hierarchy. "
            "Use high contrast, clean professional layout, and avoid clipping text. "
            "Include title and bullet content in the design.\n\n"
            f"Visual direction:\n{prompt}\n\n"
            f"Slide text to render exactly:\n{slide_text}"
        ).strip()

        prompt_hash = hashlib.md5(final_prompt.encode("utf-8")).hexdigest()
        file_name = f"{slide_index}_{prompt_hash}.png"
        cache_path = os.path.join(IMAGE_CACHE_DIR, file_name)

        if os.path.exists(cache_path):
            return cache_path

        endpoint = f"{HACKCLUB_PROXY_BASE_URL}/chat/completions"
        payload = {
            "model": IMAGEN_MODEL,
            "messages": [{"role": "user", "content": final_prompt}],
            "modalities": ["image", "text"],
            "image_config": {"aspect_ratio": "16:9"},
        }
        response = requests.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {HACKCLUB_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=120,
        )
        response.raise_for_status()
        result_json = response.json()
        image_b64 = _extract_base64_image_from_payload(result_json)
        if not image_b64:
            logger.warning("No image payload found for slide %s", slide_index)
            return None

        image_bytes = base64.b64decode(image_b64)
        with open(cache_path, "wb") as file_obj:
            file_obj.write(image_bytes)
        return cache_path
    except (
        requests.RequestException,
        ValueError,
        OSError,
        json.JSONDecodeError,
        base64.binascii.Error,
    ) as exc:
        logger.warning("Image generation failed for slide %s: %s", slide_index, exc)
        return None
    except KeyboardInterrupt as exc:
        logger.warning("Image generation interrupted for slide %s: %s", slide_index, exc)
        return None
    except Exception as exc:
        logger.warning("Unexpected image generation failure for slide %s: %s", slide_index, exc)
        return None


def generate_all_slide_prompts(
    structured: SOPStructure,
    training: TrainingContent,
    quiz: QuizOutput,
) -> List[SlideImagePrompt]:
    """
    Uses the Hack Club proxy text model to generate one visual prompt per slide.
    Returns prompts in slide order.
    """
    manifest = _build_slide_manifest(structured, training, quiz)
    slide_manifest_text = json.dumps(manifest, indent=2)

    system_prompt = (
        "You are a visual designer. For each slide in a corporate training presentation, "
        "generate a detailed image generation prompt that represents "
        "the slide's content visually. The image will be used as a complete slide render. "
        "Style: clean, professional, corporate, high-contrast. No people. "
        "Leave room for title and bullets to be rendered in-image."
    )

    user_prompt = (
        "Generate one image prompt per slide for these slides:\n"
        f"{slide_manifest_text}\n"
        "Return ONLY a JSON array of objects: [{slide_title, image_prompt}, ...]. "
        "No markdown. No extra text."
    )

    try:
        client = OpenAI(api_key=HACKCLUB_API_KEY, base_url=HACKCLUB_PROXY_BASE_URL)
        response = client.chat.completions.create(
            model=LLM_MODEL,
            temperature=LLM_TEMPERATURE,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        content = response.choices[0].message.content or "[]"
        parsed = _safe_json_loads(content)
        prompts = [SlideImagePrompt.model_validate(item) for item in parsed]
        if len(prompts) != len(manifest):
            raise ValueError("Prompt count mismatch")
        return prompts
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        logger.warning("Prompt generation parsing failed. Using fallback prompts: %s", exc)
    except Exception as exc:
        logger.warning("Prompt generation failed. Using fallback prompts: %s", exc)

    fallback: list[SlideImagePrompt] = []
    for idx, slide in enumerate(manifest, start=1):
        fallback.append(
            SlideImagePrompt(
                slide_title=slide["slide_title"],
                image_prompt=(
                    "Corporate presentation slide style, high-contrast, clean layout, "
                    f"blue tones, widescreen 16:9 composition, slide {idx}"
                ),
            )
        )
    return fallback
