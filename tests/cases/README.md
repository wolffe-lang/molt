# Cases

One JSON object a line in `*.jsonl` files here; `tools/oracle` runs each against
GNU sed 4.10 and molt and compares the bytes. The format is in the header of
`tools/oracle.py`. No case stores an answer: GNU sed gives it on every run.

Hand rows come in families, one file each, named by the family and the
section field:

- `capture.jsonl`: which submatches `&`, `\0` and `\1` to `\9` stand for,
  under BRE and ERE (`notes/first-light.md` describes GNU sed's choice).
