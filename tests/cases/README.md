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

`m1-generated.jsonl` and `m1-captures.jsonl` are written by `tools/m1-cases`
(the product and the seeded capture corpus are in its header and in
`notes/first-light.md`); CI and the local gate check that both are current and
at their floors.
