"""The characters the English model reads."""

from __future__ import annotations

#: Printable ASCII, then the few other signs common in English documents.
#: Class 0 is the blank between characters, so class n is `CHARACTERS[n - 1]`.
CHARACTERS: str = "".join(chr(code) for code in range(0x20, 0x7F)) + "£€§°•©"
