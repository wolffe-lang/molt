#!/usr/bin/env python3
"""The oracle image comes from the cache when it can, and is built and saved
when it cannot: its inputs first (ci/oracle-inputs, every .deb by the lock's
digest), then the build, with no network. An inputs fetch that fails is a
fetch failure (status 75) and no build starts; a build that fails is never
called a fetch failure, since it fetches nothing. The CI image step outlasts
the inputs' fetch budget and the build.
Adapted from scent bc3be25a ci/oracle-image-test.py (itself from howl bb2aa6d)."""
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]

FAKE = '''#!/bin/sh
echo "$(basename "$0") $*" >> "$FAKE_LOG"
case "$1" in
  load) [ "$FAKE_MODE" = badload ] && { echo 'open: invalid tar header' >&2; exit 1; }; exit 0 ;;
  image) exit 0 ;;
  save) shift; [ "$1" = -o ] && echo image > "$2"; exit 0 ;;
  build)
    case "$FAKE_MODE" in
      fetch) echo '#9 E: Failed to fetch https://snapshot.ubuntu.com/x.deb 503 Service Unavailable'
             echo '#9 FETCH-FAILURE package mirror: apt-get install failed 5 times' ; exit 1 ;;
      broken) echo '#4 ERROR: failed to solve: dockerfile parse error' ; exit 1 ;;
      *) echo '#10 DONE' ; exit 0 ;;
    esac ;;
esac
exit 2
'''


DEB = 'x_1.0-1_amd64.deb'
DEB_BYTES = b'a stand-in package\n'
# A source no row may reach: every fetch here is the cache or refused at once.
NOWHERE = 'http://127.0.0.1:9/'


class OracleImage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        (self.dir / 'bin').mkdir()
        for engine in ('docker', 'podman'):
            fake = self.dir / 'bin' / engine
            fake.write_text(FAKE)
            fake.chmod(0o755)
        self.cache = self.dir / 'cache'
        self.log = self.dir / 'calls'
        # A scratch checkout: the builder and the fetcher as they are here, one locked input already in place.
        self.root = self.dir / 'root'
        (self.root / 'ci/inputs/debs').mkdir(parents=True)
        for name in ('oracle-image', 'oracle-inputs'):
            if (ROOT / 'ci' / name).is_file():
                shutil.copy2(ROOT / 'ci' / name, self.root / 'ci' / name)
        (self.root / 'ci/oracle.Containerfile').write_text(
            'FROM docker.io/library/ubuntu:24.04@sha256:' + '0' * 64 + '\nCOPY inputs/debs/ /pins/debs/\nRUN true\n')
        (self.root / 'ci/oracle-inputs.lock').write_text('oracle %subuntu/20261024T000000Z/pool/main/x/x/%s %s %d SHA512:%s\n' % (
            NOWHERE, DEB, DEB, len(DEB_BYTES), hashlib.sha512(DEB_BYTES).hexdigest()))
        (self.root / 'ci/inputs/debs' / DEB).write_bytes(DEB_BYTES)

    def run_image(self, mode='ok', engine=None):
        env = dict(PATH=str(self.dir / 'bin') + ':/usr/bin:/bin', FAKE_LOG=str(self.log), FAKE_MODE=mode,
                   ORACLE_INPUTS_LIBRARIAN=NOWHERE, ORACLE_INPUTS_ARCHIVE=NOWHERE, ORACLE_INPUTS_PAUSE='0',
                   ORACLE_INPUTS_BUDGET='30', ORACLE_INPUTS_FILE_SECONDS='2')
        if engine:
            env['MOLT_ENGINE'] = engine
        p = subprocess.run(['python3', '-I', str(self.root / 'ci/oracle-image'), '--cache', str(self.cache)],
                           cwd=self.root, env=env, capture_output=True, text=True)
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        calls = [line.split()[1] for line in lines]
        return p, calls, lines

    def test_cached_image_is_loaded_not_built(self):
        self.cache.mkdir()
        (self.cache / 'oracle-image.tar').write_text('image')
        p, calls, _ = self.run_image()
        self.assertEqual(p.returncode, 0)
        self.assertIn('load', calls)
        self.assertNotIn('build', calls)
        self.assertNotIn('FETCH OK', p.stdout, 'a restored image fetches nothing')

    def test_missing_cache_fetches_then_builds_offline_and_saves(self):
        p, calls, lines = self.run_image()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([c for c in calls if c in ('build', 'save')], ['build', 'save'])
        self.assertTrue((self.cache / 'oracle-image.tar').is_file())
        self.assertIn('FETCH OK', p.stdout, 'the inputs are fetched before the build')
        build = next(l for l in lines if l.split()[1] == 'build')
        self.assertIn('--network=none', build, 'the build has no network')
        self.assertIn('-t localhost/molt-oracle', build)
        self.assertIn('-f ci/oracle.Containerfile ci', build)

    def test_inputs_fetch_failure_ends_before_a_build(self):
        (self.root / 'ci/inputs/debs' / DEB).unlink()
        p, calls, _ = self.run_image()
        self.assertEqual(p.returncode, 75, p.stdout + p.stderr)
        self.assertIn('FETCH-FAILURE oracle-inputs: ' + DEB, p.stdout)
        self.assertIn('::error title=Oracle input fetch failure::', p.stdout)
        self.assertNotIn('build', calls, 'no build starts')
        self.assertFalse((self.cache / 'oracle-image.tar').exists())

    def test_a_build_is_never_called_a_fetch_failure(self):
        for mode in ('broken', 'fetch'):
            p, calls, _ = self.run_image(mode)
            self.assertEqual(p.returncode, 1, mode)
            self.assertIn('FAIL oracle-image', p.stdout, mode)
            self.assertNotIn('FETCH-FAILURE oracle image', p.stdout, mode)

    def test_unreadable_cache_falls_back_to_a_build(self):
        self.cache.mkdir()
        (self.cache / 'oracle-image.tar').write_text('torn')
        p, calls, _ = self.run_image('badload')
        self.assertEqual(p.returncode, 0)
        self.assertEqual([c for c in calls if c in ('load', 'build', 'save')], ['load', 'build', 'save'])

    def test_the_engine_is_molts(self):
        p, calls, lines = self.run_image(engine='podman')
        self.assertEqual(p.returncode, 0)
        self.assertTrue(lines and all(l.startswith('podman ') for l in lines), lines)


# The inputs' whole-set bound (ci/oracle-inputs --budget, and ORACLE_INPUTS_BUDGET's default).
FETCH_BUDGET = 1800
# Time the image step needs beyond the fetch: the base image, the local install, the layer export and the
# cache save.
BUILD_ALLOWANCE = 750
# Time the linux job needs after the image step, with margin: 41.5 minutes in
# nightly 46334055749 (staging to the last upload), whose image step alone took 17.
REST_ALLOWANCE_MINUTES = 60


def minutes(lines, start, stop):
    for line in lines[start:stop]:
        if line.strip().startswith('timeout-minutes:'):
            return int(line.split(':', 1)[1])
    return None


class FetchBudget(unittest.TestCase):
    def test_step_budget_covers_the_fetch(self):
        fetcher = (ROOT / 'ci/oracle-inputs').read_text()
        self.assertIn("os.environ.get('ORACLE_INPUTS_BUDGET', '%d')" % FETCH_BUDGET, fetcher, 'the fetch budget is the one counted here')
        lines = (ROOT / '.github/workflows/ci.yml').read_text().splitlines()
        run = next(i for i, l in enumerate(lines) if 'python3 -I ci/oracle-image --cache' in l)
        start = max(i for i in range(run) if lines[i].startswith('      - '))
        step = minutes(lines, start, run + 1)
        self.assertIsNotNone(step, 'the image step has its own timeout-minutes')
        self.assertGreaterEqual(step * 60, FETCH_BUDGET + BUILD_ALLOWANCE,
                                'the image step outlasts the fetch budget, so a fetch ends by its own failure')
        job = next(i for i, l in enumerate(lines) if l == '  linux:')
        steps = next(i for i in range(job, len(lines)) if lines[i] == '    steps:')
        self.assertGreaterEqual(minutes(lines, job, steps), step + REST_ALLOWANCE_MINUTES)

    def test_image_is_cached_by_its_recipe(self):
        text = (ROOT / '.github/workflows/ci.yml').read_text()
        linux = text.split('\n  linux:\n', 1)[1].split('\n  macos:\n', 1)[0]
        self.assertNotIn('docker build', linux, 'the image is made by ci/oracle-image, never built bare')
        restore = linux.index('uses: actions/cache/restore@v4')
        make = linux.index('python3 -I ci/oracle-image --cache')
        save = linux.index('uses: actions/cache/save@v4')
        stage = linux.index('tools/fetch-toolchain && tools/fetch-oracle')
        self.assertLess(restore, make)
        self.assertLess(make, save)
        self.assertLess(save, stage, 'the restored or built image is verified by the staging step after it')
        key = re.search(r"key: molt-oracle-image-\$\{\{ hashFiles\(([^)]*)\) \}\}", linux)
        self.assertIsNotNone(key, 'the image cache key hashes its recipe')
        for part in ("'ci/oracle.Containerfile'", "'ci/oracle-inputs.lock'", "'ci/oracle-image'"):
            self.assertIn(part, key.group(1))
        self.assertIn("if: ${{ steps.image-cache.outputs.cache-hit != 'true' }}", linux[make:save + 60])


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(OracleImage), unittest.defaultTestLoader.loadTestsFromTestCase(FetchBudget)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' oracle-image')
    raise SystemExit(not result.wasSuccessful())
