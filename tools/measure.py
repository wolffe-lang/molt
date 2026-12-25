#!/usr/bin/env python3
"""Memory rows: molt against the pinned GNU sed 4.10 on large inputs, each program's peak
resident memory read by /usr/bin/time (a small parent, so the reading starts near nothing),
standard output drained through a pipe (never /dev/null) and compared by size and sha256
between the two. Gated; nothing here is timed. Own code (the shape of wolffe-lang/scent's
tools/measure.py).

    tools/measure [--bin target/release/molt] [--output target/memory.json] [--scale N]

Inputs (under target/measure/, made here): lines of 64 bytes, every other one holding
`needle` (1 MiB "small" and 16 MiB "large"), and one line of 16 MiB. Rows:
- stream rows, run on both sizes: molt peaks below 32 MiB on each, and grows by at most
  1 MiB from the small input to the large one (molt holds a line, not the input);
- the many-files row, held to the same bounds: -i over 100 files, then over 1,600, of 1 KiB each
  (an edited file leaves nothing behind);
- growth rows, run once on 16 MiB: one long line (molt at most 4 x GNU sed's peak + 8 MiB)
  and the hold space gathering every line, where GNU sed grows with the input too (molt at
  most 3 x GNU sed's peak + 8 MiB).
On every row both programs must give the same output and status. --scale N divides every
input size by N (a functional run elsewhere; the gate is scale 1, in the pinned container).
Exit 1 on any failure; the readings go to target/memory.json either way.
"""
import argparse, hashlib, json, os, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
MIB = 1 << 20
STREAM_CEILING_KIB = 32768
STREAM_GROWTH_KIB = 1024
GROWTH_SLACK_KIB = 8192

STREAM = [
    ('substitute', ['s/needle/NEEDLE/'], False),
    ('last-line', ['-n', '$p'], False),
    ('join-and-split', ['$!N;P;D'], False),
    ('in-place', ['-i', 's/needle/NEEDLE/'], True),
]
GROWTH = [
    ('long-line', ['s/x/y/g'], 'line', 4),
    ('hold-everything', ['H;$!d;x;s/\\n/,/g'], 'large', 3),
]
MANY = ('in-place-many-files', ['-i', 's/needle/NEEDLE/'], {'small': 100, 'large': 1600})
SIZES = {'small': MIB, 'large': 16 * MIB, 'line': 16 * MIB}


def peak(argv, cwd):
    """Run argv under /usr/bin/time in cwd, stdout drained through a pipe; its peak resident memory
    in KiB, the size and sha256 of what it wrote, and its status."""
    with tempfile.TemporaryDirectory() as tmp:
        log = pathlib.Path(tmp) / 'time'
        if sys.platform == 'linux':
            timed = ['/usr/bin/time', '-f', '%M', '-o', str(log)] + argv
        else:
            timed = ['/usr/bin/time', '-l', '-o', str(log)] + argv
        child = subprocess.Popen(timed, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL)
        h, size = hashlib.sha256(), 0
        while chunk := child.stdout.read(65536):
            h.update(chunk)
            size += len(chunk)
        status = child.wait()
        text = log.read_text()
    if sys.platform == 'linux':
        kib = int(text.strip().splitlines()[-1])
    else:
        kib = next(int(line.split()[0]) for line in text.splitlines() if 'maximum resident set size' in line) // 1024
    return {'peak_kib': kib, 'stdout_bytes': size, 'stdout_sha256': h.hexdigest(), 'status': status}


def make_inputs(work, scale):
    block = (b'needle ' + b'x' * 56 + b'\n' + b'other  ' + b'z' * 56 + b'\n') * 8192
    assert len(block) == MIB
    made = {}
    for key in ('small', 'large'):
        path = work / ('lines-%d' % (SIZES[key] // scale))
        if not path.exists():
            with open(path, 'wb') as f:
                for _ in range(SIZES[key] // scale // MIB):
                    f.write(block)
                rest = SIZES[key] // scale % MIB
                f.write(block[:rest - rest % 128])
        made[key] = path
    line = work / ('line-%d' % (SIZES['line'] // scale))
    if not line.exists():
        with open(line, 'wb') as f:
            for _ in range(SIZES['line'] // scale // MIB):
                f.write(b'x' * MIB)
            f.write(b'x' * (SIZES['line'] // scale % MIB) + b'\n')
    made['line'] = line
    return made


def one(binary, argv, path, inplace, work):
    """One program over one input. Under -i a fresh copy is edited and the copy's bytes are its output."""
    if not inplace:
        return peak([str(binary)] + argv + [str(path)], work)
    copy = work / 'edit'
    shutil.copyfile(path, copy)
    reading = peak([str(binary)] + argv + [copy.name], work)
    h = hashlib.sha256()
    with open(copy, 'rb') as f:
        while chunk := f.read(MIB):
            h.update(chunk)
    reading['stdout_bytes'] = copy.stat().st_size
    reading['stdout_sha256'] = h.hexdigest()
    copy.unlink()
    return reading


def many(binary, argv, count, block, work):
    """One program editing `count` fresh files in place; the files' bytes, in order, are its output."""
    tree = work / 'many'
    tree.mkdir()
    names = ['many/%04d' % i for i in range(count)]
    for name in names:
        (work / name).write_bytes(block)
    reading = peak([str(binary)] + argv + names, work)
    data = b''.join((work / name).read_bytes() for name in names)
    reading['stdout_bytes'], reading['stdout_sha256'] = len(data), hashlib.sha256(data).hexdigest()
    shutil.rmtree(tree)
    return reading


def verdict(results):
    """Every failure, as a sentence; none when every row is within its bound."""
    failures = []
    for row in results:
        name = row['name']
        for size, pair in row['sizes'].items():
            if pair['molt']['peak_kib'] <= 0 or pair['gnu']['peak_kib'] <= 0:
                failures.append('%s: %s: no peak was read' % (name, size))
                continue
            same = [pair['molt'][k] == pair['gnu'][k] for k in ('stdout_bytes', 'stdout_sha256', 'status')]
            if all(same) and pair['molt']['status'] != 0:
                failures.append('%s: %s: exit status %d, not 0' % (name, size, pair['molt']['status']))
            elif not all(same):
                failures.append('%s: %s: molt and GNU sed give different output or status' % (name, size))
        if any('no peak' in f for f in failures if f.startswith(name + ':')):
            continue
        if row['kind'] == 'stream':
            small, large = row['sizes']['small']['molt']['peak_kib'], row['sizes']['large']['molt']['peak_kib']
            for size, kib in (('small', small), ('large', large)):
                if kib > STREAM_CEILING_KIB:
                    failures.append('%s: molt peaks at %d KiB on the %s input, over %d'
                                    % (name, kib, size, STREAM_CEILING_KIB))
            if large - small > STREAM_GROWTH_KIB:
                failures.append('%s: molt grows by %d KiB from the small input to the large, over %d'
                                % (name, large - small, STREAM_GROWTH_KIB))
        else:
            times = row.get('times', 4)
            molt, gnu = row['sizes']['small']['molt']['peak_kib'], row['sizes']['small']['gnu']['peak_kib']
            if molt > times * gnu + GROWTH_SLACK_KIB:
                failures.append("%s: molt peaks at %d KiB, over %d x GNU sed's %d + %d"
                                % (name, molt, times, gnu, GROWTH_SLACK_KIB))
    return failures


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bin', default='target/release/molt')
    ap.add_argument('--gnu', default='.oracle/sed')
    ap.add_argument('--output', default='target/memory.json')
    ap.add_argument('--scale', type=int, default=1)
    a = ap.parse_args()
    if a.scale == 1 and os.environ.get('MOLT_IN_CONTAINER') != '1':
        print('measure: REFUSED: the memory gate runs in the pinned container (tools/in-container)', flush=True)
        return 2
    binaries = {'molt': (ROOT / a.bin).resolve(), 'gnu': (ROOT / a.gnu).resolve()}
    for name, path in binaries.items():
        if not path.is_file():
            print('measure: REFUSED: no %s at %s' % (name, path), flush=True)
            return 2
    work = ROOT / 'target' / 'measure'
    work.mkdir(parents=True, exist_ok=True)
    inputs = make_inputs(work, a.scale)
    out = {'scale': a.scale, 'binaries': {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in binaries.items()},
           'inputs': {k: v.stat().st_size for k, v in inputs.items()},
           'floor': {k: peak([str(v), '--version'], work)['peak_kib'] for k, v in binaries.items()},
           'rows': []}
    print('measure: floors (--version) molt %d KiB, gnu %d KiB' % (out['floor']['molt'], out['floor']['gnu']), flush=True)
    for name, argv, inplace in STREAM:
        row = {'name': name, 'kind': 'stream', 'argv': argv, 'sizes': {}}
        for size in ('small', 'large'):
            key = size
            row['sizes'][size] = {p: one(b, argv, inputs[key], inplace, work) for p, b in binaries.items()}
            row['sizes'][size]['bytes'] = inputs[key].stat().st_size
            print('memory %s %s: molt %d KiB, gnu %d KiB (%d bytes in)' % (
                name, size, row['sizes'][size]['molt']['peak_kib'], row['sizes'][size]['gnu']['peak_kib'],
                inputs[key].stat().st_size), flush=True)
        out['rows'].append(row)
    name, argv, counts = MANY
    row = {'name': name, 'kind': 'stream', 'argv': argv, 'sizes': {}}
    block = (b'needle ' + b'x' * 56 + b'\n') * 16
    for size, count in counts.items():
        row['sizes'][size] = {p: many(b, argv, count, block, work) for p, b in binaries.items()}
        row['sizes'][size]['bytes'] = count * len(block)
        print('memory %s %s: molt %d KiB, gnu %d KiB (%d files in)' % (
            name, size, row['sizes'][size]['molt']['peak_kib'], row['sizes'][size]['gnu']['peak_kib'], count), flush=True)
    out['rows'].append(row)
    for name, argv, key, times in GROWTH:
        row = {'name': name, 'kind': 'growth', 'argv': argv, 'times': times,
               'sizes': {'small': {p: one(b, argv, inputs[key], False, work) for p, b in binaries.items()}}}
        row['sizes']['small']['bytes'] = inputs[key].stat().st_size
        print('memory %s: molt %d KiB, gnu %d KiB (%d bytes in)' % (
            name, row['sizes']['small']['molt']['peak_kib'], row['sizes']['small']['gnu']['peak_kib'],
            inputs[key].stat().st_size), flush=True)
        out['rows'].append(row)
    failures = verdict(out['rows'])
    out['failures'] = failures
    (ROOT / a.output).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / a.output).write_text(json.dumps(out, indent=1, sort_keys=True) + '\n')
    shutil.rmtree(work)
    for f in failures:
        print('FAIL ' + f, flush=True)
    print('measure: %d rows, %d failures%s' % (len(out['rows']), len(failures),
                                              '' if a.scale == 1 else ' (scale 1/%d: not the gate)' % a.scale),
          flush=True)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
