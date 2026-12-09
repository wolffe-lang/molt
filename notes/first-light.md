# First light

The first build of molt that runs sed scripts. This note is written before any
change to molt's behaviour, so that what the work finds can be held against
what it expected.

## What first light covers

- Options `-n`, `-e`, `-E` (and `-r`), `-i` with an optional suffix, and `-s`.
- Commands `s`, `p` and `d`. The `s` flags are `g`, `p`, a number, `I` (and
  `i`) and `w`; `w /dev/stdout` and `w /dev/stderr` write to the real streams.
- Addresses: a line number, `$`, `/re/`, `\%re%`, `/re/I`, and ranges `a,b`,
  including a range ended by a regex and a range whose end comes before its
  start.
- In replacements: `&`, `\0`, `\1` to `\9`, `\n`, `\t`, an escaped delimiter
  and an escaped newline.
- GNU sed's messages and exit statuses for every error these reach; a last line
  without a newline kept that way; several input files, with line numbers and
  `$` counted per file under `-s` and `-i`.

The other commands, `-f`, `-z`, `-u` and the rest of `-i`'s cases come later.

## How GNU sed 4.10 picks submatches

Black-box runs of the pinned build show that GNU sed does not choose
submatches by POSIX's subexpression rule. `s/(a|ab)(c|bcd)(d*)/…/` under `-E`
on `abcd` gives `\1` = `a`, `\2` = `bcd` and an empty `\3`, where POSIX's rule
gives `ab`, `c` and `d`. The runs fit this model:

1. The whole match is the leftmost-longest one.
2. The submatches come from the first path, in backtracking priority order,
   that starts at that start and ends at that end. A repeat prefers one more
   iteration, `?` prefers its operand present, and an alternation prefers the
   branch written first.
3. An empty branch, as in `(|a)`, is tried after every branch with something
   written in it.
4. An iteration that matches nothing is never taken: the repeat stops with the
   submatches it had before it.
5. A group not entered in the last iteration keeps its value from an earlier
   one: `((a)|b)*` on `ab` gives `\2` = `a`.

molt follows this model. Each of its parts has a row that turns red without
it.

## The empty-match rule

Under `g`, the next search starts where the last match ended, and an empty
match right after a match is skipped: one byte is copied and the search moves
on. A number flag counts matches the same way. So `s/x*/-/g` on `abc` gives
`-a-b-c-`, `s/b*/-/g` gives `-a-c-` and `s/b*/-/3` gives `abc-`.

## The rows

Hand rows come in families, each in its own file under `tests/cases/` and
committed before the code that makes it agree: `capture-*` (submatches),
`empty-match-*`, `icase-*`, `subst-*` (flags, replacements, delimiters and
their errors), `regex-*` (sed's regex syntax at its edges), `file-*` (missing
inputs, directories, several files), `newline-*` (a last line without a
newline), `inplace-*` (`-i`, with the directory left behind compared) and
`cli-*` (options, usage, and the program's name in messages).

The generated slice (`tools/m1-cases`, with a check mode and a floor) is the
product of the addresses {none, `2`, `$`, `/b/`, `\%b%`, `/B/I`, `2,4`,
`/b/,$`, `2,/d/`, `4,2`}, the commands {`p`, `d`, `s/b/X/`, `s/b/X/g`,
`s/b*/-/g`, `s/b/X/2`, `s/B/x/I`, `s/\(b\)\(c\)/\2\1/` (in ERE form under
`-E`), `s/b/[&]/p`}, BRE and ERE, five inputs (plain, no final newline, empty,
one line, a NUL inside a line) and two option sets (none, `-n`), plus the `-i`
form of each command on one input: about 2,000 cases.

## A deliberate break

To show the rows can fail, a one-hunk change on its own branch makes the
substitution loop stop, under `g`, before an empty match at the end of the
pattern space. It is opened as a draft pull request and never merged;
`empty-match-xstar-g` must turn red by name.

## Prediction

1. The submatch model above agrees with GNU sed on every `capture-*` row and
   on every generated case. One counterexample stops the work until the model
   is refined; no submatch difference is published.
2. The generated slice and the hand rows agree byte for byte, with exactly two
   published differences, `version-text` (molt's own `--version`) and
   `usage-body` (molt's own usage text below its first line), and no row
   blocked upstream.
3. The deliberate break turns red exactly the `g` rows whose GNU output ends
   with an empty-match replacement: of the hand rows, `empty-match-xstar-g`,
   `empty-match-bstar-g`, `empty-match-astar-g`, `empty-match-lstar-g`,
   `empty-match-empty-line`, `empty-match-dollar-g`, `empty-match-bstar-2g`,
   `empty-match-print`, `empty-match-after-match`, `empty-match-word-b`,
   `empty-match-e2-backref-empty` and `empty-match-e2-I-g`; and the generated
   `s/b*/-/g` cases in which a line's GNU output ends that way.
4. No byte of the carried regex engine changes: `tools/check-vendor` stays
   green.
5. The `inplace-*` rows agree, the directory left behind included, with only
   the random characters of temporary file names masked. Where a write fails
   part way, the rows agree in the status, the original file's bytes and inode,
   and no temporary file left behind; the message wording may differ at this
   step.
6. molt's own wolf in this build, everything under `src/` but the carried
   engine's files, stays under 1,500 lines.
