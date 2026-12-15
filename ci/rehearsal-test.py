#!/usr/bin/env python3
"""ci/rehearsal-test.py — the release rehearsal's host selection, proven.
python3 and bash only; reads .github/workflows/release-rehearsal.yml.

The rehearsal builds and smokes the release archive on linux x86-64 on every
pull-request push that touches its paths. Its macOS legs (build and smoke on
macos-15) run only under the `full-matrix` label, which is the merge gate,
and on a dispatch: the org's few macOS runners are not spent on every push.

  R1  the triggers: a pull request's opened, synchronize, reopened and
      labeled events (adding full-matrix starts the macOS legs at the head),
      and the dispatch.
  R2  no concurrency group: no rehearsal run cancels another, so a label
      never cancels a run at the same head.
  R3  `prepare` runs unless the event is another label's `labeled`.
  R4  the hosts, from the step's own shell: an ordinary push and a near-miss
      label rehearse linux alone; full-matrix, among other labels or alone,
      and a dispatch add macOS; linux is in every selection.
  R5  `build` and `smoke` take their legs from `prepare` and name no host of
      their own; the legs are the ones they ran before, so a labelled run's
      jobs keep their names.
  R6  a run that leaves the macOS legs says so by name, in a job that runs
      exactly when they are left.
  R7  this file runs in `prepare` before the hosts are chosen.

Exit 0 when every check passes, 1 otherwise.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "release-rehearsal.yml")
LINUX = {"os": "ubuntu-24.04", "host": "x86_64-unknown-linux-gnu"}
MACOS = {"os": "macos-15", "host": "aarch64-apple-darwin"}
fails = 0


def say(ok, what):
    global fails
    print("rehearsal-test: %s %s" % ("PASS" if ok else "FAIL", what))
    fails += not ok


def job(text, name):
    m = re.search(r"^  %s:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)" % re.escape(name), text, re.M | re.S)
    return m.group(1) if m else ""


def step_run(block, step_id):
    m = re.search(r"^      - id: %s\n(?:        (?!run:).*\n)*        run: \|\n((?:(?:          .*)?\n)*)" % re.escape(step_id), block, re.M)
    return "\n".join(l[10:] for l in m.group(1).splitlines()) + "\n" if m else None


def hosts(script, event, labels):
    with tempfile.TemporaryDirectory(prefix="rehearsal-test-") as d:
        out = os.path.join(d, "out")
        open(out, "w").close()
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "EVENT": event, "LABELS": labels, "GITHUB_OUTPUT": out}
        r = subprocess.run(["bash", "-e", "-c", script], env=env, capture_output=True, text=True)
        if r.returncode != 0:
            return None
        got = dict(l.split("=", 1) for l in open(out).read().splitlines() if "=" in l)
    try:
        return json.loads(got.get("hosts", "")), got.get("macos")
    except ValueError:
        return None


text = open(WORKFLOW, encoding="utf-8").read()
on = text.split("\njobs:\n", 1)[0]
paths = re.search(r"^    paths:\n((?:      - .*\n)+)", on, re.M)
paths = [l.strip()[2:].strip("'\"") for l in paths.group(1).splitlines()] if paths else []
say(re.search(r"^  pull_request:\n(?:    #.*\n)*    types: \[opened, synchronize, reopened, labeled\]\n", on, re.M) is not None
    and re.search(r"^  workflow_dispatch:", on, re.M) is not None
    and any(p in ("ci/rehearsal-test.py", "ci/**") for p in paths),
    "R1 a pull request's pushes and its labeled event start the rehearsal, and so does a dispatch; a change to this file does too")
say("concurrency:" not in text and "cancel-in-progress" not in text,
    "R2 no concurrency group: no rehearsal run cancels another, a label never cancels a run at the same head")
prep = job(text, "prepare")
say("    if: ${{ github.event.action != 'labeled' || github.event.label.name == 'full-matrix' }}\n" in prep,
    "R3 prepare runs unless the event is another label's labeled")

script = step_run(prep, "hosts")
rows = (
    ("pull_request", "", [LINUX], "false", "an ordinary push rehearses linux alone"),
    ("pull_request", "ci,full-matrix-extra,not-full-matrix", [LINUX], "false", "a near-miss label rehearses linux alone"),
    ("pull_request", "full-matrix", [LINUX, MACOS], "true", "full-matrix adds macOS"),
    ("pull_request", "docs,full-matrix,ci", [LINUX, MACOS], "true", "full-matrix among other labels adds macOS"),
    ("workflow_dispatch", "", [LINUX, MACOS], "true", "a dispatch adds macOS"),
)
if script is None:
    say(False, "R4 prepare has the hosts step (id: hosts) with a run block")
else:
    for event, labels, want, mac, what in rows:
        got = hosts(script, event, labels)
        say(got == (want, mac), "R4 %s (%s)" % (what, got))

legs = "        include: ${{ fromJSON(needs.prepare.outputs.hosts) }}\n"
say(all("    needs: prepare\n" in job(text, j) or "    needs: [prepare, build]\n" in job(text, j) for j in ("build", "smoke"))
    and all(legs in job(text, j) and "    runs-on: ${{ matrix.os }}\n" in job(text, j)
            and not re.search(r"^          - \{os: ", job(text, j), re.M) for j in ("build", "smoke"))
    and "      hosts: ${{ steps.hosts.outputs.hosts }}\n" in prep and "      macos: ${{ steps.hosts.outputs.macos }}\n" in prep
    and script is not None and "linux='%s'" % json.dumps(LINUX, separators=(",", ":")) in script
    and "macos='%s'" % json.dumps(MACOS, separators=(",", ":")) in script,
    "R5 build and smoke take their legs from prepare, the legs they ran before, with no host list of their own")

left = job(text, "macos-left")
name = re.search(r"^    name: (.*)$", left, re.M)
say("    needs: prepare\n" in left and "    if: ${{ needs.prepare.outputs.macos == 'false' }}\n" in left
    and "    runs-on: ubuntu-24.04\n" in left and name is not None
    and "macOS rehearsal skipped" in name.group(1) and "full-matrix" in name.group(1),
    "R6 a run that leaves the macOS legs says so by name (%s)" % (name.group(1) if name else "no name"))
say("        run: python3 -I ci/rehearsal-test.py\n" in prep and script is not None
    and prep.index("ci/rehearsal-test.py") < prep.index("      - id: hosts\n"),
    "R7 prepare runs this file before it chooses the hosts")

print("rehearsal-test: %s" % ("PASS" if fails == 0 else "FAIL (%d)" % fails))
sys.exit(1 if fails else 0)
