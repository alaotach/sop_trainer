from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from config import MAX_SOP_CHARS, OUTPUT_PATH_AI_VISUAL, OUTPUT_PATH_STRUCTURED
from image_gen import generate_all_slide_prompts
from llm import generate_quiz, generate_structured_json, generate_training_content
from ppt import create_ai_visual_presentation, create_structured_presentation
from utils import clean_text, extract_text_from_pdf


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def _read_input(input_source: str) -> str:
    source_path = Path(input_source)
    if source_path.exists() and source_path.is_file():
        if source_path.suffix.lower() == ".pdf":
            return extract_text_from_pdf(str(source_path))
        try:
            text = source_path.read_text(encoding="utf-8")
            if not text.strip():
                raise ValueError("Input text file is empty")
            return text
        except OSError as exc:
            raise RuntimeError(f"Failed to read input file: {exc}") from exc

    if not input_source.strip():
        raise ValueError("Input source is empty")
    return input_source


def run(input_source: str, mode: str = "structured") -> None:
    """
    input_source: PDF path or raw text string
    mode: "structured" | "ai-visual" | "both"
    """
    try:
        raw_text = _read_input(input_source)
        sop_text = clean_text(raw_text)

        if len(sop_text) > MAX_SOP_CHARS:
            logger.warning(
                "SOP text exceeds %s chars; truncating input.", MAX_SOP_CHARS
            )
            sop_text = sop_text[:MAX_SOP_CHARS]

        try:
            structured = generate_structured_json(sop_text)
        except Exception as exc:
            raise RuntimeError(f"Stage generate_structured_json failed: {exc}") from exc

        try:
            training = generate_training_content(structured)
        except Exception as exc:
            raise RuntimeError(f"Stage generate_training_content failed: {exc}") from exc

        try:
            quiz = generate_quiz(structured)
        except Exception as exc:
            raise RuntimeError(f"Stage generate_quiz failed: {exc}") from exc

        generated_outputs: list[str] = []

        if mode in {"structured", "both"}:
            try:
                create_structured_presentation(
                    structured=structured,
                    training=training,
                    quiz=quiz,
                    output_path=OUTPUT_PATH_STRUCTURED,
                )
                generated_outputs.append(OUTPUT_PATH_STRUCTURED)
            except Exception as exc:
                raise RuntimeError(
                    f"Stage create_structured_presentation failed: {exc}"
                ) from exc

        if mode in {"ai-visual", "both"}:
            try:
                image_prompts = generate_all_slide_prompts(structured, training, quiz)
            except Exception as exc:
                raise RuntimeError(
                    f"Stage generate_all_slide_prompts failed: {exc}"
                ) from exc

            try:
                create_ai_visual_presentation(
                    structured=structured,
                    training=training,
                    quiz=quiz,
                    image_prompts=image_prompts,
                    output_path=OUTPUT_PATH_AI_VISUAL,
                )
                generated_outputs.append(OUTPUT_PATH_AI_VISUAL)
            except Exception as exc:
                raise RuntimeError(
                    f"Stage create_ai_visual_presentation failed: {exc}"
                ) from exc

        print("Generation complete.")
        for output in generated_outputs:
            print(f"- {output}")

    except Exception as exc:
        print(f"Pipeline failed: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", help="PDF path or SOP text")
    parser.add_argument(
        "--mode",
        choices=["structured", "ai-visual", "both"],
        default="both",
    )
    parsed = parser.parse_args()
    run(parsed.input, parsed.mode)
