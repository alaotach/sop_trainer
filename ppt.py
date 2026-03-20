from __future__ import annotations

import logging
from typing import Any, Iterable, List

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
from pptx.util import Inches, Pt

from image_gen import generate_slide_image
from schema import QuizOutput, SOPStructure, SlideImagePrompt, TrainingContent

logger = logging.getLogger(__name__)


ACCENT_BLUE = RGBColor(0x25, 0x63, 0xEB)
DARK_TEXT = RGBColor(0x11, 0x18, 0x27)
WHITE_TEXT = RGBColor(0xFF, 0xFF, 0xFF)
FOOTER_GRAY = RGBColor(0x6B, 0x72, 0x80)
FALLBACK_BG = RGBColor(0x1E, 0x29, 0x3B)


def _chunk(items: list[str], size: int = 5) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)] or [[]]


def _safe_text(value: str | None) -> str:
    val = (value or "").strip()
    return val if val else "[Not specified]"


def _truncate_title(text: str) -> str:
    txt = _safe_text(text)
    return txt if len(txt) < 60 else f"{txt[:57]}..."


def _truncate_body(text: str) -> str:
    txt = _safe_text(text)
    return txt if len(txt) < 120 else f"{txt[:117]}..."


def _set_solid_bg(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_footer(slide, text_color: RGBColor) -> None:
    box = slide.shapes.add_textbox(Inches(0.3), Inches(6.8), Inches(12.7), Inches(0.35))
    tf = box.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    p.text = "SOP Trainer"
    run = p.runs[0]
    run.font.size = Pt(10)
    run.font.color.rgb = text_color


def _add_title(slide, text: str, color: RGBColor) -> None:
    box = slide.shapes.add_textbox(Inches(0.6), Inches(0.3), Inches(12.1), Inches(0.9))
    tf = box.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    p.text = _truncate_title(text)
    run = p.runs[0]
    run.font.bold = True
    run.font.size = Pt(28)
    run.font.color.rgb = color


def _add_bullets(slide, lines: Iterable[str], color: RGBColor, top: float = 1.4) -> None:
    box = slide.shapes.add_textbox(Inches(0.9), Inches(top), Inches(11.8), Inches(4.8))
    tf = box.text_frame
    tf.clear()

    first = True
    for line in list(lines)[:5]:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        p.text = _truncate_body(line)
        p.level = 0
        run = p.runs[0]
        run.font.size = Pt(18)
        run.font.color.rgb = color
        first = False

    if first:
        p = tf.paragraphs[0]
        p.text = "[Not specified]"
        run = p.runs[0]
        run.font.size = Pt(18)
        run.font.color.rgb = color


def _build_slide_blueprint(
    structured: SOPStructure,
    training: TrainingContent,
    quiz: QuizOutput,
) -> list[dict[str, Any]]:
    slides: list[dict[str, Any]] = []

    slides.append({"title": "SOP Training", "body": [_safe_text(structured.title)], "kind": "title"})
    slides.append({"title": "Objective", "body": [_safe_text(structured.objective)], "kind": "bullets"})

    step_chunks = _chunk(structured.steps or ["[Not specified]"])
    for idx, chunk in enumerate(step_chunks, start=1):
        slides.append(
            {
                "title": f"Steps {idx} of {len(step_chunks)}",
                "body": [_safe_text(s) for s in chunk],
                "kind": "bullets",
            }
        )

    if structured.warnings:
        warning_chunks = _chunk(structured.warnings)
        for idx, chunk in enumerate(warning_chunks, start=1):
            title = "Warnings" if len(warning_chunks) == 1 else f"Warnings {idx} of {len(warning_chunks)}"
            slides.append(
                {
                    "title": title,
                    "body": [_safe_text(w) for w in chunk],
                    "kind": "bullets",
                }
            )

    slides.append({"title": "Summary", "body": [_safe_text(structured.summary)], "kind": "bullets"})

    training_chunks = _chunk(training.step_by_step or ["[Not specified]"])
    for idx, chunk in enumerate(training_chunks, start=1):
        slides.append(
            {
                "title": f"Training Steps {idx} of {len(training_chunks)}",
                "body": [_safe_text(s) for s in chunk],
                "kind": "bullets",
            }
        )

    takeaway_chunks = _chunk(training.key_takeaways or ["[Not specified]"])
    for idx, chunk in enumerate(takeaway_chunks, start=1):
        title = "Key Takeaways" if len(takeaway_chunks) == 1 else f"Key Takeaways {idx} of {len(takeaway_chunks)}"
        slides.append({"title": title, "body": [_safe_text(k) for k in chunk], "kind": "bullets"})

    slides.append(
        {
            "title": "Beginner's Guide",
            "body": [_safe_text(training.beginner_explanation)],
            "kind": "paragraph",
        }
    )

    for idx, mcq in enumerate(quiz.mcqs, start=1):
        slides.append(
            {
                "title": f"Quiz MCQ {idx}",
                "body": [
                    _safe_text(mcq.question),
                    f"A. {_safe_text(mcq.options.A)}",
                    f"B. {_safe_text(mcq.options.B)}",
                    f"C. {_safe_text(mcq.options.C)}",
                    f"D. {_safe_text(mcq.options.D)}",
                    f"Answer: {mcq.answer}",
                ],
                "kind": "mcq",
            }
        )

    slides.append(
        {
            "title": "Quiz Scenario",
            "body": [_safe_text(quiz.scenario.question), _safe_text(quiz.scenario.answer)],
            "kind": "scenario",
        }
    )

    tf_answer = "True" if quiz.true_false.answer else "False"
    slides.append(
        {
            "title": "Quiz True/False",
            "body": [
                _safe_text(quiz.true_false.statement),
                _safe_text(f"Answer: {tf_answer} - {quiz.true_false.explanation}"),
            ],
            "kind": "true_false",
        }
    )

    slides.append({"title": "Thank You", "body": ["Thank You"], "kind": "end"})
    return slides


def _add_structured_slide(prs: Presentation, slide_data: dict[str, Any]) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_solid_bg(slide, RGBColor(0xFF, 0xFF, 0xFF))

    accent = slide.shapes.add_shape(
        MSO_AUTO_SHAPE_TYPE.RECTANGLE,
        Inches(0),
        Inches(0),
        prs.slide_width,
        Inches(0.08),
    )
    accent.fill.solid()
    accent.fill.fore_color.rgb = ACCENT_BLUE
    accent.line.fill.background()

    if slide_data["kind"] == "end":
        box = slide.shapes.add_textbox(Inches(0.5), Inches(2.6), Inches(12.3), Inches(1.4))
        tf = box.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = "Thank You"
        p.alignment = 1
        run = p.runs[0]
        run.font.size = Pt(44)
        run.font.bold = True
        run.font.color.rgb = DARK_TEXT
        _add_footer(slide, FOOTER_GRAY)
        return

    _add_title(slide, slide_data["title"], DARK_TEXT)

    if slide_data["kind"] == "mcq":
        body = slide_data["body"]
        _add_bullets(slide, body[:5], DARK_TEXT, top=1.5)
        answer_box = slide.shapes.add_textbox(Inches(0.9), Inches(5.8), Inches(11.8), Inches(0.5))
        tf = answer_box.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = _truncate_body(body[5])
        run = p.runs[0]
        run.font.size = Pt(18)
        run.font.color.rgb = FOOTER_GRAY
    elif slide_data["kind"] == "scenario":
        q, a = slide_data["body"]
        _add_bullets(slide, [q], DARK_TEXT, top=1.6)
        ans = slide.shapes.add_textbox(Inches(0.9), Inches(3.2), Inches(11.6), Inches(2.5))
        tf = ans.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = _truncate_body(a)
        run = p.runs[0]
        run.font.size = Pt(18)
        run.font.italic = True
        run.font.color.rgb = DARK_TEXT
    else:
        _add_bullets(slide, slide_data["body"], DARK_TEXT, top=1.5)

    _add_footer(slide, FOOTER_GRAY)


def create_structured_presentation(
    structured: SOPStructure,
    training: TrainingContent,
    quiz: QuizOutput,
    output_path: str,
) -> None:
    prs = Presentation()
    blueprint = _build_slide_blueprint(structured, training, quiz)

    for slide_data in blueprint:
        _add_structured_slide(prs, slide_data)

    prs.save(output_path)


def _add_ai_overlay(slide, prs) -> None:
    overlay = slide.shapes.add_shape(
        MSO_AUTO_SHAPE_TYPE.RECTANGLE,
        Inches(0),
        Inches(0),
        prs.slide_width,
        prs.slide_height,
    )
    overlay.fill.solid()
    overlay.fill.fore_color.rgb = RGBColor(0x00, 0x00, 0x00)
    overlay.fill.transparency = 0.45
    overlay.line.fill.background()


def _add_ai_slide_content(slide, slide_data: dict[str, Any]) -> None:
    if slide_data["kind"] == "end":
        box = slide.shapes.add_textbox(Inches(0.5), Inches(2.6), Inches(12.3), Inches(1.6))
        tf = box.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = "Thank You"
        p.alignment = 1
        run = p.runs[0]
        run.font.size = Pt(44)
        run.font.bold = True
        run.font.color.rgb = WHITE_TEXT
        _add_footer(slide, WHITE_TEXT)
        return

    _add_title(slide, slide_data["title"], WHITE_TEXT)

    if slide_data["kind"] == "mcq":
        body = slide_data["body"]
        _add_bullets(slide, body[:5], WHITE_TEXT, top=1.5)
        answer_box = slide.shapes.add_textbox(Inches(0.9), Inches(5.8), Inches(11.8), Inches(0.5))
        tf = answer_box.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = _truncate_body(body[5])
        run = p.runs[0]
        run.font.size = Pt(18)
        run.font.color.rgb = WHITE_TEXT
    elif slide_data["kind"] == "scenario":
        q, a = slide_data["body"]
        _add_bullets(slide, [q], WHITE_TEXT, top=1.6)
        ans = slide.shapes.add_textbox(Inches(0.9), Inches(3.2), Inches(11.6), Inches(2.5))
        tf = ans.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = _truncate_body(a)
        run = p.runs[0]
        run.font.size = Pt(18)
        run.font.italic = True
        run.font.color.rgb = WHITE_TEXT
    else:
        _add_bullets(slide, slide_data["body"], WHITE_TEXT, top=1.5)

    _add_footer(slide, WHITE_TEXT)


def _build_slide_text_for_image(slide_data: dict[str, Any]) -> str:
    title = _truncate_title(slide_data.get("title", "[Not specified]"))
    body_items = slide_data.get("body", [])

    lines = [f"Title: {title}"]
    if isinstance(body_items, list):
        for idx, item in enumerate(body_items[:6], start=1):
            lines.append(f"Line {idx}: {_truncate_body(str(item))}")

    lines.append("Footer: SOP Trainer")
    lines.append("Theme: corporate training slide, readable typography, high contrast")
    return "\n".join(lines)


def create_ai_visual_presentation(
    structured: SOPStructure,
    training: TrainingContent,
    quiz: QuizOutput,
    image_prompts: List[SlideImagePrompt],
    output_path: str,
) -> None:
    prs = Presentation()
    blueprint = _build_slide_blueprint(structured, training, quiz)

    if len(image_prompts) < len(blueprint):
        raise ValueError("Insufficient image prompts for slide deck")

    total = len(blueprint)
    for idx, slide_data in enumerate(blueprint, start=1):
        slide = prs.slides.add_slide(prs.slide_layouts[6])

        prompt_obj = image_prompts[idx - 1]
        logger.info("Generating image for slide %s/%s...", idx, total)
        slide_text = _build_slide_text_for_image(slide_data)
        image_path = generate_slide_image(prompt_obj.image_prompt, idx, slide_text)

        if image_path:
            pic = slide.shapes.add_picture(
                image_path,
                0,
                0,
                width=prs.slide_width,
                height=prs.slide_height,
            )
            slide.shapes._spTree.remove(pic._element)
            slide.shapes._spTree.insert(2, pic._element)
        else:
            _set_solid_bg(slide, FALLBACK_BG)
            _add_ai_overlay(slide, prs)
            _add_ai_slide_content(slide, slide_data)

    prs.save(output_path)
