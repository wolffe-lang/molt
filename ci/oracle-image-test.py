#!/usr/bin/env python3
"""The oracle image comes from the cache when it can, is built and saved
when it cannot, and a package-mirror failure during the build is reported
as a fetch failure (status 75), never as a gate verdict. Every package
fetch in the image recipe is bounded and retried, and the CI image step
outlasts the recipe's whole fetch ladder.
Adapted from scent bc3be25a ci/oracle-image-test.py (itself from howl bb2aa6d)."""
import os
import pathlib
import re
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

    def run_image(self, mode='ok', engine=None):
        env = dict(PATH=str(self.dir / 'bin') + ':/usr/bin:/bin', FAKE_LOG=str(self.log), FAKE_MODE=mode)
        if engine:
            env['MOLT_ENGINE'] = engine
        p = subprocess.run(['python3', '-I', str(ROOT / 'ci/oracle-image'), '--cache', str(self.cache)],
                           cwd=ROOT, env=env, capture_output=True, text=True)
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

    def test_missing_cache_builds_and_saves(self):
        p, calls, lines = self.run_image()
        self.assertEqual(p.returncode, 0)
        self.assertEqual([c for c in calls if c in ('build', 'save')], ['build', 'save'])
        self.assertTrue((self.cache / 'oracle-image.tar').is_file())
        build = next(l for l in lines if l.split()[1] == 'build')
        self.assertIn('-t localhost/molt-oracle', build)
        self.assertIn('-f ci/oracle.Containerfile ci', build)

    def test_mirror_failure_is_a_fetch_failure(self):
        p, calls, _ = self.run_image('fetch')
        self.assertEqual(p.returncode, 75)
        self.assertIn('FETCH-FAILURE oracle image', p.stdout)
        self.assertIn('::error title=Package mirror fetch failure::', p.stdout)
        self.assertIn('not a gate verdict', p.stdout)
        self.assertNotIn('save', calls)
        self.assertFalse((self.cache / 'oracle-image.tar').exists())

    def test_other_build_failure_is_not_called_a_fetch(self):
        p, calls, _ = self.run_image('broken')
        self.assertEqual(p.returncode, 1)
        self.assertIn('FAIL oracle-image', p.stdout)
        self.assertNotIn('FETCH-FAILURE oracle image', p.stdout)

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


# Time the image step needs beyond the fetch ladder: the base image, the local
# install from already fetched archives, the layer export and the cache save.
BUILD_ALLOWANCE = 750
# Time the linux job needs after the image step, with margin: 41.5 minutes in
# nightly 46334055749 (staging to the last upload), whose image step alone took 17.
REST_ALLOWANCE_MINUTES = 60
WRAPPED = r'apt-retry (\d+) timeout --kill-after=(\d+) (\d+) apt-get'


def code(text):
    """The recipe's lines that run, without its comments."""
    return '\n'.join(l for l in text.splitlines() if not l.lstrip().startswith('#'))


def ladder(text, delay):
    """Seconds a recipe's fetch ladder can take before it gives up, and its bounded fetches."""
    wrapped = re.findall(WRAPPED, text)
    total = 0
    for attempts, kill, limit in wrapped:
        n = int(attempts)
        total += n * (int(limit) + int(kill)) + delay * n * (n - 1) // 2
    return total, wrapped


def retry_delay():
    return int(re.search(r'delay=\$\{APT_RETRY_DELAY:-(\d+)\}', (ROOT / 'ci/apt-retry').read_text()).group(1))


def minutes(lines, start, stop):
    for line in lines[start:stop]:
        if line.strip().startswith('timeout-minutes:'):
            return int(line.split(':', 1)[1])
    return None


class FetchBudget(unittest.TestCase):
    def assert_bounded(self, path, fetches):
        text = code((ROOT / path).read_text())
        total, wrapped = ladder(text, retry_delay())
        self.assertEqual(len(wrapped), fetches, path + ': the index update and the package fetch are each bounded')
        self.assertEqual(text.count('apt-get') - len(wrapped), 1, path + ': only the offline install runs unbounded')
        self.assertIn('install --no-download', text, path)
        self.assertIn('install --download-only', text, path)
        return total

    def test_every_oracle_image_fetch_is_bounded(self):
        self.assert_bounded('ci/oracle.Containerfile', 2)

    def test_step_budget_covers_the_ladder(self):
        total = self.assert_bounded('ci/oracle.Containerfile', 2)
        lines = (ROOT / '.github/workflows/ci.yml').read_text().splitlines()
        run = next(i for i, l in enumerate(lines) if 'python3 -I ci/oracle-image --cache' in l)
        start = max(i for i in range(run) if lines[i].startswith('      - '))
        step = minutes(lines, start, run + 1)
        self.assertIsNotNone(step, 'the image step has its own timeout-minutes')
        self.assertGreaterEqual(step * 60, total + BUILD_ALLOWANCE,
                                'the image step outlasts the ladder, so the ladder ends by its fetch failure')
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
        for part in ("'ci/oracle.Containerfile'", "'ci/bootstrap/*'", "'ci/apt-retry'"):
            self.assertIn(part, key.group(1))
        self.assertIn("if: ${{ steps.image-cache.outputs.cache-hit != 'true' }}", linux[make:save + 60])


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(OracleImage), unittest.defaultTestLoader.loadTestsFromTestCase(FetchBudget)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' oracle-image')
    raise SystemExit(not result.wasSuccessful())
