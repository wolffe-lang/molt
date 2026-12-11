# molt

`sed` in [wolf](https://github.com/wolffe-lang/wolf-lang), compared byte for
byte with GNU sed 4.10.

## Status

The M1 commands (`notes/commands.md`, after the first light in
`notes/first-light.md`): the options `-n`, `-e`, `-f` (and `-f -`), `-E` and
`-r`, `-i` with an optional suffix, `-s`, `-u` and `-z`; the commands `s`
(flags `g`, `p`, a number, `I`, `w`), `p`, `d`, `q`, `=`, `y`, `a`, `i`, `c`,
`n`, `N`, `D`, `P`, `h`, `H`, `g`, `G`, `x`, `b`, `t`, `:`, blocks and
comments; line-number, `first~step`, `$` and regex addresses, ranges (to an
address, `+N` or `~N`, and `0,/re/`) and `!`. In a replacement, `&`, `\0` and
`\1` to `\9` follow GNU's submatch choice (below). Messages, with their
places (`-e expression #N, char M` or `file F line L`), and exit statuses are
GNU sed's. The options `-l`, `--posix`, `--debug`, `--sandbox`,
`--follow-symlinks` and `-b` are refused as unknown options; every other
command and escape GNU sed accepts is refused by name as not implemented yet.

## How it is checked

The oracle is GNU sed 4.10, built from its release tarball by `configure` and
`make` only, in a pinned Ubuntu 24.04 image whose packages come from one dated
snapshot (`ci/oracle.Containerfile`). The tarball is accepted on its published
sha256, and its signature at the signer's fingerprint (`molt-oracle.toml`).
`tools/oracle` runs every case in `tests/cases/` through both programs, as
`sed`, with `LC_ALL=C`, and compares standard output, standard error, the exit
status and, where a case asks, the files left behind. A difference is either
fixed or published by name in `tests/divergences.json` with its exact bytes.
The C locale comes first; UTF-8 comes later.

## Clean room

molt is written from POSIX.1-2024's `sed`, GNU sed's manual and `--help`, and
black-box runs of the pinned build. toybox's `sed` (0BSD), uutils/sed (MIT) and
FreeBSD's `sed` (BSD-2) are design references only. No source of GNU sed,
gnulib, glibc's regex or busybox is read.

## The regex engine

`src/re/` carries scent's engine (wolffe-lang/scent `src/re` at
bc3be25a1a400cc0a384c500c5b413bd918d3007) byte for byte, each file behind a
two-line notice. `tools/check-vendor` checks the copies against the digests in
`vendor.toml`, and with `--upstream` against that commit itself. molt's own
engine code sits beside the copies in files named `sed_*.lu`: sed's regex
dialect where it parts from grep's, and the search a pattern space needs when
it holds a newline.

The carried engine never lets a match cross its line terminator, while sed's
`.` and `[^x]` match a newline in the pattern space. A terminator only matters
when that byte is in the text searched, so each search uses a compile whose
terminator is a byte that neither the pattern space nor the pattern holds:
newline, else NUL, else the first other byte value both lack (compiled when
first needed). The carried engine, its DFA and its backtracker included, stays
exact for every pattern space but one holding all 256 byte values. That one is
searched by molt's own byte-at-a-time executor over the same compiled program
with no terminator; a backreference there is refused with a message and status
4 (`src/run_test.lu` pins it). The rows `regex-newline-nul-*` and
`regex-all-bytes-*` cover both paths.

## How molt picks submatches

GNU sed 4.10 does not choose what `\1` to `\9` stand for by POSIX's
subexpression rule. Its choice, measured on black-box runs, and the one molt
follows:

- The whole match is the leftmost-longest one.
- The submatches come from the first path, in backtracking priority order,
  that runs from that start to that end: a repeat prefers one more iteration,
  `?` prefers its operand present, and an alternation prefers the branch
  written first.
- An empty branch, as in `(|a)`, is tried after every branch with something
  in it.
- A repeat with no upper bound, or with exactly one optional iteration past
  its minimum (`*`, `+`, `?`, `{m,}`, `{m,m+1}`), is a loop. In a loop, an
  iteration that matches nothing is taken only as the first one, and then it
  ends the loop; iterations still owed to the minimum after the first are met
  by empty matches that set no group.
- Any other repeat (`{m}`, or two or more optional iterations past the
  minimum) is that many copies of its operand, each optional one present when
  it can be, even empty.
- A group not entered in the last iteration keeps its earlier value.

So `s/(a|ab)(c|bcd)(d*)/[\1][\2][\3]/` under `-E` gives `[a][bcd][]` on
`abcd`, where POSIX's rule would give `[ab][c][d]`. The rows in
`tests/cases/capture.jsonl` pin each part: `capture-alt-prefix` and
`capture-cap2-alt-swap2` (branch order), `capture-alt-empty` and
`capture-cap2-empty-mid` (empty branches last), `capture-iter-one` and
`capture-cap2-empty-alt-star` (no empty iteration), `capture-iter-nested` and
`capture-cap2-three-way` (no reset), `capture-star-split` (greed),
`capture-interval-loop-owed` and `capture-star-owed-virtual` (owed iterations),
`capture-interval-copies-empty` and `capture-interval-copies-zero` (copies),
and `capture-empty-first-ends-loop` (an empty first iteration). The seeded
corpus in `tests/corpus/m1-captures.jsonl` (not gated) checks the whole
model; where it still parts from GNU sed is below, under "Where molt differs
from GNU sed".

A match whose submatches take more than twenty million steps of that walk to
find is refused with a message and status 4.

## GNU behaviours kept

Some of GNU sed's behaviour looks accidental, but scripts can see it, so molt
keeps it, each pinned by a row:

- "no previous regular expression" is reported at `char 0`
  (`regex-re-empty-none`).
- A missing label is status 4, reported after every regex is compiled and
  every `w` file opened, and the last missing one in the script is the one
  named (`branch-b-missing-label`).
- An unmatched `{` is reported at `char 0` of its `-e` piece, or at the `{`'s
  line of a `-f` file (`block-unmatched-brace`,
  `script-file-unmatched-brace-line`).
- `q` prints the line with a newline even when the input line had none
  (`quit-adds-newline`); `n` and `N` at the end of input do not add it.
- Under `-z`, the text of `a` ends with a newline where `i` and `c` end with
  NUL (`null-data-z2-a`, `null-data-z3-i-multi`).
- `-i` with `1q` keeps only what was printed (`quit-q-truncates`).
- Each `-e` and `-f` piece is read when its option is: an error in one comes
  before a later `--help`, `--version` or bad option, and `-E` reaches only
  the pieces after it (`cli-e-error-before-version`, `cli-extended-after-e`).
- `-u` reads a line a byte at a time, and one byte further only when `$` is
  asked (`option-u-minimal-read`, `option-u-last-peek`).

## Where molt differs from GNU sed

Each difference is published by rule in `tests/divergences.json`, with the exact
bytes of both programs on its rows.

- `version-text`: `molt --version` prints molt's own text.
- `usage-body`: below its first line, the usage text is molt's own, for
  `--help`, a bad option (`-f` with no file too) and a missing script.
- `refused-option`: GNU sed accepts `-l N` (`--line-length`), `--posix`,
  `--debug`, `--sandbox`, `--follow-symlinks` and `-b`; molt refuses each as
  an option it does not know, with the usage text and status 1, until it
  has them. Seven rows hold both sides (`option-l-refused`,
  `option-line-length-refused`, `option-posix-flag`, `option-debug-flag`,
  `option-sandbox-refused`, `option-symlink-follow`, `option-b-refused`).
- `nested-repeat-submatches`: for a repeat nested inside another repeat, what
  `\1` to `\9` hold can, in rare cases, differ from GNU sed's choice. The whole
  match is the same; only the submatches move. Two rows witness it:
  `s/(a)?b((a+||b+)((b|b*|.*)+)){1,2}|b*a|/[\1][\2][\3][\4][\5]<&>/` under `-E`
  on `babab`, where GNU sed gives `[][ab][a][b][]<babab>` and molt
  `[][abab][a][bab][ab]<babab>`; and `s/(.{2}|b*(b?|a|b)+|ba*)+/[\1][\2]<&>/`
  under `-E` on `a`, where GNU sed gives `[a][]<a>` and molt `[a][a]<a>`. On
  three seeded corpora of 250 patterns each, 4 to 14 of about 3,950 lines
  differ this way. The corpus generator stays in the tree (`tools/m1-cases`
  writes `tests/corpus/m1-captures.jsonl`), but its output is not gated until
  the model covers these cases; `tools/oracle --field --cases tests/corpus`
  compares it.
- `gnu-crashes`: GNU sed 4.10 fails on two patterns with a backreference under
  a repeat, `s/b*a+b*|(((a{0,2})?){2}(\3)+)+\4{1}|b{2}/…/` and
  `s/a(.+)+(b*(a*|b?)*||(.|\1+|)b+)/…/` under `-E`. The pinned Linux build is
  killed by signal 11 on the first, and on the second prints bytes it never
  wrote (NULs among fragments of the line); a macOS build was killed by signals
  11 and 10. molt gives a result on both, which the rows `capture-gnu-crash-1`
  and `capture-gnu-crash-2` hold exactly; for the second, GNU's side is not
  compared.
- `byte-names`: a file name that is not UTF-8 cannot be opened yet. wolf's file
  calls take text, and one that takes bytes is
  [wolf-lang#687](https://github.com/wolffe-lang/wolf-lang/issues/687). molt
  refuses such a name by name and never opens another file in its place. It
  uses GNU sed's wording and status for that place:
  - `can't read`, status 2, for an input or `-i` operand (the later operands go
    on);
  - `couldn't open file`, status 4, for `-f` and `w`;
  - `cannot rename F to B`, status 4, for an `-i` backup name, before anything
    is written, so the file stays whole.

  GNU sed uses the name. Five rows (`tests/cases/byte-name.jsonl`) hold both
  sides, each beside a file named `?` that must be left alone. macOS cannot
  make such names, so on macOS three of them cannot be set up and are reported
  as such.

## Building and testing

    tools/fetch-toolchain     # the pinned wolf, lupin and std, by digest
    tools/build               # target/native/molt and target/release/molt
    tools/check-test          # unit tests: checked machine, native, lupin
    tools/check-fmt
    python3 -I tools/check-vendor
    tools/fetch-oracle        # GNU sed 4.10 into .oracle/, in the container
    tools/oracle              # the byte comparison, in the container
    tools/oracle --root       # the cases that need root (tests/root), as root
    tools/in-container tools/gate

`tools/in-container` runs a command in the pinned image as the calling user
(podman by default; `MOLT_ENGINE=docker` for docker), or with `--root` as the
container's root, which the root leg needs: `tools/in-container --root
tools/oracle --root`. `tools/gate` runs everything else.

When the image is not there, `ci/oracle-image` makes it with no network: every
package it installs is a file of `ci/oracle-inputs.lock`, named by its size
and SHA512 from Ubuntu's signed package indexes. `ci/oracle-inputs` fetches
the files first and takes each from the first source that gives exactly those
bytes: the Actions cache; the archive's pool, which holds every version still
current, is mirrored apart from the others and says at once when it has a file
no more; Launchpad's librarian, which keeps every version ever published; and
Ubuntu's snapshot archive. The pool goes first because it stayed fast and
whole through the snapshot archive's outage of December 2026, when the
librarian was slow too. A source that fails two files in a row is asked last
until it gives one again; one that answers that it has no such file has not
failed. A file no source gives ends with `FETCH-FAILURE`, exit 75: a fetch
failure, not a verdict.

## On PAX

molt is meant to ship on PAX as `/bin/molt`, with `/bin/sed` a link to it.

## Licence

GPL-3.0-or-later with the wolf Training Data Permission: see `LICENSE` and
`LICENSE-TRAINING-DATA`.
