"""Command line interface for srtar."""

from __future__ import annotations

import os
import sys
from typing import Optional

import click

from . import __version__
from .core import (
    DEFAULT_MAX_LINE,
    FixOptions,
    SrtError,
    check_text,
    decode_bytes,
    fix_text,
    parse_srt,
)


def _decode(path: str):
    try:
        with open(path, "rb") as handle:
            data = handle.read()
        if not data.strip():
            raise SrtError("%s is empty" % path)
        return decode_bytes(data)
    except SrtError as error:
        raise click.ClickException(str(error))
    except OSError as error:
        raise click.ClickException("cannot read %s: %s" % (path, error.strerror))


def _default_output(path: str) -> str:
    root, extension = os.path.splitext(path)
    return "%s.fixed%s" % (root, extension or ".srt")


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, "--version", "-V", prog_name="srtar")
def cli() -> None:
    """Clean up and inspect SRT subtitle files."""


@cli.command()
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=str))
@click.option(
    "--shift",
    type=float,
    default=0.0,
    metavar="SECONDS",
    help="Move every cue by this many seconds. Negative values move cues earlier.",
)
@click.option(
    "--max",
    "max_line",
    type=int,
    default=DEFAULT_MAX_LINE,
    show_default=True,
    metavar="CHARS",
    help="Wrap longer lines at word boundaries.",
)
@click.option(
    "--merge-gaps",
    "merge_gaps_ms",
    type=int,
    default=None,
    metavar="MS",
    help="Extend a cue to the next one when the gap is at most MS milliseconds.",
)
@click.option("--in-place", is_flag=True, help="Overwrite the input file.")
@click.option(
    "--output",
    "-o",
    type=click.Path(dir_okay=False, path_type=str),
    default=None,
    help="Write the result to this path instead of <name>.fixed.srt.",
)
def fix(
    path: str,
    shift: float,
    max_line: int,
    merge_gaps_ms: Optional[int],
    in_place: bool,
    output: Optional[str],
) -> None:
    """Clean a subtitle file and write the result."""
    if in_place and output:
        raise click.UsageError("use either --in-place or --output, not both")
    if max_line < 10:
        raise click.UsageError("--max must be at least 10 characters")

    decoded = _decode(path)
    try:
        fixed_text, stats = fix_text(
            decoded.text,
            FixOptions(
                max_line=max_line,
                shift_seconds=shift,
                merge_gaps_ms=merge_gaps_ms,
            ),
        )
    except SrtError as error:
        raise click.ClickException(str(error))

    destination = path if in_place else (output or _default_output(path))
    try:
        with open(destination, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(fixed_text)
    except OSError as error:
        raise click.ClickException("cannot write %s: %s" % (destination, error.strerror))

    click.echo("%s -> %s" % (path, destination))
    click.echo("encoding: %s -> utf-8" % decoded.encoding)
    click.echo("cues: %d in, %d out" % (stats.cues_in, stats.cues_out))
    if stats.removed:
        click.echo("removed: %d empty cue%s" % (stats.removed, "" if stats.removed == 1 else "s"))
    if stats.wrapped_lines:
        click.echo(
            "wrapped: %d line%s split at %d characters"
            % (stats.wrapped_lines, "" if stats.wrapped_lines == 1 else "s", max_line)
        )
    if stats.bad_timings:
        click.echo(
            "timing: %d reversed cue%s repaired"
            % (stats.bad_timings, "" if stats.bad_timings == 1 else "s")
        )
    if stats.overlaps_fixed:
        click.echo(
            "timing: %d overlap%s repaired"
            % (stats.overlaps_fixed, "" if stats.overlaps_fixed == 1 else "s")
        )
    if stats.shifted_ms:
        click.echo("shift: %+d ms" % stats.shifted_ms)
    if stats.gaps_closed:
        click.echo(
            "gaps: %d closed" % stats.gaps_closed
        )


@cli.command()
@click.argument("path", type=click.Path(exists=True, dir_okay=False, path_type=str))
@click.option(
    "--max",
    "max_line",
    type=int,
    default=DEFAULT_MAX_LINE,
    show_default=True,
    metavar="CHARS",
    help="Report lines longer than this.",
)
@click.option("--quiet", "-q", is_flag=True, help="Print the summary only.")
def check(path: str, max_line: int, quiet: bool) -> None:
    """Report problems in a subtitle file without changing it."""
    decoded = _decode(path)
    try:
        cues, _ = parse_srt(decoded.text)
        issues = check_text(decoded.text, max_line=max_line)
    except SrtError as error:
        raise click.ClickException(str(error))

    if not quiet:
        click.echo(path)
        encoding = decoded.encoding
        if decoded.notes:
            encoding = "%s (%s)" % (encoding, ", ".join(decoded.notes))
        click.echo("encoding: %s" % encoding)
        click.echo("cues: %d" % len(cues))
        click.echo("")

    if not issues:
        click.echo("no problems found")
        return

    if not quiet:
        click.echo("issues")
        for issue in issues:
            click.echo("  %s" % issue.render())
        click.echo("")
    click.echo("%d issue%s found" % (len(issues), "" if len(issues) == 1 else "s"))
    sys.exit(1)


if __name__ == "__main__":
    cli()
