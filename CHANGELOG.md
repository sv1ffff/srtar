# Changelog

## 0.2.0 — 2026-12-30

### Fixed

- **Two cues that started at the same moment still overlapped after a fix.** Shortening the earlier cue to the moment the next one starts is the gentle repair, but when both cues begin together the earlier one keeps its minimum half-second and runs into the next. The later cue now starts when the earlier one ends, so a fixed file has no overlaps left to report.
- **`srtar fix` crashed with a traceback when the output could not be written.** A missing directory or an unwritable path now prints `cannot write <path>: <reason>` and exits with status 1, like every other failure.

### Added

- Tests for both: the overlap case in `test_core.py`, the write failure in `test_cli.py`. Thirty-four tests.

## 0.1.0

First release. Reads SRT files in UTF-8, UTF-16 (with or without a byte-order mark) and the cp1256/cp1252 legacy encodings, then cleans markup, entities, stray spacing, long lines and broken timings, with `check` reporting every problem and exiting non-zero so it can run in CI.
