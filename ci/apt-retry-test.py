#!/usr/bin/env python3
"""The package fetch is retried a bounded number of times with growing
pauses, and its final failure names itself as a fetch failure."""
import os
import pathlib
import subprocess
import tempfile
import unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]

FAKE = '''#!/bin/sh
count=$(cat "$FAKE_COUNT" 2>/dev/null || echo 0)
count=$((count + 1))
echo "$count" > "$FAKE_COUNT"
echo "fake apt-get $* (call $count)"
[ "$count" -gt "$FAKE_FAILURES" ] && exit 0
echo "E: Unable to fetch some archives" >&2
exit 100
'''


class AptRetry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        fake = self.dir / 'apt-get'
        fake.write_text(FAKE)
        fake.chmod(0o755)

    def run_retry(self, failures, attempts='5', delay='0'):
        env = dict(PATH=str(self.dir) + ':/usr/bin:/bin', FAKE_COUNT=str(self.dir / 'count'),
                   FAKE_FAILURES=str(failures), APT_RETRY_DELAY=delay)
        p = subprocess.run(['sh', str(ROOT / 'ci/apt-retry'), attempts, 'apt-get', 'update'], env=env,
                           capture_output=True, text=True)
        calls = int((self.dir / 'count').read_text()) if (self.dir / 'count').exists() else 0
        return p, calls

    def test_first_answer_is_enough(self):
        p, calls = self.run_retry(0)
        self.assertEqual((p.returncode, calls), (0, 1))

    def test_transient_failures_are_retried(self):
        p, calls = self.run_retry(2)
        self.assertEqual((p.returncode, calls), (0, 3))
        self.assertIn('attempt 2 of 5 failed', p.stderr)

    def test_pauses_grow_with_each_attempt(self):
        p, calls = self.run_retry(2, delay='1')
        self.assertEqual(p.returncode, 0)
        self.assertIn('retrying in 1 s', p.stderr)
        self.assertIn('retrying in 2 s', p.stderr)

    def test_retries_are_bounded_and_name_the_fetch(self):
        p, calls = self.run_retry(99)
        self.assertEqual((p.returncode, calls), (75, 5))
        self.assertIn('FETCH-FAILURE package mirror: apt-get update failed 5 times', p.stderr)

    def test_bad_attempt_count_is_refused(self):
        p, calls = self.run_retry(0, attempts='many')
        self.assertEqual((p.returncode, calls), (64, 0))


if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AptRetry))
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' apt-retry')
    raise SystemExit(not result.wasSuccessful())
