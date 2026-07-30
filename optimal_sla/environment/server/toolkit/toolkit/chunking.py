"""Text chunking and file utilities."""

from __future__ import annotations

import re
from pathlib import Path

from toolkit.types import Chunk

_FENCE_RE = re.compile(r"^\s*```")
_HEADING_RE = re.compile(r"^#{1,3}\s")
_HEADING_TEXT_RE = re.compile(r"^#{1,3}\s+(.+)$")


def _split_sections(text: str) -> list[str]:
    sections: list[str] = []
    current: list[str] = []
    in_fence = False

    for line in text.splitlines(keepends=True):
        if not in_fence and _HEADING_RE.match(line) and current:
            sections.append("".join(current))
            current = []
        current.append(line)
        if _FENCE_RE.match(line):
            in_fence = not in_fence

    if current:
        sections.append("".join(current))
    return sections


def _split_oversized_paragraph(paragraph: str, chunk_size: int) -> list[str]:
    if chunk_size < 1 or len(paragraph) <= chunk_size:
        return [paragraph]

    chunks: list[str] = []
    start = 0
    while start < len(paragraph):
        end = min(start + chunk_size, len(paragraph))
        if end == len(paragraph):
            chunks.append(paragraph[start:end].strip())
            break

        split_at = max(
            paragraph.rfind(" ", start, end + 1),
            paragraph.rfind("\n", start, end + 1),
            paragraph.rfind("\t", start, end + 1),
        )
        if split_at <= start:
            split_at = end
            chunks.append(paragraph[start:split_at].strip())
            start = split_at
            continue

        chunks.append(paragraph[start:split_at].strip())
        start = split_at + 1

    return [chunk for chunk in chunks if chunk]


def _accumulate_chunks(
    paragraphs: list[str], chunk_size: int, heading: str | None = None,
) -> list[tuple[str, str | None]]:
    """Group paragraphs into chunks up to chunk_size characters."""
    chunks: list[tuple[str, str | None]] = []
    current = ""
    for para in paragraphs:
        pieces = _split_oversized_paragraph(para, chunk_size)
        for piece in pieces:
            if len(current) + len(piece) + 2 > chunk_size and current:
                chunks.append((current.strip(), heading))
                current = ""
            current = f"{current}\n\n{piece}" if current else piece
    if current.strip():
        chunks.append((current.strip(), heading))
    return chunks


def _heading_for(section: str) -> str | None:
    lines = section.splitlines()
    first_line = lines[0] if lines else ""
    heading_match = _HEADING_TEXT_RE.match(first_line)
    return heading_match.group(1).strip() if heading_match else None


def _chunks_for_section(
    section: str,
    chunk_size: int,
    heading: str | None,
) -> list[tuple[str, str | None]]:
    if len(section) <= chunk_size:
        return [(section, heading)]

    paragraphs = [p.strip() for p in section.split("\n\n") if p.strip()]
    return _accumulate_chunks(paragraphs, chunk_size, heading)


def chunk_markdown(text: str, chunk_size: int = 4000) -> list[Chunk]:
    """Split markdown text on heading boundaries, then by paragraph."""
    if not text or not text.strip():
        return []

    raw_chunks: list[tuple[str, str | None]] = []

    for section in _split_sections(text):
        section = section.strip()
        if not section:
            continue

        raw_chunks.extend(
            _chunks_for_section(section, chunk_size, _heading_for(section))
        )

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
