# Changelog

## Unreleased — 0.1.0

- The scaffold: the pinned toolchain (wolf 0.2.45, lupin 0.1.63, wolf-std
  20e8daba) and oracle (GNU sed 4.10), the byte harness, scent's regex engine
  carried at bc3be25a with its identity check, and CI. `molt --help` and
  `molt --version` work; no sed command does yet.
- The first light: `-n`, `-e`, `-E`/`-r`, `-i[SUFFIX]` and `-s`; `s` (flags `g`,
  `p`, a number, `I`, `w`), `p` and `d`; line-number, `$` and regex addresses,
  ranges and `!`; GNU sed's messages and statuses.
- `\1` to `\9` in a replacement, by GNU sed's submatch choice as measured
  (README, "How molt picks submatches").
- Published difference `nested-repeat-submatches`: for a repeat nested in a
  repeat, `\1` to `\9` can in rare cases differ from GNU sed's (README, "Where
  molt differs from GNU sed").
- The M1 commands: `-f`, `-u` and `-z`; `q`, `=`, `y`, `a`, `i`, `c`, `n`,
  `N`, `D`, `P`, the hold space, `b`, `t`, labels and blocks; the addresses
  `first~step`, `addr,+N`, `addr,~N` and `0,/re/`; ranges close at each file
  under `-s` and `-i`; GNU sed's message places for every new error, and its
  regex dialect at the edges found by an exhaustive corpus of short patterns.
- `s` asks the regex engine's literal prefilter, and its DFA when the pattern
  has no anchor or word edge, before it searches a line for a match; under `g`
  each later search asks the prefilter over the rest of the line. A line that
  cannot match is not searched (README, "Memory and speed").
- Submatches of a repeat nested in a repeat follow eight more rules measured
  on GNU sed (README, "How molt picks submatches"); the published difference
  `nested-repeat-submatches` now shows on 28 of the capture corpus's 39,440
  lines, where it showed on 78, with two new witness rows.
