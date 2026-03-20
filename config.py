from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()

HACKCLUB_API_KEY = os.getenv("HACKCLUB_API_KEY")

if not HACKCLUB_API_KEY:
    raise EnvironmentError("Missing HACKCLUB_API_KEY in .env")

MAX_SOP_CHARS = 15000
OUTPUT_PATH_STRUCTURED = "output_structured.pptx"
OUTPUT_PATH_AI_VISUAL = "output_ai_visual.pptx"
LLM_MODEL = "google/gemini-3-flash-preview"
LLM_TEMPERATURE = 0.3
IMAGE_CACHE_DIR = ".image_cache/"
IMAGEN_MODEL = "google/gemini-3.1-flash-image-preview"
HACKCLUB_PROXY_BASE_URL = "https://ai.hackclub.com/proxy/v1"

# Ensure cache root exists for image generation workflow.
Path(IMAGE_CACHE_DIR).mkdir(parents=True, exist_ok=True)
