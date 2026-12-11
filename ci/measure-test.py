#!/usr/bin/env python3
"""tools/measure.py's memory gate itself: the verdict on made-up readings, red and green,
and its peak reading against a program that holds a known amount of memory. Runs anywhere
(GNU time on Linux, BSD time on macOS); no molt, no GNU sed. Own code."""
import importlib.util
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('measure', ROOT / 'tools/measure.py')
measure = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(measure)


def side(kib, out='a'):
    return {'peak_kib': kib, 'stdout_bytes': len(out), 'stdout_sha256': out, 'status': 0}


def stream(name, small, large, gnu=2000, out='a'):
    return {'name': name, 'kind': 'stream',
            'sizes': {'small': {'molt': side(small, out), 'gnu': side(gnu)},
                      'large': {'molt': side(large, out), 'gnu': side(gnu)}}}


def growth(name, molt, gnu, out='a'):
    return {'name': name, 'kind': 'growth', 'sizes': {'small': {'molt': side(molt, out), 'gnu': side(gnu)}}}


class Verdict(unittest.TestCase):
    def test_streaming_within_its_ceiling_and_flat_passes(self):
        self.assertEqual(measure.verdict([stream('s', 5000, 5400)]), [])

    def test_a_streaming_row_over_its_ceiling_fails(self):
        failures = measure.verdict([stream('s', 5000, 40000)])
        self.assertEqual(len(failures), 2)
        self.assertIn('s: molt peaks at 40000 KiB on the large input, over 32768', failures)

    def test_a_streaming_row_that_grows_with_its_input_fails(self):
        self.assertEqual(measure.verdict([stream('s', 5000, 7000)]),
                         ['s: molt grows by 2000 KiB from the small input to the large, over 1024'])

    def test_a_growth_row_within_four_times_gnu_passes(self):
        self.assertEqual(measure.verdict([growth('g', 4 * 140000 + 8192, 140000)]), [])

    def test_a_growth_row_past_four_times_gnu_fails(self):
        self.assertEqual(measure.verdict([growth('g', 4 * 140000 + 8193, 140000)]),
                         ['g: molt peaks at 568193 KiB, over 4 x GNU sed\'s 140000 + 8192'])

    def test_a_growth_row_takes_its_own_multiple(self):
        row = growth('h', 3 * 50000 + 8193, 50000)
        row['times'] = 3
        self.assertEqual(measure.verdict([row]), ["h: molt peaks at 158193 KiB, over 3 x GNU sed's 50000 + 8192"])
        row['sizes']['small']['molt']['peak_kib'] = 3 * 50000 + 8192
        self.assertEqual(measure.verdict([row]), [])

    def test_outputs_that_differ_fail(self):
        failures = measure.verdict([growth('g', 1000, 1000, out='b')])
        self.assertEqual(failures, ['g: small: molt and GNU sed give different output or status'])

    def test_a_row_that_fails_on_both_sides_fails(self):
        row = growth('g', 1000, 1000)
        row['sizes']['small']['molt']['status'] = 1
        row['sizes']['small']['gnu']['status'] = 1
        self.assertEqual(measure.verdict([row]), ['g: small: exit status 1, not 0'])

    def test_a_run_that_read_nothing_is_refused(self):
        row = growth('g', 1000, 1000)
        row['sizes']['small']['molt']['peak_kib'] = 0
        row['sizes']['small']['gnu']['peak_kib'] = 0
        self.assertEqual(measure.verdict([row]), ['g: small: no peak was read'])


class Peak(unittest.TestCase):
    def test_peak_sees_what_a_program_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            held = measure.peak([sys.executable, '-I', '-c',
                                 'b = bytearray(48 << 20)\nb[::4096] = b"x" * len(b[::4096])\nprint(len(b))'],
                                pathlib.Path(tmp))
            small = measure.peak([sys.executable, '-I', '-c', 'print(1)'], pathlib.Path(tmp))
        self.assertGreaterEqual(held['peak_kib'], 48 * 1024)
        self.assertLess(small['peak_kib'], held['peak_kib'] - 40 * 1024)
        self.assertEqual(held['stdout_bytes'], len(b'%d\n' % (48 << 20)))
        self.assertEqual(held['status'], 0)


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Verdict),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Peak)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' measure')
    raise SystemExit(not result.wasSuccessful())
