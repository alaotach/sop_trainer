from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field, field_validator


class SOPStructure(BaseModel):
    title: str = Field(default="[Not specified]")
    objective: str = Field(default="[Not specified]")
    steps: List[str] = Field(default_factory=list, min_length=3, max_length=15)
    warnings: List[str] = Field(default_factory=list)
    summary: str = Field(default="[Not specified]")


class MCQOption(BaseModel):
    A: str
    B: str
    C: str
    D: str


class MCQQuestion(BaseModel):
    question: str
    options: MCQOption
    answer: str

    @field_validator("answer")
    @classmethod
    def validate_answer(cls, value: str) -> str:
        if value not in {"A", "B", "C", "D"}:
            raise ValueError("MCQ answer must be one of A, B, C, or D")
        return value


class ScenarioQuestion(BaseModel):
    question: str
    answer: str


class TrueFalseQuestion(BaseModel):
    statement: str
    answer: bool
    explanation: str


class QuizOutput(BaseModel):
    mcqs: List[MCQQuestion]
    scenario: ScenarioQuestion
    true_false: TrueFalseQuestion


class TrainingContent(BaseModel):
    step_by_step: List[str] = Field(default_factory=list)
    beginner_explanation: str = Field(default="[Not specified]")
    key_takeaways: List[str] = Field(default_factory=list)


class SlideImagePrompt(BaseModel):
    slide_title: str
    image_prompt: str
