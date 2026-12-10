#!/usr/bin/env python3
"""The staged oracle is the pinned binary. `tools/fetch-oracle.py --verify`
refuses an empty pin, a missing .oracle/sed and a binary whose digest is not
the pin's, before it runs anything; CI runs it after both byte comparisons,
whatever came before them, and the local gate runs it after its own. Nothing
here fetches or builds: the copy under test sees a pin with no URL. Own code."""
import hashlib
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
FAKE = b'#!/bin/sh\necho "sed (GNU sed) 4.10"\n'
VERIFY = 'tools/in-container python3 -I tools/fetch-oracle.py --verify'


class Verify(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        (self.root / 'tools').mkdir()
        shutil.copy2(ROOT / 'tools/fetch-oracle.py', self.root / 'tools')

    def verify(self, binary_sha256, staged=None):
        text = (ROOT / 'molt-oracle.toml').read_text()
        text = re.sub(r'(?m)^binary_sha256 = ".*"$', 'binary_sha256 = "%s"' % binary_sha256, text)
        text = re.sub(r'(?m)^(urls|sig_urls|keyring_urls) = .*$', r'\1 = []', text)
        (self.root / 'molt-oracle.toml').write_text(text)
        if staged is not None:
            (self.root / '.oracle').mkdir()
            (self.root / '.oracle/sed').write_bytes(staged)
            (self.root / '.oracle/sed').chmod(0o755)
        p = subprocess.run(['python3', '-I', str(self.root / 'tools/fetch-oracle.py'), '--verify'],
                           cwd=self.root, capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout + p.stderr

    def test_an_empty_pin_is_refused(self):
        code, out = self.verify('', staged=FAKE)
        self.assertNotEqual(code, 0)
        self.assertIn('fetch-oracle: REFUSED: binary_sha256 is empty: the oracle is not pinned', out)

    def test_a_missing_oracle_is_refused(self):
        code, out = self.verify('0' * 64)
        self.assertNotEqual(code, 0)
        self.assertIn('fetch-oracle: REFUSED: no oracle at .oracle/sed', out)

    def test_another_binary_is_refused_by_its_digest(self):
        code, out = self.verify('0' * 64, staged=FAKE)
        self.assertNotEqual(code, 0)
        self.assertIn('fetch-oracle: REFUSED: .oracle/sed is not the pinned binary: sha256 %s'
                      % hashlib.sha256(FAKE).hexdigest(), out)


class Wiring(unittest.TestCase):
    def job(self, name, following):
        text = (ROOT / '.github/workflows/ci.yml').read_text()
        return text.split('\n  %s:\n' % name, 1)[1].split('\n  %s:\n' % following, 1)[0]

    def test_ci_verifies_the_oracle_after_both_comparisons(self):
        linux = self.job('linux', 'macos')
        self.assertIn('run: ' + VERIFY, linux)
        verify = linux.index('run: ' + VERIFY)
        self.assertLess(linux.index('tools/oracle --bin target/native/molt'), verify)
        self.assertLess(linux.index('tools/oracle --bin target/release/molt'), verify)
        self.assertLess(verify, linux.index('uses: actions/upload-artifact@v4'),
                        'the identity it proves is uploaded after it')
        block = linux[linux.rindex('\n      - ', 0, verify):verify]
        self.assertIn("if: ${{ !cancelled() && steps.image.outcome == 'success' }}", block,
                      'it runs whatever came before it, once the image it runs in was made')

    def test_the_planner_test_job_runs_this_file(self):
        self.assertIn('run: python3 -I ci/oracle-pin-test.py', self.job('plan-test', 'linux'))

    def test_the_local_gate_runs_both(self):
        lines = (ROOT / 'tools/gate').read_text().splitlines()
        self.assertIn('python3 -I ci/oracle-pin-test.py', lines)
        self.assertIn('python3 -I tools/fetch-oracle.py --verify', lines)
        self.assertLess(lines.index('tools/oracle --bin target/release/molt'),
                        lines.index('python3 -I tools/fetch-oracle.py --verify'))


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Verify),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Wiring)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' oracle-pin')
    raise SystemExit(not result.wasSuccessful())
