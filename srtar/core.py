"""Parsing, cleaning and checking for SRT subtitle files.

Everything here works on text and lists of cues, so it can be tested without
touching the filesystem.
"""

from __future__ import annotations

import codecs
import html
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

DEFAULT_MAX_LINE = 42
MIN_CUE_MS = 500

_TIMESTAMP = re.compile(
    r"(?P<h>\d{1,3})\s*:\s*(?P<m>\d{1,2})\s*:\s*(?P<s>\d{1,2})"
    r"(?:\s*[,.](?P<frac>\d{1,3}))?"
)
_ARROW = re.compile(r"\s*-{1,3}>\s*")
_TAG = re.compile(r"</?[A-Za-z][^>]*>")
_CURLY = re.compile(r"\{\\[^}]*\}")
_BRACKET_CUE = re.compile(r"\[[^\]]*\]")
_MUSIC = re.compile(r"[\u266a\u266b\u266c]+")
_SPACES = re.compile(r"[ \t\u00a0]{2,}|[\t\u00a0]")
_ARABIC = re.compile(r"[\u0600-\u06ff]")

# Codes tried when the bytes are not valid UTF-8. cp1256 covers Arabic
# subtitle files saved by Windows tools, cp1252 covers Western ones.
_LEGACY_ENCODINGS = ("cp1256", "cp1252", "latin-1")


class SrtError(Exception):
    """Raised when the input cannot be read as an SRT file at all."""


@dataclass
class Cue:
    index: int
    start_ms: int
    end_ms: int
    lines: List[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


@dataclass
class Issue:
    kind: str
    cue: Optional[int]
    message: str

    def render(self) -> str:
        if self.cue is None:
            return self.message
        return "cue %d: %s" % (self.cue, self.message)


@dataclass
class Decoded:
    text: str
    encoding: str
    notes: List[str] = field(default_factory=list)


@dataclass
class FixOptions:
    max_line: int = DEFAULT_MAX_LINE
    shift_seconds: float = 0.0
    merge_gaps_ms: Optional[int] = None


@dataclass
class FixStats:
    cues_in: int = 0
    cues_out: int = 0
    removed: int = 0
    wrapped_lines: int = 0
    timings_normalized: int = 0
    overlaps_fixed: int = 0
    bad_timings: int = 0
    gaps_closed: int = 0
    tags_removed: int = 0
    shifted_ms: int = 0


# ---------------------------------------------------------------- encoding


def _looks_like_utf16(data: bytes) -> Optional[str]:
    sample = data[:4096]
    if len(sample) < 8:
        return None
    even = sample[0::2].count(0)
    odd = sample[1::2].count(0)
    half = len(sample) // 2
    if odd > half * 0.3 and even < half * 0.05:
        return "utf-16-le"
    if even > half * 0.3 and odd < half * 0.05:
        return "utf-16-be"
    return None


def decode_bytes(data: bytes) -> Decoded:
    """Decode subtitle bytes, reporting the encoding that was used."""
    if data.startswith(codecs.BOM_UTF8):
        return Decoded(data.decode("utf-8-sig"), "utf-8-sig", ["UTF-8 BOM"])
    if data.startswith(codecs.BOM_UTF16_LE) or data.startswith(codecs.BOM_UTF16_BE):
        return Decoded(data.decode("utf-16"), "utf-16", ["UTF-16 BOM"])

    guessed = _looks_like_utf16(data)
    if guessed:
        try:
            return Decoded(data.decode(guessed), guessed, ["UTF-16 without BOM"])
        except UnicodeDecodeError:
            pass

    try:
        return Decoded(data.decode("utf-8"), "utf-8")
    except UnicodeDecodeError:
        pass

    best = None
    for name in _LEGACY_ENCODINGS:
        try:
            text = data.decode(name)
        except UnicodeDecodeError:
            continue
        if best is None:
            best = (name, text)
        if name == "cp1256" and _ARABIC.search(text):
            return Decoded(text, name, ["not valid UTF-8"])
    if best is not None:
        return Decoded(best[1], best[0], ["not valid UTF-8"])
    raise SrtError("could not decode the file with any known encoding")


def read_srt(path: str) -> Decoded:
    with open(path, "rb") as handle:
        data = handle.read()
    if not data.strip():
        raise SrtError("%s is empty" % path)
    return decode_bytes(data)


# ---------------------------------------------------------------- timestamps


def parse_timestamp(value: str) -> Optional[int]:
    match = _TIMESTAMP.search(value)
    if not match:
        return None
    hours = int(match.group("h"))
    minutes = int(match.group("m"))
    seconds = int(match.group("s"))
    frac = match.group("frac") or "0"
    millis = int(frac.ljust(3, "0"))
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis


def format_timestamp(ms: int) -> str:
    if ms < 0:
        ms = 0
    hours, rest = divmod(ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    seconds, millis = divmod(rest, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, seconds, millis)


# ---------------------------------------------------------------- parsing


def _split_blocks(text: str) -> List[List[str]]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\ufeff", "")
    blocks: List[List[str]] = []
    current: List[str] = []
    for raw in text.split("\n"):
        line = raw.rstrip()
        if line.strip() == "":
            if current:
                blocks.append(current)
                current = []
            continue
        current.append(line)
    if current:
        blocks.append(current)
    return blocks


def parse_srt(text: str) -> Tuple[List[Cue], List[Issue]]:
    """Parse SRT text into cues, collecting problems along the way."""
    cues: List[Cue] = []
    issues: List[Issue] = []

    for number, block in enumerate(_split_blocks(text), start=1):
        index: Optional[int] = None
        rest = list(block)
        if rest and rest[0].strip().isdigit():
            index = int(rest[0].strip())
            rest = rest[1:]

        timing_at = None
        for position, line in enumerate(rest):
            if _ARROW.search(line):
                timing_at = position
                break
        if timing_at is None:
            issues.append(
                Issue("structure", index or number, "block has no timing line, skipped")
            )
            continue

        timing_line = rest[timing_at]
        halves = _ARROW.split(timing_line, maxsplit=1)
        left = halves[0]
        right = halves[1] if len(halves) > 1 else ""
        start = parse_timestamp(left)
        end = parse_timestamp(right)
        if start is None or end is None:
            issues.append(
                Issue("structure", index or number, "timing line is not readable: %s" % timing_line.strip())
            )
            continue

        body = rest[timing_at + 1 :]
        cues.append(Cue(index if index is not None else number, start, end, body))

    if not cues:
        raise SrtError("no subtitle blocks found")
    return cues, issues


# ---------------------------------------------------------------- cleaning


def clean_line(line: str) -> Tuple[str, int]:
    """Strip markup and stray whitespace from one subtitle line.

    Returns the cleaned line and 1 when markup was removed, 0 otherwise.
    """
    markup = 0
    if (
        _CURLY.search(line)
        or _TAG.search(line)
        or _BRACKET_CUE.search(line)
        or _MUSIC.search(line)
    ):
        markup = 1
    unescaped = html.unescape(line)
    if unescaped != line:
        markup = 1
    line = _CURLY.sub("", unescaped)
    line = _TAG.sub("", line)
    line = _BRACKET_CUE.sub(" ", line)
    line = _MUSIC.sub("", line)
    line = _SPACES.sub(" ", line).strip()
    return line, markup


def wrap_line(text: str, max_chars: int = DEFAULT_MAX_LINE) -> List[str]:
    """Wrap one line at word boundaries so no line is longer than max_chars."""
    if max_chars <= 0 or len(text) <= max_chars:
        return [text]
    lines: List[str] = []
    current = ""
    for word in text.split(" "):
        candidate = word if not current else current + " " + word
        if len(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            lines.append(current)
        while len(word) > max_chars:
            lines.append(word[:max_chars])
            word = word[max_chars:]
        current = word
    if current:
        lines.append(current)
    return lines


# ---------------------------------------------------------------- fixing


def shift_cues(cues: List[Cue], seconds: float) -> int:
    delta = int(round(seconds * 1000))
    if delta == 0:
        return 0
    for cue in cues:
        cue.start_ms = max(0, cue.start_ms + delta)
        cue.end_ms = max(0, cue.end_ms + delta)
        if cue.end_ms <= cue.start_ms:
            cue.end_ms = cue.start_ms + MIN_CUE_MS
    return delta


def merge_gaps(cues: List[Cue], threshold_ms: int) -> int:
    closed = 0
    for current, following in zip(cues, cues[1:]):
        gap = following.start_ms - current.end_ms
        if 0 < gap <= threshold_ms:
            current.end_ms = following.start_ms
            closed += 1
    return closed


def fix_cues(cues: List[Cue], options: FixOptions) -> Tuple[List[Cue], FixStats]:
    stats = FixStats(cues_in=len(cues))
    fixed: List[Cue] = []

    for cue in cues:
        lines: List[str] = []
        for raw in cue.lines:
            cleaned, removed = clean_line(raw)
            stats.tags_removed += removed
            if not cleaned:
                continue
            for piece in wrap_line(cleaned, options.max_line):
                lines.append(piece)
        if not lines:
            stats.removed += 1
            continue

        start, end = cue.start_ms, cue.end_ms
        if end <= start:
            end = start + MIN_CUE_MS
            stats.bad_timings += 1
        if fixed and start < fixed[-1].end_ms:
            previous = fixed[-1]
            if start > previous.start_ms:
                previous.end_ms = start
            else:
                previous.end_ms = previous.start_ms + MIN_CUE_MS
            # Shortening the earlier cue is the gentler repair, but it cannot
            # always make room: when the earlier cue starts at the same moment
            # it keeps its minimum length, and this cue has to start after it.
            if start < previous.end_ms:
                start = previous.end_ms
                if end <= start:
                    end = start + MIN_CUE_MS
            stats.overlaps_fixed += 1
        fixed.append(Cue(len(fixed) + 1, start, end, lines))

    if options.shift_seconds:
        stats.shifted_ms = shift_cues(fixed, options.shift_seconds)
    if options.merge_gaps_ms is not None:
        stats.gaps_closed = merge_gaps(fixed, options.merge_gaps_ms)

    for number, cue in enumerate(fixed, start=1):
        cue.index = number
    stats.cues_out = len(fixed)
    stats.wrapped_lines = sum(max(0, len(c.lines) - 1) for c in fixed)
    return fixed, stats


def render_srt(cues: List[Cue]) -> str:
    blocks = []
    for cue in cues:
        body = "\n".join(cue.lines)
        blocks.append(
            "%d\n%s --> %s\n%s" % (cue.index, format_timestamp(cue.start_ms), format_timestamp(cue.end_ms), body)
        )
    return "\n\n".join(blocks) + "\n"


def fix_text(text: str, options: Optional[FixOptions] = None) -> Tuple[str, FixStats]:
    options = options or FixOptions()
    cues, _ = parse_srt(text)
    fixed, stats = fix_cues(cues, options)
    if not fixed:
        raise SrtError("every subtitle block was empty after cleaning")
    return render_srt(fixed), stats


# ---------------------------------------------------------------- checking


def check_text(text: str, max_line: int = DEFAULT_MAX_LINE) -> List[Issue]:
    """List every problem found in the subtitle text, without changing it."""
    cues, issues = parse_srt(text)
    found = list(issues)

    previous: Optional[Cue] = None
    expected = 1
    for position, cue in enumerate(cues):
        block = position + 1
        if cue.index != expected:
            found.append(
                Issue("numbering", block, "numbered %d, expected %d" % (cue.index, expected))
            )
        expected = cue.index + 1

        if cue.end_ms <= cue.start_ms:
            found.append(
                Issue(
                    "timing",
                    block,
                    "ends at %s, before it starts at %s"
                    % (format_timestamp(cue.end_ms), format_timestamp(cue.start_ms)),
                )
            )
        if previous is not None and cue.start_ms < previous.end_ms:
            found.append(
                Issue(
                    "overlap",
                    block,
                    "starts at %s, before cue %d ends at %s"
                    % (
                        format_timestamp(cue.start_ms),
                        block - 1,
                        format_timestamp(previous.end_ms),
                    ),
                )
            )
        previous = cue

        if not any(line.strip() for line in cue.lines):
            found.append(Issue("structure", block, "cue has no text"))

        for number, line in enumerate(cue.lines, start=1):
            if len(line) > max_line:
                found.append(
                    Issue(
                        "line-length",
                        block,
                        "line %d is %d characters (limit %d)"
                        % (number, len(line), max_line),
                    )
                )
            if _TAG.search(line) or _BRACKET_CUE.search(line) or _MUSIC.search(line):
                found.append(
                    Issue("tag", block, "line %d still contains markup: %s" % (number, line.strip()))
                )
            if line != line.strip() or _SPACES.search(line):
                found.append(
                    Issue("spacing", block, "line %d has stray whitespace" % number)
                )
            if html.unescape(line) != line:
                found.append(
                    Issue("tag", block, "line %d contains HTML entities" % number)
                )

    return found
