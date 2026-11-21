from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .config import VoiceConfig
from .math_text import expand_math_for_speech, normalize_math_symbols, operator_list_for_speech
from .spoken_values import expand_spoken_values

WORD_RE = re.compile(r"[\wÄÖÜäöüß]+(?:[.][\wÄÖÜäöüß]+)*", re.UNICODE)
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
FENCE_RE = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
EMOJI_RE = re.compile(
    "[\U0001f000-\U0001faff\u2600-\u27bf\u2300-\u23ff\u2b00-\u2bff"
    "\u00a9\u00ae\u203c\u2049\u2122\u2139]"
)


def strip_emoji(text: str) -> str:
    """Remove pictograms rather than asking the speech model to interpret them."""
    text = re.sub(r"([0-9#*])\ufe0f?\u20e3", r"\1", text)
    text = EMOJI_RE.sub(" ", text)
    return re.sub("[\u200b-\u200d\ufe0e\ufe0f\u20e3\U000e0020-\U000e007f]", "", text)


ABBREVIATIONS = {
    "z.b.",
    "u.a.",
    "d.h.",
    "bzw.",
    "ca.",
    "dr.",
    "prof.",
    "etc.",
    "usw.",
    "z.",
    "b.",
    "u.",
    "a.",
    "d.",
    "h.",
    "ggf.",
    "evtl.",
    "inkl.",
    "exkl.",
    "bspw.",
    "nr.",
    "u.u.",
    "i.d.r.",
    "i.",
    "r.",
}
MONTHS = "januar|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember"

GERMAN_ABBREVIATIONS = (
    (r"z\.\s*b\.", "zum Beispiel"),
    (r"d\.\s*h\.", "das heißt"),
    (r"u\.\s*a\.", "unter anderem"),
    (r"u\.\s*u\.", "unter Umständen"),
    (r"i\.\s*d\.\s*r\.", "in der Regel"),
    (r"bzw\.", "beziehungsweise"),
    (r"ggf\.", "gegebenenfalls"),
    (r"evtl\.", "eventuell"),
    (r"bspw\.", "beispielsweise"),
    (r"ca\.", "circa"),
    (r"inkl\.", "inklusive"),
    (r"exkl\.", "exklusive"),
    (r"nr\.", "Nummer"),
    (r"dr\.", "Doktor"),
    (r"prof\.", "Professor"),
    (r"usw\.", "und so weiter"),
    (r"etc\.", "et cetera"),
)


def expand_german_abbreviations(text: str) -> str:
    """Expand spoken German without changing the text displayed to the user."""
    for pattern, words in GERMAN_ABBREVIATIONS:

        def replace(match):
            following = text[match.end() :].lstrip()
            terminal = not following.strip("\"'»”“)]} ")
            sentence_end = (
                pattern in {r"usw\.", r"etc\."} and bool(following) and following[0].isupper()
            )
            return words + ("." if terminal or sentence_end else "")

        text = re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", replace, text, flags=re.IGNORECASE)
    return text


def _finish_layout_line(match: re.Match[str]) -> str:
    line = match.group(1).strip()
    return line if not line or re.search(r'[.!?:;,]["\'»”“)]*$', line) else line + "."


def _load_rules(path: Path | None) -> dict[str, str]:
    if path is None or not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {str(key): str(replacement) for key, replacement in value.items() if replacement}


def sanitize_for_speech(
    text: str,
    *,
    read_code: bool = False,
    read_urls: bool = False,
    pronunciation_rules: dict[str, str] | None = None,
) -> str:
    """Bereinigt Modelltext und wendet Ausspracheregeln für TTS an."""
    spoken = strip_emoji(normalize_math_symbols(str(text or "")))
    spoken = operator_list_for_speech(spoken) or spoken
    if not read_urls:
        # Quellenblöcke gehören zur Textansicht, nicht in die gesprochene Antwort.
        # DOTALL entfernt auch Markdown-Links in den Folgezeilen vollständig.
        spoken = re.sub(
            r"(?ims)(^|\n|[.!?])\s*(?:quellen?|sources?)\s*:\s*.*\Z",
            r"\1 ",
            spoken,
        )
        spoken = re.sub(
            r"(?im)^\s*[-*]?\s*(?:https?:\/\/\S+|\[[^\]]+\]\(https?:\/\/[^)]+\))\s*$",
            " ",
            spoken,
        )
    if read_code:
        spoken = re.sub(r"```(?:\w+)?\s*(.*?)```", r" \1 ", spoken, flags=re.DOTALL)
    else:
        spoken = FENCE_RE.sub(" Codebeispiel ausgelassen. ", spoken)
    spoken = LINK_RE.sub(r"\1" if not read_urls else r"\1, \2", spoken)
    spoken = URL_RE.sub(
        (lambda match: " Link" + re.search(r"[.,;:!?]*$", match.group(0)).group(0) + " ")
        if not read_urls
        else lambda match: f" {match.group(0)} ",
        spoken,
    )
    spoken = re.sub(r"`([^`]+)`", r"\1", spoken)
    spoken = re.sub(r"(?m)^\s*\|?\s*:?-{3,}.*$", " ", spoken)
    spoken = re.sub(r"(?m)^.*\|.*\|.*$", " ", spoken)
    # Headings and list items need audible boundaries after Markdown is removed.
    spoken = re.sub(r"(?m)^([ \t]{0,3})\*[ \t]+", r"\1- ", spoken)
    # Interpret arithmetic stars before Markdown formatting strips them.
    spoken = expand_math_for_speech(spoken, binary_only=True)
    spoken = re.sub(r"[*_~]", "", spoken)
    spoken = re.sub(
        r"(?m)^[ \t]{0,3}(?:#{1,6}[ \t]+|[-+][ \t]+|\d+[.)][ \t]+)([^\n]+)",
        _finish_layout_line,
        spoken,
    )
    spoken = re.sub(r"(?m)^[ \t]*>[ \t]*", "", spoken)
    spoken = re.sub(r"([^\n]+)\n[ \t]*\n", lambda match: _finish_layout_line(match) + " ", spoken)
    spoken = re.sub(r"\[(?:LOAD_DOSSIER|WEB_SEARCH):[^\]]+\]", " ", spoken)
    spoken = re.sub(r"\.{3,}|…", ".", spoken)
    spoken = re.sub(r"([!?])[!?]+", r"\1", spoken)
    spoken = expand_german_abbreviations(spoken)
    spoken = expand_spoken_values(spoken)
    spoken = expand_math_for_speech(spoken)
    for source, replacement in sorted(
        (pronunciation_rules or {}).items(), key=lambda item: len(item[0]), reverse=True
    ):
        spoken = re.sub(rf"(?<!\w){re.escape(source)}(?!\w)", replacement, spoken)
    spoken = re.sub(r"\s+([.!?;,])(?=\s|$|[\"'”»)])", r"\1", " ".join(spoken.split())).strip()
    return spoken if WORD_RE.search(spoken) else ""


def _word_count(text: str) -> int:
    return len(WORD_RE.findall(text))


def _safe_sentence_boundaries(text: str) -> list[int]:
    boundaries: list[int] = []
    for match in re.finditer(r"[.!?]+[\"'»”“)]*(?=\s|$)", text):
        end = match.end()
        prefix = text[:end].rstrip().casefold()
        token = prefix.rsplit(" ", 1)[-1]
        if token in ABBREVIATIONS:
            continue
        dot = match.start()
        if text[dot] == "." and dot > 0 and dot + 1 < len(text):
            # A Markdown list marker is not the end of an utterance.
            if re.search(r"(?m)^[ \t]*\d+$", text[:dot]) and text[end : end + 1].isspace():
                continue
            if text[dot - 1].isdigit() and text[dot + 1].isdigit():
                continue
            # Ordinals and German dates are part of their sentence (3. Oktober).
            if text[dot - 1].isdigit() and re.match(
                rf"\s+(?:[a-zäöüß]|\d|(?i:{MONTHS})\b)", text[end:]
            ):
                continue
        url_start = max(text.rfind("http://", 0, end), text.rfind("https://", 0, end))
        if url_start >= 0 and " " not in text[url_start:end]:
            continue
        boundaries.append(end)
    return boundaries


def _soft_boundaries(text: str) -> list[int]:
    return [match.end() for match in re.finditer(r"[,;:](?=\s|$)", text)]


def _word_boundary(text: str, target: int, maximum: int) -> int | None:
    matches = list(WORD_RE.finditer(text))
    if len(matches) < target:
        return None
    index = min(maximum, len(matches)) - 1
    end = matches[index].end()
    following = re.search(r"\s", text[end:])
    return end + following.start() if following else end


class SpeechChunker:
    def __init__(self, config: VoiceConfig, *, clock=time.monotonic) -> None:
        self.config = config
        self.clock = clock
        self.rules = _load_rules(config.pronunciation_rules)
        self.reset()

    def reset(self) -> None:
        self.buffer = ""
        self.first = True
        self.buffer_started_at: float | None = None
        self._sources_started = False

    def _emit(self, end: int) -> str | None:
        raw = self.buffer[:end].strip()
        self.buffer = self.buffer[end:].lstrip()
        self.buffer_started_at = self.clock() if self.buffer else None
        spoken = sanitize_for_speech(
            raw,
            read_code=self.config.read_code,
            read_urls=self.config.read_urls,
            pronunciation_rules=self.rules,
        )
        if spoken:
            self.first = False
            return spoken
        return None

    def feed(self, fragment: str) -> list[str]:
        """Sammelt Stream-Text und gibt vollständig sprechbare Abschnitte frei."""
        if not fragment or self._sources_started:
            return []
        if not self.buffer:
            self.buffer_started_at = self.clock()
        self.buffer = strip_emoji(normalize_math_symbols(self.buffer + fragment))
        if not self.config.read_urls:
            source_header = re.search(
                r"(?im)(?:^|\n|[.!?])\s*(?:quellen?|sources?)\s*:\s*", self.buffer
            )
            if source_header:
                # Preserve punctuation before the footer, discard every later token.
                end = source_header.start()
                if self.buffer[end : end + 1] in ".!?":
                    end += 1
                self.buffer = self.buffer[:end]
                self._sources_started = True
        chunks: list[str] = []
        while True:
            minimum = (
                self.config.first_chunk_min_words if self.first else self.config.chunk_min_words
            )
            target = (
                self.config.first_chunk_target_words
                if self.first
                else self.config.chunk_target_words
            )
            words = _word_count(self.buffer)
            sentence_boundaries = _safe_sentence_boundaries(self.buffer)
            if not self.config.read_code:
                fences = [(match.start(), match.end()) for match in FENCE_RE.finditer(self.buffer)]
                sentence_boundaries = [
                    end
                    for end in sentence_boundaries
                    if not any(start < end <= stop for start, stop in fences)
                ]
            if self.config.sentence_lookahead and not self._sources_started:
                # A period at the current token boundary could still become a
                # decimal, abbreviation or URL. Final text is released by flush().
                sentence_boundaries = [end for end in sentence_boundaries if end < len(self.buffer)]
            if self.config.sentence_chunks_only:
                if not sentence_boundaries:
                    break
                group_minimum = self.config.sentence_group_min_words
                minimum_sentences = max(1, self.config.sentence_group_min_sentences)
                maximum_sentences = self.config.sentence_group_max_sentences
                if maximum_sentences:
                    maximum_sentences = max(minimum_sentences, maximum_sentences)
                eligible = [
                    end
                    for count, end in enumerate(sentence_boundaries, start=1)
                    if count >= minimum_sentences
                    and (
                        _word_count(self.buffer[:end]) >= group_minimum
                        or (maximum_sentences and count >= maximum_sentences)
                    )
                ]
                if not eligible:
                    break
                chunk = self._emit(eligible[0])
                if chunk:
                    chunks.append(chunk)
                continue
            if words < minimum:
                break
            sentence = [
                end for end in sentence_boundaries if _word_count(self.buffer[:end]) >= minimum
            ]
            if sentence:
                chunk = self._emit(sentence[0])
            else:
                soft = [
                    end
                    for end in _soft_boundaries(self.buffer)
                    if _word_count(self.buffer[:end]) >= target
                ]
                waited = (
                    self.buffer_started_at is not None
                    and (self.clock() - self.buffer_started_at) * 1000.0
                    >= self.config.max_chunk_wait_ms
                )
                if soft:
                    chunk = self._emit(soft[0])
                elif words >= self.config.chunk_max_words:
                    end = _word_boundary(self.buffer, target, self.config.chunk_max_words)
                    chunk = self._emit(end) if end else None
                elif waited and words >= minimum:
                    end = _word_boundary(
                        self.buffer, min(target, words), self.config.chunk_max_words
                    )
                    chunk = self._emit(end) if end else None
                else:
                    break
            if chunk:
                chunks.append(chunk)
            elif not self.buffer:
                break
        return [part for chunk in chunks for part in self._split_spoken(chunk)]

    def pause_after(self, text: str) -> int:
        """Additional inter-chunk silence; punctuation inside a chunk belongs to XTTS."""
        end = text.rstrip().rstrip("\"'»”“) ")
        if end.endswith((".", "!", "?")):
            return self.config.sentence_pause_ms
        if end.endswith((",", ";", ":")):
            return self.config.sentence_pause_ms // 2
        return 0  # A length-based split is not a semantic pause.

    def complete_response(self, text: str) -> list[str]:
        """Keep short replies together; bound long ones at sentence or clause ends."""
        spoken = sanitize_for_speech(
            text,
            read_code=self.config.read_code,
            read_urls=self.config.read_urls,
            pronunciation_rules=self.rules,
        )
        if not spoken:
            return []
        return self._split_spoken(spoken)

    def _split_spoken(self, spoken: str) -> list[str]:
        chunks: list[str] = []
        while spoken:
            word_matches = list(WORD_RE.finditer(spoken))
            limit = self.config.response_chunk_max_chars
            maximum = self.config.response_chunk_max_words
            if len(word_matches) > maximum:
                limit = min(limit, word_matches[maximum].start())
            if len(spoken) <= limit:
                chunks.append(spoken)
                break
            sentences = [end for end in _safe_sentence_boundaries(spoken) if end <= limit]
            clauses = [end for end in _soft_boundaries(spoken) if end <= limit]
            spaces = [
                match.start() for match in re.finditer(r"\s+", spoken) if match.start() <= limit
            ]
            if sentences or clauses or spaces:
                end = (sentences or clauses or spaces)[-1]
            else:
                # Do not pronounce one long identifier as multiple broken words.
                raise ValueError("TTS-Text enthält ein zu langes Wort oder einen Bezeichner.")
            chunks.append(spoken[:end].strip())
            spoken = spoken[end:].lstrip()
        return chunks

    def flush(self) -> list[str]:
        """Gibt den letzten Rest des Streaming-Puffers aus und setzt ihn zurück."""
        if not self.buffer.strip():
            self.reset()
            return []
        chunk = self._emit(len(self.buffer))
        self.reset()
        return self._split_spoken(chunk) if chunk else []
