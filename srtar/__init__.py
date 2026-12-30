"""srtar - clean up and inspect SRT subtitle files."""

__version__ = "0.2.0"

from .core import (  # noqa: F401
    Cue,
    FixOptions,
    FixStats,
    Issue,
    SrtError,
    check_text,
    fix_text,
    parse_srt,
    render_srt,
)
