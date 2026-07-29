"""Shared validation utilities for network engineer benchmark tools."""

from __future__ import annotations

import re


def validate_five_qi(five_qi: int) -> str | None:
    """Validate 5QI value range. Returns None if valid, error message if invalid."""
    try:
        five_qi = int(five_qi)
    except (ValueError, TypeError):
        return f"5QI must be an integer, got '{five_qi}'"
    if five_qi < 1 or five_qi > 255:
        return f"5QI must be between 1 and 255, got {five_qi}"
    return None


def validate_imsi(imsi: str) -> str | None:
    """Validate IMSI format. Returns None if valid, error message if invalid."""
    if not isinstance(imsi, str):
        return f"IMSI must be a string, got {type(imsi).__name__}"
    imsi = imsi.strip()
    if not re.fullmatch(r"\d{14,15}", imsi):
        return f"IMSI must be 14-15 digits, got '{imsi}'"
    return None
