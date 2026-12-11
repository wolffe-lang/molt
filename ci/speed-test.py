#!/usr/bin/env python3
"""tools/speed.py's own logic: the row record and its refusals, and the CPU pin it demands.
No timing is read here. Own code."""
import importlib.util
import os
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('speed', ROOT / 'tools/speed.py')
speed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(speed)


class Rows(unittest.TestCase):
    def test_a_row_records_medians_and_ratios(self):
        row = speed.row_summary('r', ['p'], {'molt': [3.0, 1.0, 2.0], 'gnu': [1.0, 0.5, 2.0], 'before': [2.0, 2.0, 4.0]},
                                {(0, 'aa', 10)})
        self.assertEqual(row['median'], {'molt': 2.0, 'gnu': 1.0, 'before': 2.0})
        self.assertEqual(row['ratio_gnu'], 2.0)
        self.assertEqual(row['ratio_before'], 1.0)
        self.assertEqual(row['output'], {'sha256': 'aa', 'bytes': 10})

    def test_a_control_within_three_percent_keeps_the_row(self):
        row = speed.row_summary('r', ['p'], {'molt': [2.0], 'gnu': [1.0], 'gnu-again': [1.03]}, {(0, 'aa', 10)})
        self.assertEqual(row['control'], 1.03)
        self.assertFalse(row['void'])

    def test_a_control_past_three_percent_voids_the_row(self):
        for again in (1.031, 0.969):
            row = speed.row_summary('r', ['p'], {'molt': [2.0], 'gnu': [1.0], 'gnu-again': [again]}, {(0, 'aa', 10)})
            self.assertTrue(row['void'], again)

    def test_the_programs_run_in_one_order_each_round(self):
        self.assertEqual(speed.round_order(['molt', 'gnu', 'before', 'gnu-again']), ['molt', 'gnu', 'before', 'gnu-again'])
        self.assertEqual(speed.round_order(['molt', 'gnu', 'gnu-again']), ['molt', 'gnu', 'gnu-again'])

    def test_programs_that_disagree_are_refused(self):
        with self.assertRaises(SystemExit) as e:
            speed.row_summary('r', ['p'], {'molt': [1.0], 'gnu': [1.0]}, {(0, 'aa', 10), (0, 'bb', 10)})
        self.assertIn('r: the programs gave different outputs', str(e.exception))

    def test_a_failed_run_is_refused(self):
        with self.assertRaises(SystemExit) as e:
            speed.row_summary('r', ['p'], {'molt': [1.0], 'gnu': [1.0]}, {(4, 'aa', 0)})
        self.assertIn('r: exit status 4', str(e.exception))


class Pin(unittest.TestCase):
    def test_a_pin_of_another_size_is_none(self):
        if not hasattr(os, 'sched_getaffinity'):
            self.assertIsNone(speed.pinned(4))
            return
        mine = len(os.sched_getaffinity(0))
        self.assertIsNone(speed.pinned(mine + 1))
        self.assertEqual(len(speed.pinned(mine)), mine)


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Rows),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Pin)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' speed')
    raise SystemExit(not result.wasSuccessful())
