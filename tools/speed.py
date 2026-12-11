#!/usr/bin/env python3
"""Speed rows: molt against the pinned GNU sed 4.10 on one large input, timed. Recorded,
not gated. Own code (the shape of wolffe-lang/scent's tools/speed).

    tools/speed --output FILE [--bin target/release/molt] [--gnu .oracle/sed]
                [--before-bin PATH] [--cpus 4] [--size-mib 256] [--rounds 5] [--warmups 2]

Refuses unless this process is pinned to exactly --cpus CPUs (taskset), so a timed row is
never read off a whole busy host. The input is lines of 64 bytes, every other one holding
`needle` (--size-mib MiB). Each row runs every program --warmups times, then --rounds
times, interleaved in one order each round: molt, GNU sed, the --before-bin molt (when
given), then GNU sed again as a control; every run's time is printed. Every run's standard
output (or, under -i, the edited file) must have the same sha256 and size for all programs,
and its status 0. A row records each program's seconds and median, the ratio of molt's
median to GNU sed's (and to the before molt's), and the control: GNU sed again over GNU
sed. A control more than 3% from 1 voids the row (the host moved under it): recorded as
void, never as a verdict.
"""
import argparse, hashlib, json, os, pathlib, shutil, statistics, subprocess, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
MIB = 1 << 20

ROWS = [
    ('copy', ['-n', 'p'], False),
    ('substitute', ['s/needle/X/'], False),
    ('substitute-every', ['s/e/E/g'], False),
    ('select', ['-n', '/needle/p'], False),
    ('submatches', ['s/\\(ne\\)\\(edle\\)/\\2\\1/'], False),
    ('alternation', ['-E', 's/(a|b)+c/x/'], False),
    ('translate', ['y/abcxz/ABCXZ/'], False),
    ('join-and-split', ['$!N;P;D'], False),
    ('in-place', ['-i', 's/needle/X/'], True),
    # What `s` asks before its span search: no line holds a digit and no literal says so;
    # every line matches and no literal helps; an anchor leaves it to the span search.
    ('digits', ['-E', 's/[0-9]+/N/'], False),
    ('class-run', ['-E', 's/[xz]{4}/Q/'], False),
    ('line-end', ['-E', 's/[xz]+$/!/'], False),
]


def pinned(cpus):
    """The CPUs this process may run on, when they are exactly `cpus` of them; None otherwise."""
    if not hasattr(os, 'sched_getaffinity'):
        return None
    mine = sorted(os.sched_getaffinity(0))
    return mine if len(mine) == cpus else None


def make_input(path, size):
    block = (b'needle ' + b'x' * 56 + b'\n' + b'other  ' + b'z' * 56 + b'\n') * 8192
    with open(path, 'wb') as f:
        for _ in range(size // MIB):
            f.write(block)


def run_once(binary, argv, data, inplace, work):
    """One timed run: (seconds, (status, sha256, bytes))."""
    if inplace:
        copy = work / 'edit'
        shutil.copyfile(data, copy)
        start = time.perf_counter()
        status = subprocess.run([str(binary)] + argv + [copy.name], cwd=work, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        seconds = time.perf_counter() - start
        h = hashlib.sha256()
        with open(copy, 'rb') as f:
            while chunk := f.read(MIB):
                h.update(chunk)
        answer = (status, h.hexdigest(), copy.stat().st_size)
        copy.unlink()
        return seconds, answer
    start = time.perf_counter()
    child = subprocess.Popen([str(binary)] + argv + [str(data)], cwd=work, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    h, size = hashlib.sha256(), 0
    while chunk := child.stdout.read(65536):
        h.update(chunk)
        size += len(chunk)
    status = child.wait()
    return time.perf_counter() - start, (status, h.hexdigest(), size)


CONTROL_BAND = 0.03


def round_order(programs):
    """The order the programs run in, the same every round: molt, GNU sed, before, GNU sed again."""
    return list(programs)


def row_summary(name, argv, times, answers):
    """A row's record from each program's seconds; refuses a row whose programs disagreed or failed."""
    if len(answers) != 1:
        raise SystemExit('speed: REFUSED: %s: the programs gave different outputs: %s' % (name, sorted(answers)))
    status, digest, size = next(iter(answers))
    if status != 0:
        raise SystemExit('speed: REFUSED: %s: exit status %d' % (name, status))
    medians = {k: statistics.median(v) for k, v in times.items()}
    row = {'name': name, 'argv': argv, 'seconds': times, 'median': medians,
           'output': {'sha256': digest, 'bytes': size},
           'ratio_gnu': medians['molt'] / medians['gnu']}
    if 'before' in medians:
        row['ratio_before'] = medians['molt'] / medians['before']
    if 'gnu-again' in medians:
        row['control'] = medians['gnu-again'] / medians['gnu']
        row['void'] = abs(row['control'] - 1.0) > CONTROL_BAND + 1e-9
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--output', required=True)
    ap.add_argument('--bin', default='target/release/molt')
    ap.add_argument('--gnu', default='.oracle/sed')
    ap.add_argument('--before-bin')
    ap.add_argument('--cpus', type=int, default=4)
    ap.add_argument('--size-mib', type=int, default=256)
    ap.add_argument('--rounds', type=int, default=5)
    ap.add_argument('--warmups', type=int, default=2)
    a = ap.parse_args()
    cpus = pinned(a.cpus)
    if cpus is None:
        print('speed: REFUSED: run pinned to exactly %d CPUs (taskset -c ...)' % a.cpus, flush=True)
        return 2
    bins = {'molt': (ROOT / a.bin).resolve(), 'gnu': (ROOT / a.gnu).resolve()}
    if a.before_bin:
        bins['before'] = (ROOT / a.before_bin).resolve()
    bins['gnu-again'] = bins['gnu']
    for name, path in bins.items():
        if not path.is_file():
            print('speed: REFUSED: no %s at %s' % (name, path), flush=True)
            return 2
    out = {'cpus': cpus, 'host': os.uname().nodename, 'rounds': a.rounds, 'warmups': a.warmups, 'size_mib': a.size_mib,
           'binaries': {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in bins.items()}, 'rows': []}
    with tempfile.TemporaryDirectory(prefix='speed-', dir=ROOT / 'target') as tmp:
        work = pathlib.Path(tmp)
        data = work / 'lines'
        make_input(data, a.size_mib * MIB)
        for name, argv, inplace in ROWS:
            times = {k: [] for k in bins}
            answers = set()
            for turn in range(a.warmups + a.rounds):
                warm = turn < a.warmups
                for program in round_order(bins):
                    seconds, answer = run_once(bins[program], argv, data, inplace, work)
                    answers.add(answer)
                    if not warm:
                        times[program].append(seconds)
                    print('run %s %s %s %d seconds=%.4f' % (name, program, 'warmup' if warm else 'round',
                                                           turn + 1 - (0 if warm else a.warmups), seconds), flush=True)
            row = row_summary(name, argv, times, answers)
            out['rows'].append(row)
            print('speed %s: %s' % (name, json.dumps({k: round(v, 4) for k, v in row['median'].items()})) +
                  ' molt/gnu %.2f' % row['ratio_gnu'] +
                  (' molt/before %.3f' % row['ratio_before'] if 'ratio_before' in row else '') +
                  ' control %.3f%s' % (row['control'], ' VOID' if row['void'] else ''), flush=True)
            (ROOT / a.output).write_text(json.dumps(out, indent=1, sort_keys=True) + '\n')
    void = [r['name'] for r in out['rows'] if r['void']]
    print('speed: %d rows recorded (not gated), %d void%s' % (len(out['rows']), len(void),
                                                            (': ' + ' '.join(void)) if void else ''), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
