# The M1 commands

The second step of molt: every command, address and option GNU sed's M1 subset
holds beyond the first light. This note is written before any change to
molt's behaviour, so that what the work finds can be held against what it
expected.

## What it covers

- Commands `q` (with an exit code) and `=`; `y`; `a`, `i` and `c` in their
  one-line and backslash forms, with the append queue, `c` on a range and
  `!c`; `n`, `N`, `D`, `P`, `h`, `H`, `g`, `G` and `x`, with `n` and `N` at
  the end of input; `b`, `t` and labels; `{` and `}`; comments anywhere; `#n`.
- Addresses `0,/re/`, `first~step`, `addr,+N`, `addr,~N`, and the empty
  regex `//`, which reuses the last regex and its flags.
- Options `-f FILE` and `-f -`, whose messages name `file F line L`; `-u`,
  which flushes each line and reads no further ahead than it must; `-z`, which
  separates lines and joins them with NUL; option permutation and `--`. The
  options `-l`, `--posix`, `--debug`, `--sandbox`, `--follow-symlinks` and `-b`
  are refused by name, in the shape of GNU sed's message for an unknown option.
- The exact position GNU sed gives in every new error message:
  `-e expression #N, char M` or `file F line L`.
- sed's regex dialect at its edges, by an exhaustive corpus: every pattern of
  up to three symbols over seventeen regex symbols, in BRE and ERE.

The rest of `-i` (suffixes, links, modes, owners, write failures), the
memory and speed rows, the static build and PAX come next. `l`, the `w`, `r`,
`R` and `W` commands, the `M` flag, `e`, `F`, `T`, `Q`, `v`, `z` and case
conversion come after that.

## The rows

Hand rows in families under `tests/cases/`, one family a commit, each
committed before the code that makes it agree: `multiline`, `addressing`,
`text`, `translate`, `quit`, `block`, `branch`, `script-file`, `null-data`,
`option`, `dialect`, `stress` and `insert-command`, plus new rows for `-u`'s
minimal read, option permutation, the refused options, `#n` and `//`.

Generated slices in `tools/m1-cases`, each with its floor: addresses x
commands (18 x 31, BRE and ERE, on a six-line input), commands x inputs x
options (31 commands, 8 inputs, 5 option sets), addresses x inputs (`-n` with
`p`), the `-i` form of each new command, and the dialect corpus. The seeded
capture corpus grows to 2,500 patterns on eight lines each; it stays out of
the gate while a repeat nested in a repeat can still part from GNU sed's
submatch choice, and its counts are reported.

## Prediction

1. Before the code, every new hand row is red by name except those that use
   only what the first light already does. A macOS run found 37 such rows
   (the 32 dialect rows, the long line, and four address rows: `0,` errors
   and `!`). Linux reads the same.
2. Before the code, every generated case that uses a command, address or
   option outside the first light is red, and every case that uses none
   agrees.
3. The dialect corpus needs at most five rules beyond the first light's three,
   and molt's dialect file stays under 200 lines.
4. At the end, every gated case agrees on Linux in both compiler tiers, or is
   reviewed under a rule already published, plus one new rule for the six
   refused options. No other difference.
5. No byte of the carried regex engine changes.
6. On the full capture corpus the submatch model differs from GNU sed only on
   patterns with a repeat nested in a repeat, on 0.1% to 0.5% of the lines
   (three seeded corpora of the first light measured 30 of 11,824, 0.25%).
7. `-u`'s minimal read is visible: `printf 'a\nb\n' | (sed -u 1q; cat)` prints
   `a` then `b`, and without `-u` only `a`. molt reads byte by byte under
   `-u` alone and matches both.
8. molt's own wolf, outside the carried engine and the tests, grows from 2,405
   lines to under 4,000.
9. A deliberate one-hunk break on its own branch turns red exactly the set of
   cases predicted for it before it is cut.
