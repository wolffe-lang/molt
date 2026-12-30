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
- An alternation is two sides as written (`a|b|c` is `(a|b)|c`), and at each
  a side that can only match the empty string, as the empty branch of `(|a)`,
  is tried second.
- A repeat with no upper bound, or with exactly one optional iteration past
  its minimum (`*`, `+`, `?`, `{m,}`, `{m,m+1}`), is a loop. In a loop, an
  iteration that matches nothing is taken only as the first one, and then it
  ends the loop; iterations still owed to the minimum after the first are met
  by empty matches that set no group.
- Any other repeat (`{m}`, or two or more optional iterations past the
  minimum) is that many copies of its operand, each optional one present when
  it can be, even empty.
- A group not entered in the last iteration keeps its earlier value.
- A repeat nested in another repeat follows more rules: copies with no
  minimum take the most copies first; a `*` iteration gives back what an
  inner loop's empty first iteration set; in a loop over an alternation, a
  side's paths after its first empty one wait for the other side's, and a
  later iteration whose side matches empty ends the loop there. A capped
  first side with no minimum (such as `a?` or `a{0,2}`) can end it again
  where a bare `a*` cannot. The cap can also lead a sequence of
  zero-minimum byte repeats: `(b?b*|a)*a*` on `ba` keeps `b` in `\1`,
  while `(b*b?|a)*a*` keeps `a`. A first side with an empty branch of its
  own can also end the loop again. In `(|b|a)*a*` on `ba`, the first side
  is `(|b)`: after `b` its empty branch lets `a*` take the `a`, leaving
  `b` in `\1`. molt applies these sequence and branch rules to `*` and `+`
  outside another repeat and to `*` as the whole operand of an enclosing
  loop, in patterns without backreferences. If such an exit directly
  finishes a consuming iteration of an enclosing loop, that loop tries
  its exit first once its minimum is met. Inside a copy past the first,
  a loop records one more, empty iteration where it ends; and an empty
  first iteration owed to a minimum lets the later iterations run.
  `notes/first-light.md` states each with an example, and the rows in
  `tests/cases/nested-repeat.jsonl` pin them.
- A captured byte star on the first side can also end the loop again.
  On `ba`, `((b*)|a)*a*` leaves `b` in `\1` and lets `a*` take the `a`.
  With `(b)*` in place of `(b*)`, `\1` is `a`: the group must enclose
  the star. In `(((b*)|(a*))+){2}` on `ab`, the second copy ends with
  an empty `(b*)`, so `\3` is empty and `\4` keeps `a`. This applies to
  an outermost `*` or `+`, and to a `+` that is the whole operand of an
  outermost bounded repeat with room for two copies. Of loops with one
  optional iteration, only a final `{1,2}` qualifies. Patterns with
  backreferences are excluded.
- In a copied alternation such as `((a*)|b){2,4}`, the first two optional
  copies can keep captures from before a run of empty copies. On `ab`, the
  last `b` keeps the `a` in `\2`, giving `[b][a]` for `[\1][\2]`. On `a`,
  the repeat ends empty and both groups are empty. With `{3}` or `{1,4}`
  instead, `ab` gives `[b][]`: the `b` is required or is the third optional
  copy. This rule applies outside other repeats and without backreferences.
- When `*` gives back the groups set by an empty iteration, its first
  subgroup can keep its earlier start but take the new end. In
  `(a?((b*){0,2})+|a*)*` on `ba`, `\2` starts before `b` and closes after
  `a`: `[\1][\2][\3]` gives `[ba][ba][]`. Here the loop's group directly
  encloses a variable number of copies of a captured byte star. With
  exactly two copies, `(a?((b*){2})+)*` gives `[ba][b][]` instead. This
  rule does not apply to patterns with backreferences.
- In `((a?|b){1,2})+`, an empty `a?` ends the `{1,2}` rather than letting
  `b` take its second place. On `b`, the next pair takes `b` and ends
  empty, giving `[b][]` for `[\1][\2]`. An empty pair can end the `+` too:
  `((a?|b){1,2})+(b*)` on `aab` gives `[aa][a][b]`. This rule applies
  when the pair is the whole operand of an outermost `+` and the first
  alternative is a capped byte repeat with no minimum, or a choice like
  `(a?|a)+` with the same literal on both sides. It excludes patterns
  with backreferences.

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

## In-place editing

`-i` (`--in-place`) edits each file operand as GNU sed does: it writes a new
file beside the operand and renames it over the operand. `-i` implies `-s`.
The rows in `tests/cases/inplace.jsonl` hold each point below on Linux and
macOS; `tests/root/owner.jsonl` holds the owners, as root and as a user, on
Linux.

- The new file is made in the operand's directory as `sedXXXXXX` (six random
  characters), only if no file of that name exists. Nothing is renamed until
  it is written whole. When a write fails (`inplace-write-fails`, under a
  file-size limit), the operand stays as it was, the new file is removed and
  the status is 4. A directory where the new file cannot be made gives
  `couldn't open temporary file d/sedXXXXXX: Permission denied`, status 4
  (`inplace-readonly-dir`).
- The operand is a new file afterwards: another hard link to it keeps the old
  text (`inplace-hardlink`).
- The new file takes the operand's mode as soon as it is made, before anything
  is written to it: 0444 and 01600 are kept (`inplace-readonly-file`,
  `inplace-f2-mode-sticky`). As root it first takes the operand's owner and
  group, then the mode (`owner-root-keeps-owner`,
  `owner-root-keeps-foreign-group`). A user's edit gives the file to that user,
  and a group the user is not in is lost (`owner-user-foreign-group`).
- So the system's own rule for a write decides whether set-user-ID and
  set-group-ID survive, the same way for molt as for GNU sed. In the rows,
  as a user and as root in a rootless container, any write clears
  set-user-ID, and set-group-ID where group execute is set. An edit that
  writes nothing, such as `-i d`, keeps them (`inplace-mode-suid-no-output`,
  `owner-root-suid-no-output`). Set-group-ID without group execute stays on
  Linux (`owner-root-sgid-no-gexec`). On macOS both programs lose it
  (`inplace-mode-sgid-no-gexec`).
- A suffix (`-iSUFFIX`, `--in-place=SUFFIX`) publishes a hard link to the old
  inode as the backup, then renames the edited file over the original name.
  An interrupted edit still has a file at that name. An existing backup is
  replaced. Where hard links are unavailable, the original is renamed to
  the backup first, as before. An interrupt can still leave a temporary file.
  A `*` in the suffix stands for the operand as given: `-ibak_*` on `f` makes
  `bak_f`, and on `d/f` it names `bak_d/f`, which fails unless the directory
  `bak_d` exists (`inplace-suffix-star-operand-in-dir`). A suffix with no `*`
  is appended, `/` and all (`inplace-suffix-slash-no-star`). `-i*` and
  `--in-place=` make no backup. A second `-i` replaces the first suffix, and
  `-ie` is the suffix `e`, not `-i -e` (`inplace-suffix-twice`,
  `inplace-ie-trap`). A backup that cannot be made, as in `cannot rename f to
  f.bak: Is a directory`, leaves the operand as it was, status 4.
- A symbolic link is replaced by a regular file holding the edited text of what
  it points to, and the file it points to is not changed (`inplace-symlink`,
  `inplace-symlink-chain`). With a suffix, the link itself becomes the backup
  (`inplace-f2-backup-symlink`). molt has no `--follow-symlinks` yet.
- A missing operand gives `can't read`, status 2, and the later operands are
  still edited (`inplace-missing-then-file`). A directory, a link to one or
  `/dev/null` gives `couldn't edit X: not a regular file`, status 4, and no
  later operand is edited (`inplace-file-dir-file`).
- What a script prints goes to the new file, and `w /dev/stdout` still writes
  to standard output (`inplace-p-goes-to-file`, `inplace-w-stdout`).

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

Each difference in the gate is published by rule in `tests/divergences.json`,
with the exact bytes of both programs on its rows.

- `version-text`: `molt --version` prints molt's own text.
- `usage-body`: below its first line, the usage text is molt's own, for
  `--help`, a bad option (`-f` with no file too) and a missing script.
- `refused-option`: GNU sed accepts `-l N` (`--line-length`), `--posix`,
  `--debug`, `--sandbox`, `--follow-symlinks` and `-b`; molt refuses each as
  an option it does not know, with the usage text and status 1, until it
  has them. Seven rows hold both sides (`option-l-refused`,
  `option-line-length-refused`, `option-posix-flag`, `option-debug-flag`,
  `option-sandbox-refused`, `option-symlink-follow`, `option-b-refused`).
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

Outside the gate, the seeded capture corpus still has cases where a repeat
nested in another repeat gives different submatches for the same whole
match. For example, on `abba` in `m1-cap-425-E`, GNU sed gives
`[][][a][]<abba>` and molt gives `[][][ba][a]<abba>`. `tools/m1-cases`
writes `tests/corpus/m1-captures.jsonl`; `tools/oracle --field --cases
tests/corpus` compares it. The corpus is not gated yet.

## Memory and speed

molt runs each turn of up to 4,096 cycles, or 256 KiB of input, in a region of
its own, and empties the buffers that last from cycle to cycle in place. So a
stream's peak memory does not grow with its length. `tools/measure.py`
measures peak memory, release tier against GNU sed, in the pinned image. CI
gates these rows:
- four streaming scripts (`s/needle/X/`, `-n '$p'`, `$!N;P;D` and
  `-i s/needle/X/`) on 1 and 16 MiB inputs, held under 32 MiB and to at most
  1 MiB of growth;
- `-i s/needle/NEEDLE/` over 100 and then 1,600 files of 1 KiB each, held to the
  same two bounds, since a finished file should leave nothing behind;
- one 16 MiB line under `s/x/y/g`, held to 4 times GNU sed's peak plus 8 MiB;
- `H;$!d;x;s/\n/,/g` over 16 MiB, held to 3 times GNU sed's plus 8 MiB.

Measured on Linux:

| row | molt | GNU sed |
|---|---|---|
| streaming, 1 and 16 MiB | 3.1 to 5.3 MiB, the same at both sizes | 1.5 to 1.9 MiB |
| `-i` over 100 and 1,600 files | 2.6 and 3.0 MiB | 2.0 and 1.8 MiB |
| one 16 MiB line | 114.3 MiB | 49.9 MiB |
| the hold space over 16 MiB | 83.3 MiB | 33.9 MiB |

`tools/speed.py` times twelve scripts, release tier against GNU sed. It is
recorded, not gated. Each row reads 256 MiB of 64-byte lines, every other one
holding `needle`. The figures are medians of 5 rounds after 2 warm-ups, with
the programs interleaved in each round and GNU sed run again as a control
(0.979 to 1.014 here; past 3% a row would be void). The rows ran pinned to 4
logical CPUs, two performance cores of an x86-64 desktop CPU, in the pinned
image. These figures predate the direct literal and class scans below.
"before" is the same build without the question `s` asks first:

| row | script | molt | GNU sed | molt / GNU | before |
|---|---|---|---|---|---|
| copy | `-n p` | 0.58 s | 0.20 s | 2.8 | 0.58 s |
| substitute | `s/needle/X/` | 1.44 s | 0.46 s | 3.2 | 2.72 s |
| substitute-every | `s/e/E/g` | 2.70 s | 0.97 s | 2.8 | 4.23 s |
| select | `-n /needle/p` | 0.66 s | 0.34 s | 2.0 | 0.66 s |
| submatches | `s/\(ne\)\(edle\)/\2\1/` | 2.47 s | 0.63 s | 3.9 | 3.72 s |
| alternation | `-E s/(a\|b)+c/x/` | 1.71 s | 0.32 s | 5.3 | 5.38 s |
| translate | `y/abcxz/ABCXZ/` | 0.95 s | 0.29 s | 3.3 | 1.00 s |
| join-and-split | `$!N;P;D` | 2.05 s | 0.30 s | 6.9 | 2.06 s |
| in-place | `-i s/needle/X/` | 1.65 s | 0.52 s | 3.2 | 3.24 s |
| digits | `-E s/[0-9]+/N/` | 1.75 s | 0.32 s | 5.5 | 3.75 s |
| class-run | `-E s/[xz]{4}/Q/` | 2.24 s | 0.56 s | 4.0 | 1.97 s |
| line-end | `-E s/[xz]+$/!/` | 6.88 s | 2.47 s | 2.8 | 6.70 s |

Before, `s` asked the regex engine for a match span on every line, where an
address first asks whether the line can match at all. Timed so, the
substitution rows ran 4.4 to 16.7 times GNU sed's time against the address
row's 2.0, most of all where no line matches (alternation). Issue #17 held
it. For a plain nonempty literal such as `needle`, `s` now takes the match
position directly from the literal scan. This works when neither the pattern
nor the pattern space contains a newline and the engine has an exact proof
of the whole literal. A hit needs no second search through the byte machine,
even when `g` or a number flag resumes the search partway through the line.

Under the same newline restriction, `s` can also scan a single byte class
repeated one or more times, as in `-E 's/[0-9]+/N/g'`. The first byte in the
class starts the match. The first byte outside it, or the end of the line,
ends the match. This uses the compiled class table, not a special rule for
digits. A group, an anchor or a repeat that can match nothing still goes
through the usual search.

Otherwise `s` asks first, as an address does:
- Before the first search of a pattern space, it asks the engine's literal
  prefilter. A literal every match must hold, absent from the line, rules the
  line out. When the prefilter cannot tell, `s` asks the DFA, if the pattern
  has no anchor or word edge, so that the DFA takes one table step a byte.
- Before each later search on the same line (under `g` or a number flag), it
  asks the prefilter over the rest of the line.
- Nothing else is asked: a line the two cannot rule out goes straight to the
  span search.
A line ruled out costs the literal scan, and the DFA's pass when it was
asked, but never a span search. On a line that matches, the bytes read at most
double: the DFA stops at the earliest end of any match, and the prefilter at
its first literal. The output is unchanged;
`tests/cases/span-gate.jsonl` holds the edges where a wrong answer would show.
In the table, `digits` (`-E s/[0-9]+/N/`, no digits in the input, so the DFA
ruled every line out), `class-run` (`-E s/[xz]{4}/Q/`, every line a match and no literal: the
DFA's price) and `line-end` (`-E s/[xz]+$/!/`, an anchor: nothing asked) time
the question itself.

The per-turn regions cost no speed: the same build with the turn's region
removed ran every row longer, by 7% to 64%. One 1 MiB line under `s/x/y/g`
takes molt 0.072 s and GNU sed 0.057 s.

## Building and testing

    tools/fetch-toolchain     # the pinned wolf, lupin and std, by digest
    tools/build               # target/native/molt and target/release/molt
    tools/check-test          # unit tests: checked machine, native, lupin
    tools/check-fmt
    python3 -I tools/check-vendor
    tools/fetch-oracle        # GNU sed 4.10 into .oracle/, in the container
    tools/oracle              # the byte comparison, in the container
    tools/oracle --root       # the cases that need root (tests/root), as root
    tools/mkmolt target/mkmolt   # the static build, twice (below, On PAX)
    tools/pax-posture         # the static build in PAX's posture (below)
    python3 -I tools/speed.py --output target/speed.json   # timed; not gated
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
PAX runs fully static x86-64 executables. `tools/in-container tools/mkmolt
target/mkmolt` builds molt with `cc -static` twice, and refuses the result
unless both builds have one sha256. The binary's own ELF headers must then
say ET_EXEC and x86-64, with no PT_INTERP and no PT_DYNAMIC segment.
`target/mkmolt/sums.txt` names it as `molt <sha256> <bytes>`; `about.txt`
gives the stripped size and the `libc.a` it linked.

The static binary is checked in PAX's posture too. Its live run against the
pinned GNU sed keeps GNU's outcomes: `tools/oracle --bin target/mkmolt/molt
--capture-reference target/pax-reference.json.gz`, written only when nothing
differs. `tools/pax-posture` replays them in the same image with:
- no network;
- the locale data and the image's own `sed` removed;
- no `.oracle/`, so GNU sed is not there and never runs;
- the replay run as a user.

The replay refuses a case changed since the capture, a case the capture never
saw, and a reference taken against another oracle pin. CI's Linux job runs all
three. What PAX's own kernel does with `rename`, `fchmod` and `fchown` is not
checked here.

## Licence

GPL-3.0-or-later with the wolf Training Data Permission: see `LICENSE` and
`LICENSE-TRAINING-DATA`.
