import os

from click.testing import CliRunner

from srtar.cli import cli

BROKEN = (
    "1\n00:00:01.500 --> 00:00:02,000\n<i>Hello</i>\n\n"
    "2\n00:00:01,800 --> 00:00:03,000\nA line that is clearly far too long to fit in forty two characters\n"
)
CLEAN = "1\n00:00:01,000 --> 00:00:02,000\nHello\n"


def write(tmp_path, name, text, encoding="utf-8"):
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return str(path)


def test_fix_writes_default_output(tmp_path):
    source = write(tmp_path, "movie.srt", BROKEN)
    result = CliRunner().invoke(cli, ["fix", source])
    assert result.exit_code == 0
    expected = str(tmp_path / "movie.fixed.srt")
    assert os.path.exists(expected)
    assert "movie.fixed.srt" in result.output
    assert "cues: 2 in, 2 out" in result.output


def test_fix_output_option(tmp_path):
    source = write(tmp_path, "movie.srt", BROKEN)
    target = str(tmp_path / "out.srt")
    result = CliRunner().invoke(cli, ["fix", source, "--output", target])
    assert result.exit_code == 0
    written = open(target, encoding="utf-8").read()
    assert written.startswith("1\n00:00:01,500 --> 00:00:01,800\nHello")
    assert "<i>" not in written


def test_fix_in_place(tmp_path):
    source = write(tmp_path, "movie.srt", BROKEN)
    result = CliRunner().invoke(cli, ["fix", source, "--in-place", "--max", "20"])
    assert result.exit_code == 0
    text = open(source, encoding="utf-8").read()
    assert "<i>" not in text
    assert all(len(line) <= 20 for line in text.splitlines() if "-->" not in line and not line.isdigit())


def test_fix_rejects_conflicting_output_flags(tmp_path):
    source = write(tmp_path, "movie.srt", BROKEN)
    result = CliRunner().invoke(cli, ["fix", source, "--in-place", "--output", "x.srt"])
    assert result.exit_code == 2
    assert "either --in-place or --output" in result.output


def test_check_exits_nonzero_on_problems(tmp_path):
    source = write(tmp_path, "movie.srt", BROKEN)
    result = CliRunner().invoke(cli, ["check", source])
    assert result.exit_code == 1
    assert "issues found" in result.output


def test_check_exits_zero_on_clean_file(tmp_path):
    source = write(tmp_path, "movie.srt", CLEAN)
    result = CliRunner().invoke(cli, ["check", source])
    assert result.exit_code == 0
    assert "no problems found" in result.output


def test_check_reports_encoding(tmp_path):
    source = write(tmp_path, "arabic.srt", "1\n00:00:01,000 --> 00:00:02,000\nإزيك\n", encoding="cp1256")
    result = CliRunner().invoke(cli, ["check", source])
    assert "cp1256" in result.output


def test_fix_refuses_empty_file(tmp_path):
    source = write(tmp_path, "empty.srt", "   \n")
    result = CliRunner().invoke(cli, ["fix", source])
    assert result.exit_code == 1
    assert "is empty" in result.output


def test_fix_reports_a_write_failure(tmp_path):
    source = write(tmp_path, "movie.srt", CLEAN)
    target = str(tmp_path / "missing" / "out.srt")
    result = CliRunner().invoke(cli, ["fix", source, "--output", target])
    assert result.exit_code == 1
    assert "cannot write" in result.output
