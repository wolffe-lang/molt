# Root cases

Cases here need root. `tools/oracle --root` runs them as root in the pinned
container (`tools/in-container --root tools/oracle --root`); the format is that
of `tests/cases/` (the header of `tools/oracle.py`) with three more fields:
a file's `owner`, the case directory's `dir` (owner and mode) and `run_as`,
the user (uid and gid, no other group) both programs run as. Without
`run_as` they run as root. The directory left behind is compared with each
entry's owner and group.

- `owner.jsonl`: `-i` as root and as an ordinary user (uid 1000): an owner
  and group kept or lost, with and without a backup suffix; set-user-ID and
  set-group-ID, with and without group execute, and with no output written
  (where only the order of the owner and the mode decides what is kept); a
  sticky file and a sticky directory; a directory or file the user cannot write, and a file the user
  cannot read.
