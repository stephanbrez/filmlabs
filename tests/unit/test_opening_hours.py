"""Opening-hours syntax checks (plan 6.2, 7.1)."""

import pytest

from filmlabs.opening_hours import is_valid_opening_hours


@pytest.mark.parametrize(
    "value",
    [
        "Mo-Fr 10:00-19:00; Sa 11:00-17:00; PH off",
        "Mo-Sa 09:00-18:00; PH off",
        "24/7",
        "Mo-Fr 10:00-19:00",
        "Mo,We,Fr 10:00-13:00,14:00-19:00",
        "Sa-Su 12:00-18:00",
        "Mo-Fr off",
        "10:00-19:00",  # days optional
        "Mo-Fr 22:00-02:00",  # crosses midnight
        "PH off",
        "Mo-Fr 09:00-12:00; Mo-Fr 13:00-18:00",
    ],
)
def test_valid_hours(value: str) -> None:
    assert is_valid_opening_hours(value)


@pytest.mark.parametrize(
    "value",
    [
        "",
        "Mo-Fr whenever",
        "Mo-Fr",
        "Mo-Fr 10:00-19:00; Xx 10:00-12:00",
        "Mo-Fr 99:00-19:00",
        "Mo-Fr 10:00",
        "Mo-Fr 10:00 until 19:00",
        "Mon-Fri 10:00-19:00",  # full day names not in the subset
    ],
)
def test_invalid_hours(value: str) -> None:
    assert not is_valid_opening_hours(value)
