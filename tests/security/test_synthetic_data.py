"""Guard for AGENTS.md rule 1: every codice fiscale in the repo must be fake.

A fake code has the TST prefix and a WRONG check character, so it can never
match a real person.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCANNED = [
    *(ROOT / "tests").rglob("*.json"),
    *(ROOT / "tests").rglob("*.py"),
    *(ROOT / "deploy").rglob("*.json"),
    *(ROOT / "docs").rglob("*.md"),
]
CF = re.compile(
    r"\b[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]\b"
)

# Official odd-position values: digits 0-9, then letters A-Z.
_ODD_VALUES = (1, 0, 5, 7, 9, 13, 15, 17, 19, 21) * 2 + (
    2, 4, 18, 20, 11, 3, 6, 8, 12, 14, 16, 10, 22, 25, 24, 23,
)  # fmt: skip
_ODD = dict(zip("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", _ODD_VALUES, strict=True))
_EVEN = {
    **{str(i): i for i in range(10)},
    **{c: i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")},
}


def valid_check_char(code: str) -> str:
    total = sum(_ODD[c] if i % 2 == 0 else _EVEN[c] for i, c in enumerate(code[:15]))
    return chr(65 + total % 26)


def _codes() -> list[tuple[str, str]]:
    found = []
    for path in SCANNED:
        for code in CF.findall(path.read_text(encoding="utf-8", errors="ignore")):
            found.append((path.relative_to(ROOT).as_posix(), code))
    return found


def test_scanner_finds_the_fixture_codes() -> None:
    assert len(_codes()) >= 2


@pytest.mark.parametrize(("path", "code"), _codes())
def test_every_codice_fiscale_is_obviously_fake(path: str, code: str) -> None:
    assert code.startswith("TST"), (path, code)
    assert code[15] != valid_check_char(code), (path, "check character is valid")
