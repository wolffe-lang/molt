#!/usr/bin/env python3
"""The reference capture and its replay (tools/oracle --capture-reference, --replay-reference):
GNU sed's outcomes kept from a green live run, then compared against with GNU absent. Its
functions are called directly, and main() end to end in a scratch checkout with sh scripts
standing in for both programs, so this runs anywhere without GNU sed or molt. Own code (the
checks of wolffe-lang/scent's tools/oracle-replay-test)."""
import contextlib
import gzip
import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock
ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('oracle', ROOT / 'tools/oracle.py')
oracle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(oracle)
PIN = {'version_line': 'sed (GNU sed) 4.10', 'binary_sha256': 'ab' * 32}
CLEAN = {'agree': 3, 'reviewed': 1, 'differ': 0, 'stale-review': 0, 'setup-refused': 0}
OUTCOME = ['6f6b0a', '', 0, None]


def quiet(call, *args):
    """(exit code or None, return value or None, what was printed)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            return None, call(*args), out.getvalue()
        except SystemExit as e:
            return e.code, None, out.getvalue()


class Reference(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = pathlib.Path(self.tmp.name) / 'target' / 'reference.json.gz'

    def write(self, counts=CLEAN, captured=None):
        captured = {'a': {'case_sha256': '0' * 64, 'gnu': OUTCOME}} if captured is None else captured
        return quiet(oracle.write_reference, self.path, PIN, captured, counts)

    def test_a_clean_run_writes_what_a_replay_reads_back(self):
        self.assertIsNone(self.write()[0])
        code, cases, _ = quiet(oracle.load_reference, self.path, PIN)
        self.assertIsNone(code)
        self.assertEqual(cases, {'a': {'case_sha256': '0' * 64, 'gnu': OUTCOME}})

    def test_the_file_is_gzip_with_no_time_and_the_same_bytes_each_time(self):
        self.write()
        first = self.path.read_bytes()
        self.assertEqual(first[:2], b'\x1f\x8b')
        self.assertEqual(first[4:8], b'\0\0\0\0', 'mtime 0')
        self.path.unlink()
        self.write()
        self.assertEqual(self.path.read_bytes(), first)

    def test_only_a_run_with_nothing_wrong_may_capture(self):
        for key in ('differ', 'stale-review', 'setup-refused'):
            code, _, said = self.write(dict(CLEAN, **{key: 1}))
            self.assertEqual(code, 2, key)
            self.assertIn('REFUSED', said)
            self.assertFalse(self.path.exists(), key)

    def test_a_pin_drift_is_refused(self):
        self.write()
        code, _, said = quiet(oracle.load_reference, self.path, dict(PIN, binary_sha256='cd' * 32))
        self.assertEqual(code, 2)
        self.assertIn('pin', said)

    def test_a_file_that_is_not_a_reference_is_refused(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b'not gzip')
        self.assertEqual(quiet(oracle.load_reference, self.path, PIN)[0], 2)
        self.assertEqual(quiet(oracle.load_reference, self.path.with_name('absent.gz'), PIN)[0], 2)

    def test_a_missing_case_is_refused(self):
        code, _, said = quiet(oracle.replayed, {}, 'a', '0' * 64)
        self.assertEqual(code, 2)
        self.assertIn('a has no outcome', said)

    def test_a_changed_case_is_refused(self):
        code, _, said = quiet(oracle.replayed, {'a': {'case_sha256': '0' * 64, 'gnu': OUTCOME}}, 'a', '1' * 64)
        self.assertEqual(code, 2)
        self.assertIn('changed since', said)

    def test_an_unchanged_case_gives_its_outcome(self):
        self.assertEqual(oracle.replayed({'a': {'case_sha256': '0' * 64, 'gnu': OUTCOME}}, 'a', '0' * 64), OUTCOME)

    def test_the_case_digest_is_the_one_reviews_use(self):
        case = {'name': 'a', 'argv': ['p']}
        self.assertEqual(oracle.case_digest(case), oracle.hashlib.sha256(json.dumps(case, sort_keys=True).encode()).hexdigest())


GNU = '#!/bin/sh\nprintf "%s\\n" "$@"\n'
OTHER = '#!/bin/sh\nprintf "x%s\\n" "$@"\n'


class EndToEnd(unittest.TestCase):
    """main() in a scratch checkout: a capture by a stand-in GNU, then replays with it deleted."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / 'molt'
        (self.root / 'tests' / 'cases').mkdir(parents=True)
        (self.root / 'tests' / 'divergences.json').write_text('{}\n')
        self.cases([{'name': 'one', 'argv': ['p']}, {'name': 'two', 'argv': ['-n', 'p'], 'stdin': {'text': 'a\n'}}])
        self.pin('312dc600')
        self.gnu = self.script('gnu', GNU)
        self.molt = self.script('target/molt', GNU)
        patches = [mock.patch.object(oracle, 'ROOT', self.root),
                   mock.patch.dict(os.environ, {'MOLT_IN_CONTAINER': '1'})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def cases(self, cases):
        (self.root / 'tests' / 'cases' / 'a.jsonl').write_text(''.join(json.dumps(c) + '\n' for c in cases))

    def pin(self, digest):
        (self.root / 'molt-oracle.toml').write_text('[oracle]\nversion_line = "sed (GNU sed) 4.10"\n'
                                                    'binary_sha256 = "%s"\n' % digest)

    def script(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)
        return path

    def main(self, *args, reference=None):
        def pinned():
            if reference is None:
                raise AssertionError('a replay asked for the GNU binary')
            return reference
        with mock.patch.object(oracle, 'pinned_reference', pinned), mock.patch.object(sys, 'argv', ['oracle', *args]):
            return quiet(oracle.main)

    def capture(self):
        code, rc, said = self.main('--bin', 'target/molt', '--capture-reference', 'target/ref.json.gz', reference=self.gnu)
        self.assertEqual((code, rc), (None, 0), said)
        self.assertTrue((self.root / 'target' / 'ref.json.gz').is_file())

    def replay(self):
        return self.main('--bin', 'target/molt', '--replay-reference', 'target/ref.json.gz')

    def test_an_unchanged_capture_replays_exactly_with_gnu_gone(self):
        self.capture()
        self.gnu.unlink()
        code, rc, said = self.replay()
        self.assertEqual((code, rc), (None, 0), said)
        self.assertIn('REPLAY', said)
        self.assertIn('2 cases: 2 agree, 0 reviewed, 0 differ', said)

    def test_the_capture_holds_gnus_outcomes_by_case(self):
        self.capture()
        ref = json.loads(gzip.decompress((self.root / 'target' / 'ref.json.gz').read_bytes()))
        self.assertEqual(sorted(ref['cases']), ['one', 'two'])
        self.assertEqual(bytes.fromhex(ref['cases']['two']['gnu'][0]), b'-n\np\n')
        self.assertEqual(ref['oracle']['binary_sha256'], '312dc600')

    def test_a_molt_that_answers_otherwise_differs(self):
        self.capture()
        self.script('target/molt', OTHER)
        code, rc, said = self.replay()
        self.assertEqual((code, rc), (None, 1), said)
        self.assertIn('DIFFER one', said)

    def test_a_changed_outcome_in_the_file_differs(self):
        self.capture()
        path = self.root / 'target' / 'ref.json.gz'
        ref = json.loads(gzip.decompress(path.read_bytes()))
        ref['cases']['one']['gnu'][0] = '00'
        path.write_bytes(gzip.compress(json.dumps(ref).encode(), mtime=0))
        code, rc, said = self.replay()
        self.assertEqual((code, rc), (None, 1), said)
        self.assertIn('DIFFER one', said)

    def test_a_changed_case_refuses_before_any_case_runs(self):
        self.capture()
        oracle.shutil.rmtree(self.root / 'target' / 'oracle')
        self.cases([{'name': 'one', 'argv': ['p']}, {'name': 'two', 'argv': ['-n', '$p'], 'stdin': {'text': 'a\n'}}])
        code, _, said = self.replay()
        self.assertEqual(code, 2)
        self.assertIn('two changed since', said)
        self.assertFalse((self.root / 'target' / 'oracle' / 'work').exists(), 'no case ran, not even the first')

    def test_a_case_the_capture_never_saw_refuses(self):
        self.capture()
        self.cases([{'name': 'one', 'argv': ['p']}, {'name': 'two', 'argv': ['-n', 'p'], 'stdin': {'text': 'a\n'}},
                    {'name': 'three', 'argv': ['d']}])
        code, _, said = self.replay()
        self.assertEqual(code, 2)
        self.assertIn('three has no outcome', said)

    def test_a_pin_drift_refuses(self):
        self.capture()
        self.pin('99999999')
        code, _, said = self.replay()
        self.assertEqual(code, 2)
        self.assertIn('pin', said)

    def test_a_failed_live_run_writes_no_reference(self):
        self.script('target/molt', OTHER)
        old = self.root / 'target' / 'ref.json.gz'
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_bytes(b'an earlier capture')
        code, _, said = self.main('--bin', 'target/molt', '--capture-reference', 'target/ref.json.gz', reference=self.gnu)
        self.assertEqual(code, 2, said)
        self.assertFalse(old.exists(), 'the earlier file is gone, not left to look current')

    def test_capture_and_replay_go_with_the_gate_alone(self):
        for args in (['--capture-reference', 'r', '--replay-reference', 'r'], ['--field', '--replay-reference', 'r'],
                     ['--field', '--capture-reference', 'r'], ['--root', '--replay-reference', 'r'],
                     ['--root', '--capture-reference', 'r']):
            code, _, said = self.main('--bin', 'target/molt', *args, reference=self.gnu)
            self.assertEqual(code, 2, args)
            self.assertIn('REFUSED', said)
            self.assertIn('reference', said, 'refused for the reference, not for something else first')

    def test_a_replay_still_runs_only_in_the_container(self):
        self.capture()
        with mock.patch.dict(os.environ, {'MOLT_IN_CONTAINER': ''}):
            code, _, said = self.replay()
        self.assertEqual(code, 2)
        self.assertIn('container', said)


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Reference),
                                unittest.defaultTestLoader.loadTestsFromTestCase(EndToEnd)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' oracle-reference')
    raise SystemExit(not result.wasSuccessful())
