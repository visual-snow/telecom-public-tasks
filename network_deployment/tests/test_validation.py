"""Tests for validation utilities."""

from __future__ import annotations

import pytest

from network_deployment.tools.validation import validate_five_qi


@pytest.mark.parametrize("qi", [1, 9, 80, 128, 255])
def test_validate_five_qi_accepts_valid_range(qi: int) -> None:
    assert validate_five_qi(qi) is None


@pytest.mark.parametrize("qi", [0, -1, 256, 999])
def test_validate_five_qi_rejects_out_of_range(qi: int) -> None:
    err = validate_five_qi(qi)
    assert err is not None
    assert "between 1 and 255" in err


def test_validate_five_qi_rejects_non_integer() -> None:
    err = validate_five_qi("abc")  # type: ignore[arg-type]
    assert err is not None
    assert "integer" in err
