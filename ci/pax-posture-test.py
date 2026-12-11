#!/usr/bin/env python3
"""tools/pax-posture and its half inside the container, tools/pax-posture-inner. The outer script
is run against a stand-in engine that records what it was asked to run: only the files the replay
needs are mounted, never the checkout whole, so .oracle/ is not in the container. The inner script
is run for real in a sandbox, its container paths given by POSTURE_* variables: with no network
beside lo, its locale data and its own sed removed, a copy made with no .oracle/, and the real
tools/oracle.py replaying a reference written here, with an sh script standing in for molt. Own
code."""
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('oracle', ROOT / 'tools/oracle.py')
oracle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(oracle)
ENGINE = '''#!/bin/sh
printf '%s\\n' "$@" > "$(dirname "$0")/asked-$1"
case "$1" in
  image) [ -e "$(dirname "$0")/no-image" ] && exit 125; exit 0 ;;
  run) exit "$(cat "$(dirname "$0")/run-exit" 2>/dev/null || echo 0)" ;;
esac
exit 125
'''
MOLT = '#!/bin/sh\nprintf "%s\\n" "$@"\n'
OTHER = '#!/bin/sh\nprintf "x%s\\n" "$@"\n'
CASES = [{'name': 'one', 'argv': ['p']}, {'name': 'two', 'argv': ['-n', 'p'], 'stdin': {'text': 'a\n'}}]
PIN = '[oracle]\nversion_line = "sed (GNU sed) 4.10"\nbinary_sha256 = "312dc600"\n'


class Outer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name) / 'molt'
        (self.root / 'tools').mkdir(parents=True)
        for name in ('pax-posture', 'pax-posture-inner'):
            shutil.copy2(ROOT / 'tools' / name, self.root / 'tools' / name)
        self.bin = pathlib.Path(self.tmp.name) / 'engine'
        self.bin.mkdir()
        (self.bin / 'podman').write_text(ENGINE)
        (self.bin / 'podman').chmod(0o755)

    def give(self, *names):
        for name in ('tests/divergences.json', 'molt-oracle.toml') + names:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'x')

    def posture(self, *args, **env):
        e = {k: v for k, v in os.environ.items() if k != 'MOLT_CONTAINER_ARGS'}
        e.update(MOLT_ENGINE=str(self.bin / 'podman'), **env)
        r = subprocess.run([str(self.root / 'tools' / 'pax-posture'), *args], capture_output=True, text=True, env=e)
        return r.returncode, r.stdout + r.stderr

    def asked(self, what):
        path = self.bin / ('asked-' + what)
        return path.read_text().splitlines() if path.exists() else None

    def test_no_static_molt_is_refused_before_the_engine(self):
        self.give('target/pax-reference.json.gz')
        code, said = self.posture()
        self.assertEqual(code, 2, said)
        self.assertIn('no static molt at target/mkmolt/molt', said)
        self.assertIsNone(self.asked('run'))

    def test_no_reference_is_refused_before_the_engine(self):
        self.give('target/mkmolt/molt')
        code, said = self.posture()
        self.assertEqual(code, 2, said)
        self.assertIn('--capture-reference', said)
        self.assertIsNone(self.asked('run'))

    def test_a_network_in_the_extra_arguments_is_refused(self):
        self.give('target/mkmolt/molt', 'target/pax-reference.json.gz')
        code, said = self.posture(MOLT_CONTAINER_ARGS='--memory 8g --network=host')
        self.assertEqual(code, 2, said)
        self.assertIn('network', said)
        self.assertIsNone(self.asked('run'))

    def test_no_image_is_not_run(self):
        self.give('target/mkmolt/molt', 'target/pax-reference.json.gz')
        (self.bin / 'no-image').write_text('')
        code, said = self.posture()
        self.assertEqual(code, 75, said)
        self.assertIsNone(self.asked('run'))

    def test_the_run_has_no_network_starts_as_root_and_runs_the_inner_half(self):
        self.give('target/mkmolt/molt', 'target/pax-reference.json.gz')
        code, said = self.posture()
        self.assertEqual(code, 0, said)
        run = self.asked('run')
        self.assertIn('--network=none', run)
        self.assertEqual(run[run.index('--user') + 1], '0:0')
        mounts = [run[i + 1] for i, a in enumerate(run) if a == '-v']
        self.assertEqual(sorted(mounts), sorted([
            '%s/tools:/checkout/tools:ro,Z' % self.root, '%s/tests:/checkout/tests:ro,Z' % self.root,
            '%s/molt-oracle.toml:/checkout/molt-oracle.toml:ro,Z' % self.root,
            '%s/target/mkmolt/molt:/checkout/target/mkmolt/molt:ro,Z' % self.root,
            '%s/target/pax-reference.json.gz:/checkout/target/pax-reference.json.gz:ro,Z' % self.root,
            '%s/target/pax-posture:/checkout/target/pax-posture:Z' % self.root]))
        self.assertTrue((self.root / 'target' / 'pax-posture').is_dir(), 'the output directory, made by the caller')
        self.assertIn('BIN=target/mkmolt/molt', run)
        self.assertIn('REF=target/pax-reference.json.gz', run)
        self.assertEqual(run[-3:], ['localhost/molt-oracle', 'bash', '/checkout/tools/pax-posture-inner'])
        self.assertFalse(any('.oracle' in a for a in run), 'nothing of .oracle/ is handed in')

    def test_an_earlier_output_is_cleared_first(self):
        self.give('target/mkmolt/molt', 'target/pax-reference.json.gz', 'target/pax-posture/diffs/old.json')
        self.assertEqual(self.posture()[0], 0)
        self.assertEqual(list((self.root / 'target' / 'pax-posture').iterdir()), [])

    def test_the_replays_exit_is_the_postures(self):
        self.give('target/mkmolt/molt', 'target/pax-reference.json.gz')
        (self.bin / 'run-exit').write_text('1\n')
        self.assertEqual(self.posture()[0], 1)


class Inner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = pathlib.Path(self.tmp.name)
        self.checkout, self.work = base / 'checkout', base / 'container' / 'work' / 'molt'
        self.locale, self.net = base / 'container' / 'usr-lib-locale', base / 'container' / 'net'
        (self.checkout / 'tools').mkdir(parents=True)
        for name in ('oracle.py', 'pax-posture-inner'):
            shutil.copy2(ROOT / 'tools' / name, self.checkout / 'tools' / name)
        (self.checkout / 'tests' / 'cases').mkdir(parents=True)
        (self.checkout / 'tests' / 'cases' / 'a.jsonl').write_text(''.join(json.dumps(c) + '\n' for c in CASES))
        (self.checkout / 'tests' / 'divergences.json').write_text('{}\n')
        (self.checkout / 'molt-oracle.toml').write_text(PIN)
        (self.checkout / 'target' / 'pax-posture').mkdir(parents=True)
        self.sed = base / 'container' / 'usr-bin-sed'
        self.molt(MOLT)
        captured = {}
        for c in CASES:
            # The stand-in prints its arguments, as GNU's outcome here: one line each.
            out = ''.join(a + '\n' for a in c['argv'])
            captured[c['name']] = {'case_sha256': oracle.case_digest(c), 'gnu': [out.encode().hex(), '', 0, None]}
        clean = {'agree': 2, 'reviewed': 0, 'differ': 0, 'stale-review': 0, 'setup-refused': 0}
        oracle.write_reference(self.checkout / 'target' / 'pax-reference.json.gz',
                               {'version_line': 'sed (GNU sed) 4.10', 'binary_sha256': '312dc600'}, captured, clean)
        self.locale.mkdir(parents=True)
        (self.locale / 'locale-archive').write_text('data')
        self.net.mkdir()
        (self.net / 'lo').write_text('')
        self.sed.write_text('the image\'s own GNU sed')

    def molt(self, text):
        path = self.checkout / 'target' / 'mkmolt' / 'molt'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)

    def inner(self, user=None):
        user = user or '%d:%d' % (os.getuid(), os.getgid())
        env = dict(os.environ, BIN='target/mkmolt/molt', REF='target/pax-reference.json.gz',
                   POSTURE_LOCALE=str(self.locale), POSTURE_WORK=str(self.work), POSTURE_CHECKOUT=str(self.checkout),
                   POSTURE_NET=str(self.net), POSTURE_USER=user, POSTURE_DROP='env', POSTURE_SED=str(self.sed))
        r = subprocess.run(['bash', str(self.checkout / 'tools' / 'pax-posture-inner')], capture_output=True, text=True,
                           env=env)
        return r.returncode, r.stdout + r.stderr

    def test_the_replay_runs_with_no_locale_data_and_no_gnu(self):
        code, said = self.inner()
        self.assertEqual(code, 0, said)
        self.assertIn('PAX posture: no network (lo only); no locale data', said)
        self.assertIn('REPLAY', said)
        self.assertIn('2 cases: 2 agree, 0 reviewed, 0 differ', said)
        self.assertFalse(self.locale.exists(), 'the locale data is gone')
        self.assertFalse(self.sed.exists(), "the image's own sed is gone")
        self.assertIn('no sed (', said)
        self.assertFalse((self.work / '.oracle').exists(), 'no .oracle/ in the copy')
        summary = json.loads((self.checkout / 'target' / 'pax-posture' / 'summary.json').read_text())
        self.assertEqual((summary['agree'], summary['differ']), (2, 0))

    def test_a_molt_that_answers_otherwise_fails_and_its_diffs_come_back(self):
        self.molt(OTHER)
        code, said = self.inner()
        self.assertEqual(code, 1, said)
        self.assertTrue((self.checkout / 'target' / 'pax-posture' / 'diffs' / 'one.json').is_file())

    def test_an_interface_beside_lo_is_refused_before_anything_runs(self):
        (self.net / 'eth0').write_text('')
        code, said = self.inner()
        self.assertEqual(code, 2, said)
        self.assertIn('an interface beside lo', said)
        self.assertTrue(self.locale.exists(), 'nothing done')
        self.assertFalse(self.work.exists())

    def test_a_gnu_sed_in_the_checkout_is_refused(self):
        (self.checkout / '.oracle').mkdir()
        (self.checkout / '.oracle' / 'sed').write_text('GNU sed')
        code, said = self.inner()
        self.assertEqual(code, 2, said)
        self.assertIn('.oracle', said)
        self.assertFalse(self.work.exists(), 'nothing copied')

    def test_the_replay_never_runs_as_root(self):
        code, said = self.inner(user='0:0')
        self.assertEqual(code, 2, said)
        self.assertIn('not as root', said)

    def test_a_stale_reference_is_refused_by_the_replay(self):
        cases = CASES[:1] + [{'name': 'two', 'argv': ['-n', '$p'], 'stdin': {'text': 'a\n'}}]
        (self.checkout / 'tests' / 'cases' / 'a.jsonl').write_text(''.join(json.dumps(c) + '\n' for c in cases))
        code, said = self.inner()
        self.assertEqual(code, 2, said)
        self.assertIn('two changed since', said)


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Outer),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Inner)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' pax-posture')
    raise SystemExit(not result.wasSuccessful())
