# srtar

[![PyPI](https://img.shields.io/pypi/v/srtar.svg)](https://pypi.org/project/srtar/)

`srtar` cleans up SRT subtitle files and reports what is wrong with them.
It fixes encodings, timestamps, line lengths and leftover markup in one pass, and it does not change the wording of the subtitles.

## Installation

```bash
pip install srtar
```

Or keep it in its own environment:

```bash
pipx install srtar
```

From source, or to work on it:

```bash
git clone https://github.com/sv1ffff/srtar.git
cd srtar
pip install -e .
```

Python 3.9 or newer. The only dependency is `click`.

## Usage

```bash
srtar fix movie.srt                 # writes movie.fixed.srt
srtar fix movie.srt --in-place      # overwrites the file
srtar check movie.srt               # report problems, change nothing
```

### check

`check` reads the file and prints every problem it finds. It exits with code 1 when there is at least one problem, so it can be used in a script or a pre-commit hook.

```
$ srtar check examples/broken.srt
examples/broken.srt
encoding: utf-8-sig (UTF-8 BOM)
cues: 5

issues
  cue 1: numbered 3, expected 1
  cue 1: line 1 still contains markup: <i>Where were you last night?</i>
  cue 2: numbered 1, expected 4
  cue 2: starts at 00:00:03,900, before cue 1 ends at 00:00:04,200
  cue 2: line 1 is 128 characters (limit 42)
  cue 3: ends at 00:00:05,500, before it starts at 00:00:07,000
  cue 3: line 1 still contains markup: [Music]
  cue 4: numbered 4, expected 3
  cue 4: line 1 has stray whitespace
  cue 5: numbered 6, expected 5
  cue 5: starts at 00:00:11,400, before cue 4 ends at 00:00:11,500
  cue 5: line 1 is 53 characters (limit 42)
  cue 5: line 1 still contains markup: [door closes]  &amp; that was the last time we spoke.
  cue 5: line 1 has stray whitespace
  cue 5: line 1 contains HTML entities

15 issues found
```

It reports the encoding, the number of cues, wrong or missing cue numbers, lines over the limit, reversed and overlapping timings, leftover HTML tags, bracket cues like `[Music]`, HTML entities, and stray whitespace.

### fix

`fix` applies all of the repairs and writes UTF-8. By default the result goes to `<name>.fixed.srt`; use `--in-place` or `--output` to choose the destination.

```
$ srtar fix examples/broken.srt
examples/broken.srt -> examples/broken.fixed.srt
encoding: utf-8-sig -> utf-8
cues: 5 in, 4 out
removed: 1 empty cue
wrapped: 3 lines split at 42 characters
timing: 2 overlaps repaired
```

The first two blocks of `examples/broken.srt`:

```
3
00:00:01.500 --> 00:00:04.200
<i>Where were you last night?</i>

1
00:00:03,900 --> 00:00:06,000
I told you already, I was at the studio until midnight and then I drove home because the last train had already left the station
```

The same blocks in `examples/broken.fixed.srt`:

```
1
00:00:01,500 --> 00:00:03,900
Where were you last night?

2
00:00:03,900 --> 00:00:06,000
I told you already, I was at the studio
until midnight and then I drove home
because the last train had already left
the station
```

Options:

| Option | What it does |
| --- | --- |
| `--shift SECONDS` | Move every cue by this many seconds. Negative values move them earlier; times never go below `00:00:00,000`. |
| `--max CHARS` | Wrap lines longer than this at word boundaries. Default 42. |
| `--merge-gaps MS` | Extend a cue's end time to the next cue's start when the gap between them is at most `MS` milliseconds. |
| `--in-place` | Overwrite the input file. |
| `--output PATH`, `-o` | Write the result somewhere other than `<name>.fixed.srt`. |

Moving every cue 1.5 seconds later:

```
$ srtar fix examples/broken.srt --shift 1.5 -o shifted.srt
examples/broken.srt -> shifted.srt
encoding: utf-8-sig -> utf-8
cues: 5 in, 4 out
removed: 1 empty cue
wrapped: 3 lines split at 42 characters
timing: 2 overlaps repaired
shift: +1500 ms
```

### Encodings

Subtitle files saved on Windows are often not UTF-8. `srtar` reads UTF-8 (with or without BOM), UTF-16 with a BOM, UTF-16 without a BOM, Windows-1256 and Windows-1252, and always writes UTF-8:

```
$ srtar fix examples/arabic-cp1256.srt -o arabic.srt
examples/arabic-cp1256.srt -> arabic.srt
encoding: cp1256 -> utf-8
cues: 3 in, 3 out
```

## What fix does, in order

1. Decodes the file and records the encoding it found.
2. Reads the cues, keeping the order of the blocks even when the numbers are wrong.
3. Removes `<i>`, `<b>`, `<font>` and other tags, `{\an8}`-style overrides, bracket cues such as `[Music]` or `[door closes]`, `♪`, and HTML entities.
4. Drops cues that are empty after that.
5. Repairs cues whose end time is before their start, and overlaps between neighbours.
6. Applies `--shift`, then `--merge-gaps`.
7. Wraps long lines at word boundaries.
8. Renumbers the cues from 1 and writes the file.

## Development

```bash
pip install -e ".[test]"
python -m pytest -q
```

The test suite covers encoding detection, timestamp parsing, overlapping and reversed timings, long lines, leftover markup, empty files, and the CLI. GitHub Actions runs it on Python 3.9 and 3.12.

## Why this exists

Subtitles downloaded from the usual sites arrive with a Windows encoding, `00:00:01.500` instead of `00:00:01,500`, one line of 130 characters, and `[Music]` left in the text. Most subtitle tools are either a desktop GUI or do one of these jobs. `srtar` does the whole pass in one command and can also just report the problems, which is what I wanted when fixing subtitles for a batch of files.

## License

MIT
