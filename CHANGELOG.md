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
