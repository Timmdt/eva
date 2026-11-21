"""Verbalize arithmetic for speech without evaluating or changing displayed text."""

from __future__ import annotations

import re

OPERATOR_WORDS = {
    "%": "Prozent",
    "+": "plus",
    "-": "minus",
    "−": "minus",
    "x": "mal",
    "X": "mal",
    "*": "mal",
    "×": "mal",
    "/": "geteilt durch",
    "÷": "geteilt durch",
    "=": "gleich",
}
OPERATOR_TOKEN = r"[%+−\-xX*×/÷=]"
OPERATOR_LIST = re.compile(
    rf"{OPERATOR_TOKEN}(?=\s|[,;]|$)"
    rf"(?:\s*[,;]?\s*(?:(?:und|oder)\s+)?{OPERATOR_TOKEN}(?=\s|[,;]|$))*"
)
# A single letter can be a variable; letters within words/model names cannot.
ATOM = r"(?:\d+(?:[.,]\d+)*|(?<!\w)[A-Za-z](?!\w)|[()])"
EXPRESSION = re.compile(
    rf"(?:(?<![\w./\\])|(?=[()])){ATOM}"
    rf"(?:\s*[%+−\-xX*×/÷=]\s*{ATOM})+(?:(?![\w/\\])|(?<=[()]))"
)
PROTECTED = re.compile(
    r"https?://\S+"
    r"|\bI/O\b"
    r"|(?<!\w)(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})(?!\w)"
    r"|(?<!\w)(?:[A-Za-z]:[\\/]|\.{1,2}/|~/|/(?=[A-Za-z_.]))[^\s,;!?]+",
    re.IGNORECASE,
)


def normalize_math_symbols(text: str) -> str:
    # These four pictographs are arithmetic, so preserve them before emoji removal.
    return text.translate(str.maketrans({"➕": "+", "➖": "−", "✖": "×", "➗": "÷", "🟰": "="}))


def operator_list_for_speech(text: str) -> str | None:
    """Recognize explicit operator-only input before Markdown can eat +, - or *."""
    value = text.strip()
    if not OPERATOR_LIST.fullmatch(value):
        return None
    return re.sub(OPERATOR_TOKEN, lambda m: OPERATOR_WORDS[m[0]], value)


def _expand(text: str, binary_only: bool) -> str:
    def expression(match):
        value = match[0]
        # x can be both an operand and an operator. Expand only the latter.
        value = re.sub(r"(?<=[\d)])\s*[xX]\s*(?=[\d(])", " mal ", value)
        value = re.sub(r"(?<=[\w)])\s+[xX]\s+(?=[\w(])", " mal ", value)
        return re.sub(
            r"[%+−\-*×/÷=]",
            lambda m: " modulo " if m[0] == "%" else f" {OPERATOR_WORDS[m[0]]} ",
            value,
        )

    text = EXPRESSION.sub(expression, text)
    if binary_only:
        return text

    def symbols(match):
        value = match[0]
        # Require three tokens in prose: 'Variable x = foo' is not a symbol list.
        if len(re.findall(OPERATOR_TOKEN, value)) < 3:
            return value
        return re.sub(OPERATOR_TOKEN, lambda m: OPERATOR_WORDS[m[0]], value)

    text = OPERATOR_LIST.sub(symbols, text)
    text = re.sub(r"(?<=\d)\s*%(?!\w)", " Prozent ", text)
    text = re.sub(r"(?<![\w.,/\\])[+−\-](?=\s*\d)", lambda m: OPERATOR_WORDS[m[0]] + " ", text)
    text = re.sub(r"(?<![\w+])\+(?![\w+])", " plus ", text)
    text = re.sub(r"(?<![<>=!])=(?![=>])", " gleich ", text)
    text = re.sub(r"(?<!\w)%(?!\w)", " Prozent ", text)
    text = text.replace("℃", "°C").replace("℉", "°F")
    text = re.sub(
        r"°[ \t]*(C(?:elsius)?|F(?:ahrenheit)?)\b",
        lambda m: " Grad Celsius " if m[1][0].upper() == "C" else " Grad Fahrenheit ",
        text,
        flags=re.IGNORECASE,
    )
    return text


def expand_math_for_speech(text: str, *, binary_only: bool = False) -> str:
    """Keep dates, paths and URLs literal; rewrite arithmetic in remaining spans."""
    parts = []
    offset = 0
    for match in PROTECTED.finditer(text):
        parts.extend((_expand(text[offset : match.start()], binary_only), match[0]))
        offset = match.end()
    parts.append(_expand(text[offset:], binary_only))
    return "".join(parts)
