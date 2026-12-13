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

### The model refined by a seeded corpus

Before any submatch code was written, the model was checked against GNU sed
on a seeded corpus (now `tests/corpus/m1-captures.jsonl`, below): 250 patterns,
each in BRE and ERE, on eight lines. It disagreed on 68 of 3,712 lines, every
one of them a repeat whose operand can match the empty string, or a
backreference under a repeat. That is the counterexample prediction 1 below
names, so the model was refined, by more black-box runs, before the code:

6. A repeat is a loop when it has no upper bound or exactly one optional
   iteration past its minimum (`*`, `+`, `?`, `{m,}`, `{m,m+1}`). In a loop,
   an iteration that matches nothing is taken only as the first one, and then
   it ends the loop; any later iteration that matches nothing is never taken.
   Iterations still owed to the minimum after the first are met by empty
   matches that set no group. So `(a*){2,}` and `(a*){2,3}` on `a` give `\1`
   = `a`, and `a(a*|.*)*b*` on `ab` gives an empty `\1`, the `b` going to `b*`.
7. Any other repeat (`{m}`, or two or more optional iterations past the
   minimum) is that many copies of its operand, taken in order, each optional
   one present when it can be, even empty, and an empty copy sets its groups.
   So `(a*){2}` on `a` and `(b*){1,3}` on the `b` of `ba` give an empty `\1`.

These replace rule 4 above where they differ. With them, every hand row and
3,998 of the corpus's 4,000 lines agree. One pattern still differs on one
line (`m1-cap-120`, a bounded loop around two nested loops, on `babab`), and
three more seeded corpora read the same way: 99.6% to 99.9% of their lines
agree, the rest all repeats nested in repeats. The corpus writes a
backreference only to a group outside every repeat, and never under a repeat:
GNU sed crashed on two seeded patterns of that shape, and its matches with
them follow no rule measured so far.

### Repeats nested in repeats

More black-box tables, built from the corpus lines the rules above miss, add
eight rules. Each has rows in `tests/cases/nested-repeat.jsonl` that turn red
without it.

8. Copies with no minimum (`X{0,n}`, n >= 2) take the most copies first, then
   one fewer, and so on, each count in priority order: `b(.+){0,2}` on
   `babab` gives `\1` = the last `b`.
9. In a `*` loop, an iteration after the first that took the empty first
   iteration of a loop inside it gives back the groups that empty iteration
   set, and the loop's own group keeps its earlier start: `((a*)*b)*` on
   `abb` gives `\1` = `abb` and `\2` = `a`.
10. An alternation is two sides as written, `a|b|c` being `(a|b)|c`, and at
    each of them a side that can only match the empty string (an empty
    branch, a repeat with no copies, or a sequence of those) goes second:
    `(b+a+||b*)(.?)*.` on `ba` gives an empty `\1`.
11. In an unbounded loop over an alternation, a side's paths after its first
    empty one wait until the other side's paths have been tried: `(b*|aa|.)*`
    on `aa` gives `\1` = `a`, where `(b*|.|aa)*` gives `aa`.
12. In such a loop, an iteration past the first and past the minimum whose
    side matches empty ends the loop there, once, ahead of the side's other
    paths, and the loop's last exit is then not taken: `((a*|b)+)(b?)` on
    `bb` gives `[b][b][b]`.
13. Not when it is the side that ended the iteration before and that
    iteration was past the minimum: `a(a*|b)*b*` on `aab` gives `\1` = `b`,
    where `a(a*|b)+b*` gives `a`.
14. Inside a copy past the first of a repeat (copies after the first of
    `{n}` and `{m,n}`, iterations after the first of a loop with a minimum),
    the empty side of rule 12 keeps its groups, and a loop's last exit, where
    the loop has room for one more iteration, records one more: the body's
    first empty match. `((a*|b)+){2}` on `b` gives an empty `\2`.
15. After an empty first iteration owed to a loop's minimum, the exit comes
    first, and then the later iterations still run from the same place:
    `((a*|b)+){1,2}` on `b` gives an empty `\2`.

On the corpus those rules left 28 of 39,440 lines in 9 of 2,500 patterns
(78 before them), and on five fresh seeded corpora 0 to 6 lines of about
3,950. Two of those remaining differences are the reviewed rows named below.

A first side consisting of a capped repeat with no minimum can end an
unbounded loop again. In `(a{0,2}|b)*b*` on `aaabb`, the last `a` stays in
`\1` and `b*` takes both `b`s. With `(a*|b)*b*` on `ab`, by contrast, `\1`
is `b`; with `(a?|b)*b*` it is `a`. If the capped side's exit directly
finishes a consuming iteration of another loop, that loop tries its exit
first once its minimum is met. In `((a?|b{0,2})*)+(.+)` on `abba`, both
outer groups keep `a` and the last group takes `bba`. If the exit cannot
finish the whole match, the walk still tries the remaining paths.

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

The capture corpus (`tools/m1-cases` writes it too, from its own seeded
generator) is 250 patterns over `a`, `b` and `.` with groups, alternation
(empty branches too), `*`, `+`, `?`, intervals and backreferences, each in
BRE and ERE through `s/RE/[\1]...[\N]<&>/` (N the pattern's groups) on the
eight lines empty, `a`, `b`, `ab`, `ba`, `aab`, `abba` and `babab`: 500
cases.

Decided before merging (prediction 8): the corpus is kept out of the gate, in
`tests/corpus/`, until the model covers a repeat nested in a repeat; it is
compared with `tools/oracle --field --cases tests/corpus`. The difference is
published, not hidden: rule `nested-repeat-submatches` in
`tests/divergences.json`, with two witness rows (`m1-cap-120-E`'s pattern on
`babab`, and a pattern from a fresh seed on `a`), and in the README. The two
patterns GNU sed crashed on are rows too, which require of molt a result or a
named refusal.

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

### Predictions added with the refined model

Written before the submatch code, after the seeded corpus disagreed with
rules 1 to 5 alone (prediction 1's counterexample, above).

7. With rules 6 and 7, every `capture-*` row agrees, the seven rows that pin
   the refinement included, and each of those seven is red under rules 1 to 5
   alone.
8. The capture corpus agrees on every case but `m1-cap-120-B` and
   `m1-cap-120-E`, which differ on their `babab` line as the model does.
   Whether they are refined further, published or left out is decided before
   this work is merged; until then they stay red by name.
9. Every row that needs a group reference turns green: 279 of the 280 rows
   red before the submatch code, the last being the write-failure wording of
   prediction 5. The generated slice agrees whole.
