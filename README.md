# molt

`sed` in [wolf](https://github.com/wolffe-lang/wolf-lang), compared byte for
byte with GNU sed 4.10.

## Status

This is the scaffold: the toolchain and oracle pins, the byte harness, the
regex engine and CI. `molt --help` and `molt --version` work. No sed command
is implemented yet. The first build that runs scripts is planned in
`notes/first-light.md`; its rows arrive in `tests/cases/` before the code, so
every one of them differs from GNU sed today.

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
engine code will sit beside the copies in files named `sed_*.lu`.

## Building and testing

    tools/fetch-toolchain     # the pinned wolf, lupin and std, by digest
    tools/build               # target/native/molt and target/release/molt
    tools/check-test          # unit tests: checked machine, native, lupin
    tools/check-fmt
    python3 -I tools/check-vendor
    tools/fetch-oracle        # GNU sed 4.10 into .oracle/, in the container
    tools/oracle              # the byte comparison, in the container
    tools/in-container tools/gate

`tools/in-container` runs a command in the pinned image as the calling user
(podman by default; `MOLT_ENGINE=docker` for docker).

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
