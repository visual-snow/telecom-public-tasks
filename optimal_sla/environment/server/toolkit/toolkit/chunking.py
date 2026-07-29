"""Text chunking and file utilities."""

from __future__ import annotations

import re
from pathlib import Path

from toolkit.types import Chunk


def _accumulate_chunks(
    paragraphs: list[str], chunk_size: int, heading: str | None = None,
) -> list[tuple[str, str | None]]:
    """Group paragraphs into chunks up to chunk_size characters."""
    chunks: list[tuple[str, str | None]] = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 2 > chunk_size and current:
            chunks.append((current.strip(), heading))
            current = ""
        current = f"{current}\n\n{para}" if current else para
    if current.strip():
        chunks.append((current.strip(), heading))
    return chunks


def chunk_markdown(text: str, chunk_size: int = 4000) -> list[Chunk]:
    """Split markdown text on heading boundaries, then by paragraph."""
    if not text or not text.strip():
        return []

    sections = re.split(r"(?=^#{1,3}\s)", text, flags=re.MULTILINE)
    raw_chunks: list[tuple[str, str | None]] = []

    for section in sections:
        section = section.strip()
        if not section:
            continue

        heading_match = re.match(r"^#{1,3}\s+(.+)$", section, re.MULTILINE)
        heading = heading_match.group(1).strip() if heading_match else None

        if len(section) <= chunk_size:
            raw_chunks.append((section, heading))
            continue

        paragraphs = [p.strip() for p in section.split("\n\n") if p.strip()]
        raw_chunks.extend(_accumulate_chunks(paragraphs, chunk_size, heading))

    return [
        Chunk(text=chunk_text, heading=chunk_heading, chunk_index=i)
        for i, (chunk_text, chunk_heading) in enumerate(raw_chunks)
    ]


def read_docx(path: Path) -> str:
    """Extract text from a .docx file. Requires python-docx."""
    try:
        from docx import Document
    except ImportError:
        raise ImportError(
            "python-docx is required for .docx support. "
            "Install it with: pip install toolkit[docx]"
        )
    doc = Document(str(path))
    return "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())


def default_path_to_metadata(file_path: Path, base_dir: Path) -> dict:
    """Extract metadata from a file's path relative to base_dir."""
    rel = file_path.relative_to(base_dir)
    return {
        "source": str(rel),
        "filename": file_path.name,
    }
