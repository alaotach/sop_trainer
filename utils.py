from __future__ import annotations

import re
import unicodedata
from collections import Counter
from pathlib import Path

import pdfplumber
from pdfminer.pdfparser import PDFSyntaxError


def clean_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "")
    filtered = "".join(
        ch for ch in normalized if ch in {"\n", "\t"} or ch.isprintable()
    )
    return filtered.replace("\x00", "")


def extract_text_from_pdf(filepath: str) -> str:
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"PDF file not found: {filepath}")

    try:
        page_lines: list[list[str]] = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                raw = page.extract_text() or ""
                raw = clean_text(raw).strip()
                if not raw:
                    continue
                lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
                if lines:
                    page_lines.append(lines)

        if not page_lines:
            raise ValueError("PDF too short or unreadable")

        page_count = len(page_lines)
        all_line_counter: Counter[str] = Counter()
        for lines in page_lines:
            all_line_counter.update(set(lines))

        repeated_lines = set()
        if page_count >= 2:
            repeated_lines = {
                line
                for line, count in all_line_counter.items()
                if count / page_count > 0.60
            }

        cleaned_pages: list[str] = []
        for lines in page_lines:
            filtered = [ln for ln in lines if ln not in repeated_lines]
            if filtered:
                cleaned_pages.append("\n".join(filtered))

        merged = "\n\n".join(cleaned_pages)
        merged = re.sub(r"\n{3,}", "\n\n", merged).strip()

        if len(merged) < 100:
            raise ValueError("PDF too short or unreadable")

        return merged
    except FileNotFoundError:
        raise
    except PDFSyntaxError as exc:
        raise ValueError(f"Invalid or corrupted PDF: {filepath}") from exc
    except Exception as exc:
        raise RuntimeError(f"Failed to extract text from PDF: {exc}") from exc
