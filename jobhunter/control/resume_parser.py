from __future__ import annotations

import io
from pathlib import Path

from docx import Document
from pypdf import PdfReader

SUPPORTED_SUFFIXES = {".pdf", ".docx", ".txt", ".md"}


def extract_resume_text(filename: str, payload: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError("仅支持 PDF、DOCX、TXT 或 Markdown 简历")
    if suffix == ".pdf":
        reader = PdfReader(io.BytesIO(payload))
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    if suffix == ".docx":
        doc = Document(io.BytesIO(payload))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    paragraphs.append(" | ".join(cells))
        return "\n".join(paragraphs).strip()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return payload.decode(encoding).strip()
        except UnicodeDecodeError:
            continue
    raise ValueError("无法识别文本文件编码")


def build_structured_content(text: str, filename: str = "") -> dict:
    """Create an editable first-pass structure without inventing content."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    heading_words = {
        "skills": ("技能", "skill", "技术栈"),
        "experience": ("工作经历", "工作经验", "experience"),
        "projects": ("项目", "project"),
        "education": ("教育", "education"),
    }
    sections: dict[str, list[str]] = {key: [] for key in heading_words}
    current = ""
    for line in lines:
        low = line.lower()
        matched = next(
            (
                key
                for key, words in heading_words.items()
                if any(word.lower() in low for word in words) and len(line) <= 40
            ),
            "",
        )
        if matched:
            current = matched
            continue
        if current:
            sections[current].append(line)
    return {
        "source_file_name": filename,
        "summary": text[:800],
        "skills": sections["skills"],
        "experience": "\n".join(sections["experience"]) or text,
        "projects": "\n".join(sections["projects"]),
        "education": "\n".join(sections["education"]),
        "raw_text": text,
    }

