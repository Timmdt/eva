"""Explicit German readings for clock times and euro amounts in speech only."""

from __future__ import annotations

import re

from .math_text import PROTECTED

_SMALL = (
    "null",
    "eins",
    "zwei",
    "drei",
    "vier",
    "fünf",
    "sechs",
    "sieben",
    "acht",
    "neun",
    "zehn",
    "elf",
    "zwölf",
    "dreizehn",
    "vierzehn",
    "fünfzehn",
    "sechzehn",
    "siebzehn",
    "achtzehn",
    "neunzehn",
)
_TENS = (
    "",
    "",
    "zwanzig",
    "dreißig",
    "vierzig",
    "fünfzig",
    "sechzig",
    "siebzig",
    "achtzig",
    "neunzig",
)
_SCALES = (
    (10**12, "Billion", "Billionen"),
    (10**9, "Milliarde", "Milliarden"),
    (10**6, "Million", "Millionen"),
)
_TIME = re.compile(
    r"(?<![\w:./\\])(?P<hour>[01]?\d|2[0-3]):(?P<minute>[0-5]\d)"
    r"(?::(?P<second>[0-5]\d))?[ \t]*Uhr\b",
    re.IGNORECASE,
)
_AMOUNT = (
    r"(?P<sign>[+−-]?)[ \t]*(?P<euros>\d{1,3}(?:[. \u00a0\u202f]\d{3})+|\d+)"
    r"(?:,(?P<cents>\d{1,2}))?"
)
_UNIT = r"(?:€|EUR\b|Euro\b)"
_LEFT = r"(?<![\w.,:/\\+−-])"
_RIGHT = r"(?![\w.,]\d|\w)"
_EURO_SUFFIX = re.compile(rf"{_LEFT}{_AMOUNT}[ \t]*{_UNIT}(?!\w)", re.IGNORECASE)
_EURO_PREFIX = re.compile(rf"(?<!\w){_UNIT}[ \t]*{_AMOUNT}{_RIGHT}", re.IGNORECASE)


def _integer(value: int) -> str:
    if value < 20:
        return _SMALL[value]
    if value < 100:
        tens, unit = divmod(value, 10)
        return ("ein" if unit == 1 else _SMALL[unit]) + "und" + _TENS[tens] if unit else _TENS[tens]
    if value < 1000:
        hundreds, rest = divmod(value, 100)
        return (
            ("ein" if hundreds == 1 else _SMALL[hundreds])
            + "hundert"
            + (_integer(rest) if rest else "")
        )
    if value < 10**6:
        thousands, rest = divmod(value, 1000)
        return (
            ("ein" if thousands == 1 else _integer(thousands))
            + "tausend"
            + (_integer(rest) if rest else "")
        )
    for scale, singular, plural in _SCALES:
        if value >= scale:
            count, rest = divmod(value, scale)
            prefix = "eine " + singular if count == 1 else _integer(count) + " " + plural
            return prefix + (" " + _integer(rest) if rest else "")
    raise ValueError("Ungültiger Zahlenwert.")


def _before_unit(value: int) -> str:
    words = _integer(value)
    return words[:-1] if words.endswith("eins") else words


def _clock(match: re.Match[str]) -> str:
    hour, minute = int(match["hour"]), int(match["minute"])
    words = _before_unit(hour) + " Uhr"
    if minute:
        words += " " + _integer(minute)
    if match["second"] is not None:
        second = int(match["second"])
        words += " und " + ("eine Sekunde" if second == 1 else _integer(second) + " Sekunden")
    return words


def _euros(match: re.Match[str]) -> str:
    digits = re.sub(r"[. \u00a0\u202f]", "", match["euros"])
    # Do not guess very large or malformed values; preserve their original text.
    if len(digits) > 15:
        return match[0]
    euros = int(digits)
    cents = int((match["cents"] or "0").ljust(2, "0"))
    sign = {"+": "plus ", "−": "minus ", "-": "minus ", "": ""}[match["sign"]]
    if euros == 0 and cents:
        return sign + _before_unit(cents) + " Cent"
    words = sign + _before_unit(euros) + " Euro"
    if cents:
        words += " und " + _before_unit(cents) + " Cent"
    return words


def _expand(text: str) -> str:
    text = _TIME.sub(_clock, text)
    text = _EURO_SUFFIX.sub(_euros, text)
    return _EURO_PREFIX.sub(_euros, text)


def expand_spoken_values(text: str) -> str:
    """Rewrite explicit units only; keep URLs, paths and dates literal."""
    parts, offset = [], 0
    for match in PROTECTED.finditer(text):
        parts.extend((_expand(text[offset : match.start()]), match[0]))
        offset = match.end()
    parts.append(_expand(text[offset:]))
    return "".join(parts)
