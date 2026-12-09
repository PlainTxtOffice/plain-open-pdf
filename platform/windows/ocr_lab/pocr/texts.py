"""The lines of text that training pages show.

Most lines are runs of words from public-domain books, so that the network
sees ordinary English. The rest are made up: numbers, dates, money, email
and web addresses, codes, and capitals. Without them a network that reads
context learns English too well and misreads what is not a word.
"""

from __future__ import annotations

import re
import string
from typing import TYPE_CHECKING

from pocr.charset import CHARACTERS

if TYPE_CHECKING:
    import random
    from pathlib import Path

#: Characters the model does not have, by code point, and what stands for
#: them: curly quotes, dashes, the ellipsis, the no-break space, ligatures,
#: and angle quotes.
_FOLDED = {
    0x2018: "'",
    0x2019: "'",
    0x201A: ",",
    0x201C: '"',
    0x201D: '"',
    0x201E: '"',
    0x2010: "-",
    0x2011: "-",
    0x2012: "-",
    0x2013: "-",
    0x2014: "-",
    0x2015: "-",
    0x2026: "...",
    0x00A0: " ",
    0xFB00: "ff",
    0xFB01: "fi",
    0xFB02: "fl",
    0xFB03: "ffi",
    0xFB04: "ffl",
    0x00AB: '"',
    0x00BB: '"',
    # Project Gutenberg marks italics with underscores around the words.
    0x005F: "",
}
_KNOWN = frozenset(CHARACTERS)
_START = re.compile(r"\*\*\* ?START OF TH(?:E|IS) PROJECT GUTENBERG[^\n]*\n")
_END = re.compile(r"\*\*\* ?END OF TH(?:E|IS) PROJECT GUTENBERG")
#: How many of every hundred lines are made up, not taken from a book.
MADE_UP_SHARE = 30
_MAX_WORDS = 14
_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Sept",
    "Oct",
    "Nov",
    "Dec",
]
_DOMAINS = ("com", "org", "net", "edu", "gov", "co.uk", "io")


def fold(text: str) -> str:
    """Return text with the characters the model lacks replaced or dropped.

    Every run of white space, line ends included, becomes one space.
    """
    spaced = " ".join(text.split())
    folded = "".join(_FOLDED.get(ord(c), c) for c in spaced)
    return "".join(character for character in folded if character in _KNOWN)


def book_words(path: Path) -> list[str]:
    """Return the words of a Project Gutenberg text, without its notices."""
    text = path.read_text(encoding="utf-8", errors="replace")
    start = _START.search(text)
    if start:
        text = text[start.end() :]
    end = _END.search(text)
    if end:
        text = text[: end.start()]
    return [word for word in fold(text).split() if word]


def _digits(rng: random.Random, count: int) -> str:
    return "".join(rng.choice(string.digits) for _ in range(count))


def _letters(rng: random.Random, count: int, alphabet: str) -> str:
    return "".join(rng.choice(alphabet) for _ in range(count))


def _number(rng: random.Random) -> str:
    whole = f"{rng.randrange(10 ** rng.randint(1, 7)):,}"
    kind = rng.randrange(6)
    if kind == 0:
        return whole.replace(",", "")
    if kind == 1:
        return f"{whole}.{_digits(rng, 2)}"
    if kind == 2:  # noqa: PLR2004 - one of six kinds
        return f"{rng.choice('$£€')}{whole}.{_digits(rng, 2)}"
    if kind == 3:  # noqa: PLR2004
        return f"{rng.randrange(1000) / 10}%"
    if kind == 4:  # noqa: PLR2004
        return f"({whole})"
    return f"-{whole}"


def _date(rng: random.Random) -> str:
    day, month, year = (
        rng.randint(1, 28),
        rng.randint(1, 12),
        rng.randint(1900, 2030),
    )
    kind = rng.randrange(4)
    if kind == 0:
        return f"{month}/{day}/{year}"
    if kind == 1:
        return f"{year}-{month:02d}-{day:02d}"
    if kind == 2:  # noqa: PLR2004 - one of four kinds
        return f"{rng.choice(_MONTHS)} {day}, {year}"
    return f"{day} {rng.choice(_MONTHS)} {year}"


def _address(rng: random.Random, words: list[str]) -> str:
    def name() -> str:
        word = re.sub(r"[^a-z]", "", rng.choice(words).lower())
        return word or _letters(rng, 5, string.ascii_lowercase)

    domain = f"{name()}.{rng.choice(_DOMAINS)}"
    kind = rng.randrange(3)
    if kind == 0:
        return f"{name()}.{name()}@{domain}"
    if kind == 1:
        return f"https://www.{domain}/{name()}/{name()}?id={_digits(rng, 4)}"
    return f"www.{domain}"


def _code(rng: random.Random) -> str:
    kind = rng.randrange(5)
    upper = string.ascii_uppercase
    if kind == 0:
        return f"{_letters(rng, 3, upper)}-{_digits(rng, 5)}"
    if kind == 1:
        return _letters(rng, rng.randint(6, 12), upper + string.digits)
    if kind == 2:  # noqa: PLR2004 - one of five kinds
        return f"({_digits(rng, 3)}) {_digits(rng, 3)}-{_digits(rng, 4)}"
    if kind == 3:  # noqa: PLR2004
        return (
            f"{rng.randint(1, 12)}:{_digits(rng, 2)} {rng.choice(['AM', 'PM'])}"
        )
    return _letters(rng, rng.randint(3, 10), CHARACTERS.replace(" ", ""))


def made_up_line(rng: random.Random, words: list[str]) -> str:
    """Return a line of numbers, dates, addresses, codes, and capitals."""
    makers = (
        lambda: _number(rng),
        lambda: _date(rng),
        lambda: _address(rng, words),
        lambda: _code(rng),
        lambda: rng.choice(words).upper(),
        lambda: rng.choice(words).capitalize(),
        lambda: f"{rng.choice(words)}{rng.choice(':;,.!?')}",
        lambda: f"{rng.choice('§•©')} {rng.choice(words)}",
        lambda: f"{rng.randint(-40, 120)}°",
    )
    parts = [rng.choice(makers)() for _ in range(rng.randint(1, 6))]
    return fold(" ".join(parts))


def book_line(rng: random.Random, words: list[str]) -> str:
    """Return a run of consecutive words from a book."""
    count = rng.randint(1, _MAX_WORDS)
    start = rng.randrange(max(1, len(words) - count))
    return " ".join(words[start : start + count])


def line(rng: random.Random, words: list[str]) -> str:
    """Return one line of training text, never empty."""
    while True:
        made_up = rng.randrange(100) < MADE_UP_SHARE
        text = made_up_line(rng, words) if made_up else book_line(rng, words)
        if text.strip():
            return text.strip()
