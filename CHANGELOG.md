# Changelog

## Unreleased

- Release archives carry `THIRD-PARTY-NOTICES`: the licences of the code every program built with wolf contains. It also has Unicode's, for the character tables.

## 0.1.1 — 2026-12-18

- Bring four more nested-repeat capture cases into agreement with GNU sed:
  sequences with a capped leading repeat, nested empty alternatives,
  bounded pairs that end their enclosing plus on an empty match, and stars
  that preserve the new end of an enclosing capture. The remaining
  differences are still documented.
- Use the literal scan's exact match offsets for a literal substitution,
  without running the regex VM a second time. Other patterns still use the
  existing search path.
- Retain an earlier nonempty capture when an optional copy consumes input
  without setting it, and let a captured byte star end a copied plus on
  an empty match. The former copies witness now agrees with GNU sed;
  other nested-repeat differences remain documented.
- Scan eligible repeated byte classes directly during substitution. On the
  256 MiB Linux `[0-9]+` workload, the global substitution used 35% less
  child CPU with no matches and 75% less with four runs per line.
- Let the oracle harness start on Python 3.13 and later by preserving its
  docstring escapes. Byte-name handling is unchanged.


## 0.1.0 — 2026-12-12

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
- A file name that is not UTF-8 is refused by name, in GNU sed's wording and
  with its status for that place, where molt used to read, edit or truncate a
  file named `?` instead (README, "Where molt differs from GNU sed",
  `byte-names`).
- The rest of `-i`, held to GNU sed 4.10 as a user and as root: backup
  suffixes (`*` as the operand as given, directories, long names), links,
  modes, owners and failures across operands, with a root leg of cases that
  need root (README, "In-place editing"). `s///g` over one long line no longer
  chooses its compile again at every match. `tools/speed.py` times molt against
  GNU sed (recorded, not gated). `tools/mkmolt` builds the static binary twice
  and refuses two digests, and the PAX posture replays GNU sed's recorded
  outcomes with no network, no locale data and no GNU sed (README, "On PAX").
- Memory that does not grow with the stream: each turn of up to 4,096 cycles,
  or 256 KiB of input, runs in a region of its own, the buffers that last from
  cycle to cycle are emptied in place, and a long line goes straight to its
  stream. CI gates peak memory against GNU sed's (README, "Memory and speed").
- `s` asks the regex engine's literal prefilter, and its DFA when the pattern
  has no anchor or word edge, before it searches a line for a match; under `g`
  each later search asks the prefilter over the rest of the line. A line that
  cannot match is not searched (README, "Memory and speed").
- Submatches of a repeat nested in a repeat follow eight more rules measured
  on GNU sed (README, "How molt picks submatches"); the published difference
  `nested-repeat-submatches` now shows on 28 of the capture corpus's 39,440
  lines, where it showed on 78, with two new witness rows.
