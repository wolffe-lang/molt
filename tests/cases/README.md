# Cases

One JSON object a line in `*.jsonl` files here; `tools/oracle` runs each against
GNU sed 4.10 and molt and compares the bytes. The format is in the header of
`tools/oracle.py`. No case stores an answer: GNU sed gives it on every run.

Hand rows come in families, one file each, named by the family and the
section field:

- `capture.jsonl`: which submatches `&`, `\0` and `\1` to `\9` stand for,
  under BRE and ERE (`notes/first-light.md` describes GNU sed's choice).
- `empty-match.jsonl`: `s///g` and `s///N` around empty matches.
- `icase.jsonl`: the `I` flag in `s` and in addresses.
- `subst.jsonl`: the `s` flags, `w` to a file and to the standard streams,
  replacements, delimiters, and their errors.
- `regex.jsonl`: sed's regex syntax at its edges, its errors, and a newline in
  the pattern space.
- `file.jsonl`: missing inputs, a directory operand, several files and `-s`.
- `newline.jsonl`: a last line without a newline, and a NUL inside a line.
- `address.jsonl`: reversed and regex-ended ranges, a line past the end.
- `cli.jsonl`: options, usage, the program's name in messages, and script
  errors.
- `inplace.jsonl`: `-i` with `s`, `p` and `d`, with the directory left behind
  compared (types, modes, bytes, link counts and inode identity).
- `inplace-next.jsonl`: `-i` over several files, where one leaves something behind that
  the next must not see: a last line without its newline, a buffer, a failed write or
  the name in its message, and a `q`.
- `byte-name.jsonl`: names that are not UTF-8 (an input file, an `-i` file
  and suffix, a `-f` file and a `w` file), each beside a file named `?` that
  must be left alone. macOS cannot make such names, so there the cases that
  need one are refused before either program runs.
- `span-gate.jsonl`: what `s` asks before it searches a line for a span (the
  regex engine's literal prefilter, then its DFA), at the edges where a wrong
  answer would show: a line holding the literal with no match on it, literals
  inside an alternation, empty matches under `g` and a number flag, the next
  literal right where a search resumes, and a pattern space holding every byte
  value.
- `chunk-edge.jsonl`: files longer than one 65,536-byte read, with a read's edge
  between two lines, inside a line, right before a newline, and with one line
  over several reads that ends without a newline.
- `output-edge.jsonl`: what reaches an output, in runs of untouched lines longer
  and shorter than a buffer, parted by each command that writes or changes a line;
  a last line without a newline; one line longer than any buffer; and a file-size
  limit met inside a run.
- `output-bytes.jsonl`: the same with bytes that are not text (lone high bytes, NUL),
  characters of two to four bytes, very short and empty lines, and one line over
  many reads, with characters cut by a read, changed at its start, inside and end.
- `search-edge.jsonl`: literals and what a match must hold, looked for over several
  reads: at the edge of a read, at both ends of a line, twice in a line, in either
  case, after `^`, in a line a command changed, and in a pattern space of several lines.
- `refs-span.jsonl`: where a match with a back-reference lies: the farthest end, a path that
  fails and gives its groups back, an empty or unset group, and loops round one.
- `fixed-span.jsonl`: patterns that match one length only, round a literal: places that fail
  and are tried again further on, the ends of a line, and patterns close to them that match
  several lengths.
- `same-length.jsonl`: replacements as long as what they replace, and `y`: lines printed
  before and after the change, searched again, held, joined, and replaced by other lengths.
- `table-span.jsonl`: which match is the leftmost and how long it is, where starts fail
  before one succeeds, a line costs many steps, or a pattern needs many states.
- `walk-groups.jsonl`: several matches with one regex, or two in turn, whose groups differ:
  what one match set must not be seen in the next.
- `nested-repeat.jsonl`: which submatches `\1` to `\9` stand for when a repeat
  sits inside another repeat: copies with no minimum, a loop that took an
  empty iteration of a loop inside it, empty branches of an alternation, a
  loop over an alternation whose side matches empty, and the copies of a
  repeat after its first. Each row is one pattern on one line.

`m1-generated.jsonl` is written by `tools/m1-cases` (the product is in its
header and in `notes/first-light.md`). The same tool writes the seeded capture
corpus, `tests/corpus/m1-captures.jsonl`, which is not a case file here: it is
kept out of the gate until molt's submatch model is complete, and compared with
`tools/oracle --field --cases tests/corpus`. CI and the local gate check that
both files are current and at their floors.

Rows for the M1 commands (`notes/commands.md`), by family, committed before the
code that makes them agree: `multiline` (N, n, D, P, G, H, x), `addressing`
(0,/re/, first~step, addr,+N, addr,~N, !), `text` (a, i, c), `translate` (y),
`quit` (q, =), `block` ({ }), `branch` (b, t, labels), `script-file` (-f),
`null-data` (-z), `option` (-u and the refused options), `dialect` (the rest of
sed's regex syntax), `stress` (long lines, one of 1 MiB under `s///g` with a
10-second bound) and `insert-command`.
