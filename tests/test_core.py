import codecs

import pytest

from srtar.core import (
    FixOptions,
    SrtError,
    check_text,
    clean_line,
    decode_bytes,
    fix_text,
    format_timestamp,
    merge_gaps,
    parse_srt,
    parse_timestamp,
    render_srt,
    shift_cues,
    wrap_line,
)

SIMPLE = """1
00:00:01,000 --> 00:00:03,000
Hello there

2
00:00:04,000 --> 00:00:06,500
General Kenobi
"""


def test_decode_utf8_with_bom():
    decoded = decode_bytes(codecs.BOM_UTF8 + SIMPLE.encode("utf-8"))
    assert decoded.encoding == "utf-8-sig"
    assert decoded.text.startswith("1\n00:00:01,000")


def test_decode_utf16_with_bom():
    decoded = decode_bytes(SIMPLE.encode("utf-16"))
    assert decoded.encoding == "utf-16"
    assert "General Kenobi" in decoded.text


def test_decode_utf16_without_bom():
    decoded = decode_bytes(SIMPLE.encode("utf-16-le"))
    assert decoded.encoding == "utf-16-le"


def test_decode_cp1256_arabic():
    decoded = decode_bytes("إزيك يا صاحبي".encode("cp1256"))
    assert decoded.encoding == "cp1256"
    assert "إزيك" in decoded.text
    assert decoded.notes == ["not valid UTF-8"]


def test_decode_latin1_fallback():
    decoded = decode_bytes("café au lait".encode("latin-1"))
    assert decoded.text == "café au lait"
    assert decoded.encoding in ("cp1256", "cp1252", "latin-1")


def test_parse_basic_file():
    cues, issues = parse_srt(SIMPLE)
    assert len(cues) == 2
    assert cues[0].start_ms == 1000
    assert cues[0].end_ms == 3000
    assert cues[1].lines == ["General Kenobi"]
    assert issues == []


def test_parse_accepts_decimal_point_and_short_hours():
    cues, _ = parse_srt("1\n0:00:01.5 --> 00:00:03.250\nHi\n")
    assert cues[0].start_ms == 1500
    assert cues[0].end_ms == 3250


def test_parse_accepts_missing_milliseconds():
    assert parse_timestamp("00:00:07") == 7000
    assert parse_timestamp("01:02:03,4") == 3_723_400


def test_parse_skips_block_without_timing():
    text = "1\nno timing here\n\n2\n00:00:01,000 --> 00:00:02,000\nHi\n"
    cues, issues = parse_srt(text)
    assert len(cues) == 1
    assert issues[0].kind == "structure"


def test_parse_raises_on_garbage():
    with pytest.raises(SrtError):
        parse_srt("this is not a subtitle file at all\n")


def test_format_timestamp_roundtrip():
    assert format_timestamp(3_723_045) == "01:02:03,045"
    assert parse_timestamp(format_timestamp(3_723_045)) == 3_723_045
    assert format_timestamp(-500) == "00:00:00,000"


def test_clean_line_strips_markup():
    assert clean_line("<i>Hello</i>") == ("Hello", 1)
    assert clean_line("[Music]")[0] == ""
    assert clean_line("Hi &amp; bye") == ("Hi & bye", 1)
    assert clean_line("plain line") == ("plain line", 0)
    assert clean_line("  spaced   out  ") == ("spaced out", 0)


def test_wrap_line_respects_word_boundaries():
    text = "I told you already, I was at the studio until midnight"
    lines = wrap_line(text, 20)
    assert all(len(line) <= 20 for line in lines)
    assert " ".join(lines) == text


def test_wrap_line_splits_very_long_word():
    lines = wrap_line("a" * 45, 20)
    assert lines == ["a" * 20, "a" * 20, "a" * 5]


def test_fix_drops_cue_that_was_only_music():
    text = "1\n00:00:01,000 --> 00:00:02,000\n[Music]\n\n2\n00:00:03,000 --> 00:00:04,000\nHi\n"
    fixed, stats = fix_text(text)
    assert stats.removed == 1
    assert fixed.startswith("1\n00:00:03,000 --> 00:00:04,000\nHi")


def test_fix_renumbers_and_repairs_overlap():
    text = (
        "7\n00:00:01,000 --> 00:00:05,000\nFirst\n\n"
        "9\n00:00:03,000 --> 00:00:04,000\nSecond\n"
    )
    fixed, stats = fix_text(text)
    assert stats.overlaps_fixed == 1
    assert fixed.splitlines()[0] == "1"
    assert "00:00:01,000 --> 00:00:03,000" in fixed
    assert stats.cues_out == 2


def test_fix_repairs_reversed_timing():
    fixed, stats = fix_text("1\n00:00:09,000 --> 00:00:05,000\nHi\n")
    assert stats.bad_timings == 1
    assert "00:00:09,000 --> 00:00:09,500" in fixed


def test_shift_moves_cues_and_clamps_at_zero():
    cues, _ = parse_srt(SIMPLE)
    shift_cues(cues, -2.0)
    assert cues[0].start_ms == 0
    assert cues[1].start_ms == 2000
    shift_cues(cues, 1.5)
    assert cues[1].start_ms == 3500


def test_merge_gaps_closes_only_small_gaps():
    text = (
        "1\n00:00:01,000 --> 00:00:02,000\nA\n\n"
        "2\n00:00:02,200 --> 00:00:03,000\nB\n\n"
        "3\n00:00:06,000 --> 00:00:07,000\nC\n"
    )
    cues, _ = parse_srt(text)
    closed = merge_gaps(cues, 300)
    assert closed == 1
    assert cues[0].end_ms == 2200
    assert cues[1].end_ms == 3000


def test_fix_output_parses_back_and_stays_in_order():
    with open("examples/broken.srt", "rb") as handle:
        decoded = decode_bytes(handle.read())
    fixed, _ = fix_text(decoded.text, FixOptions(max_line=42))
    cues, issues = parse_srt(fixed)
    assert issues == []
    assert cues[0].index == 1
    for previous, current in zip(cues, cues[1:]):
        assert current.start_ms >= previous.end_ms
        assert current.end_ms > current.start_ms
    assert all(len(line) <= 42 for cue in cues for line in cue.lines)


def test_render_is_stable():
    cues, _ = parse_srt(SIMPLE)
    assert render_srt(cues) == SIMPLE


def test_check_reports_every_problem_kind():
    text = (
        "5\n00:00:05,000 --> 00:00:09,000\n<i>A very long line that goes past the limit of forty two characters</i>\n\n"
        "6\n00:00:08,000 --> 00:00:04,000\nB\n"
    )
    kinds = {issue.kind for issue in check_text(text)}
    assert {"numbering", "timing", "overlap", "line-length", "tag"} <= kinds


def test_check_clean_file_reports_nothing():
    assert check_text(SIMPLE) == []


def test_check_flags_html_entities_and_spacing():
    text = "1\n00:00:01,000 --> 00:00:02,000\nHello &amp;  bye \n"
    kinds = {issue.kind for issue in check_text(text)}
    assert "tag" in kinds
    assert "spacing" in kinds


def test_fix_separates_cues_that_start_at_the_same_moment():
    text = (
        "1\n00:00:00,000 --> 00:00:02,000\nFirst\n\n"
        "2\n00:00:00,000 --> 00:00:03,000\nSecond\n"
    )
    fixed, stats = fix_text(text)
    cues, issues = parse_srt(fixed)
    assert issues == []
    assert stats.overlaps_fixed == 1
    assert cues[0].end_ms == cues[1].start_ms
    assert cues[1].end_ms > cues[1].start_ms
    assert check_text(fixed) == []
