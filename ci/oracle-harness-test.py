#!/usr/bin/env python3
"""The byte harness itself: what reaches each program, and what it records of the
directory a case leaves behind. tools/oracle.py's run() is called directly, with
/bin/sh standing in for both programs, so this runs anywhere without GNU sed or
molt. Own code."""
import contextlib
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('oracle', ROOT / 'tools/oracle.py')
oracle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(oracle)
SH = pathlib.Path('/bin/sh')
ARGV0 = ['-c', 'printf "%s\\n" "$0"']


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.count = 0

    def run_case(self, case):
        self.count += 1
        return oracle.run(SH, case, pathlib.Path(self.tmp.name) / str(self.count))

    def entries(self, outcome):
        return {entry[0]: entry for entry in outcome[3]}

    def test_argv0_is_sed_by_default(self):
        self.assertEqual(bytes.fromhex(self.run_case({'argv': ARGV0})[0]), b'sed\n')

    def test_argv0_is_the_cases_when_it_names_one(self):
        for name in ('molt', '/bin/sed'):
            out = self.run_case({'argv0': name, 'argv': ARGV0})
            self.assertEqual(bytes.fromhex(out[0]), name.encode() + b'\n')

    def test_a_hard_link_shares_its_targets_inode(self):
        out = self.run_case({'argv': ['-c', ':'], 'tree': True,
                             'files': {'f': {'text': 'a\n'}, 'h': {'kind': 'hardlink', 'target': 'f'}}})
        f, h = self.entries(out)['f'], self.entries(out)['h']
        self.assertEqual(f[2:], h[2:], 'the same bytes, link count and inode')
        self.assertEqual(f[4], 2, 'two links')

    def test_the_tree_tells_a_kept_inode_from_a_new_one(self):
        files = {'f': {'text': 'a\n'}, 'h': {'kind': 'hardlink', 'target': 'f'}}
        kept = self.entries(self.run_case({'argv': ['-c', ':'], 'tree': True, 'files': files}))
        self.assertEqual(kept['f'][5], 'was f,h')
        renamed = self.entries(self.run_case({'argv': ['-c', 'cp f t && mv t f'], 'tree': True, 'files': files}))
        self.assertEqual(renamed['f'][5], 'new', 'a rename over the name is a new inode')
        self.assertEqual(renamed['f'][4], 1)
        self.assertEqual(renamed['h'][5], 'was f,h', 'the other name keeps the old inode')
        moved = self.entries(self.run_case({'argv': ['-c', 'mv f g'], 'tree': True, 'files': {'f': {'text': 'a\n'}}}))
        self.assertEqual(moved['g'][5], 'was f')

    def test_a_file_size_limit_cuts_writes_without_a_signal(self):
        # through cat: a shell's own printf may flush what it could not write to its stdout instead
        out = self.run_case({'fsize': 10, 'tree': True,
                             'argv': ['-c', 'printf 0123456789abcdef | cat > f; echo "rc=$?"']})
        self.assertEqual(out[2], 0, 'SIGXFSZ is ignored, so the write fails and the shell goes on')
        self.assertEqual(bytes.fromhex(out[0]), b'rc=1\n')
        self.assertEqual(self.entries(out)['f'][3], b'0123456789'.hex())

    def test_stdin_rest_is_what_the_program_left_unread(self):
        # sh's read takes one line from a pipe and no more
        out = self.run_case({'argv': ['-c', 'IFS= read -r x; printf "%s" "$x"'], 'stdin': {'text': 'a\nb\nc\n'},
                             'stdin_rest': True})
        self.assertEqual(bytes.fromhex(out[0]), b'a')
        self.assertEqual(len(out), 5, 'a fifth field: the unread bytes')
        self.assertEqual(bytes.fromhex(out[4]), b'b\nc\n')

    def test_stdin_rest_is_empty_when_the_program_reads_it_all(self):
        out = self.run_case({'argv': ['-c', 'cat >/dev/null'], 'stdin': {'text': 'a\nb\n'}, 'stdin_rest': True})
        self.assertEqual(out[4], '')

    def test_a_case_without_stdin_rest_keeps_four_fields(self):
        self.assertEqual(len(self.run_case({'argv': ['-c', 'cat'], 'stdin': {'text': 'a\n'}})), 4)

    def test_stdin_rest_refuses_more_than_a_pipe_holds(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            self.run_case({'argv': ['-c', ':'], 'stdin': {'text': 'a' * 16385}, 'stdin_rest': True})

    def test_a_case_whose_files_cannot_be_made_is_refused_not_run(self):
        # macOS refuses a file name that is not UTF-8; a file under a regular file fails on every host
        marker = pathlib.Path(self.tmp.name) / 'ran'
        with self.assertRaises(oracle.SetupRefused) as refused:
            self.run_case({'argv': ['-c', 'touch "%s"' % marker],
                           'files': {'f': {'text': 'a\n'}, 'f/g': {'text': 'b\n'}}})
        self.assertIn('f/g', str(refused.exception))
        self.assertFalse(marker.exists(), 'the program never runs')

    def test_a_non_utf8_name_reaches_the_program_as_its_bytes(self):
        # a JSON surrogate escape stands for the byte
        out = self.run_case({'argv': ['-c', 'printf "%s" "$1" | od -An -tx1 | tr -d " \\n"', 'x', '\udcff']})
        self.assertEqual(bytes.fromhex(out[0]), b'ff')

    def test_temporary_names_are_masked_in_messages_only(self):
        out = self.run_case({'argv': ['-c', 'echo "sed: couldn\'t open temporary file ./sedAb12Z9: Permission denied" >&2']})
        self.assertEqual(out[1], "sed: couldn't open temporary file ./sedXXXXXX: Permission denied\n")


class Cases(unittest.TestCase):
    def pick(self, field, directory):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                return oracle.cases_dir(field, directory), out.getvalue()
            except SystemExit as e:
                return e.code, out.getvalue()

    def test_the_gate_reads_tests_cases(self):
        self.assertEqual(self.pick(False, None)[0], ROOT / 'tests' / 'cases')

    def test_a_field_run_may_read_another_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.pick(True, tmp)[0], pathlib.Path(tmp))

    def test_the_gate_refuses_another_directory(self):
        code, out = self.pick(False, 'tests/corpus')
        self.assertEqual(code, 2)
        self.assertIn('oracle: REFUSED: --cases goes with --field: the gate reads tests/cases only', out)

    def test_a_missing_directory_is_refused(self):
        code, out = self.pick(True, 'tests/nowhere')
        self.assertEqual(code, 2)
        self.assertIn('oracle: REFUSED: no case directory tests/nowhere', out)


class Verdict(unittest.TestCase):
    GNU = ['', '', -11, None]
    MOLT = ['0a', '', 0, None]

    def test_an_exact_review_is_reviewed(self):
        review = dict(rule='r', case_sha256='c', gnu=self.GNU, molt=self.MOLT)
        self.assertEqual(oracle.verdict(review, 'c', self.GNU, self.MOLT), 'reviewed')

    def test_a_null_gnu_side_compares_molt_alone(self):
        review = dict(rule='r', case_sha256='c', gnu=None, molt=self.MOLT)
        self.assertEqual(oracle.verdict(review, 'c', ['ff', 'x', 0, None], self.MOLT), 'reviewed')

    def test_a_null_gnu_side_still_holds_molt_exactly(self):
        review = dict(rule='r', case_sha256='c', gnu=None, molt=self.MOLT)
        self.assertEqual(oracle.verdict(review, 'c', self.GNU, ['0b', '', 0, None]), 'stale-review')

    def test_a_missing_gnu_side_is_stale(self):
        review = dict(rule='r', case_sha256='c', molt=self.MOLT)
        self.assertEqual(oracle.verdict(review, 'c', self.GNU, self.MOLT), 'stale-review')

    def test_no_review_and_a_difference_differs(self):
        self.assertEqual(oracle.verdict(None, 'c', self.GNU, self.MOLT), 'differ')


class Reviews(unittest.TestCase):
    def check(self, reviews):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                return oracle.check_reviews(reviews), out.getvalue()
            except SystemExit as e:
                return e.code, out.getvalue()

    def test_a_null_gnu_side_is_allowed_under_gnu_crashes(self):
        code, _ = self.check({'c': dict(rule='gnu-crashes', case_sha256='s', gnu=None, molt=['', '', 0, None])})
        self.assertIsNone(code)

    def test_a_null_gnu_side_is_refused_under_any_other_rule(self):
        code, out = self.check({'c': dict(rule='usage-body', case_sha256='s', gnu=None, molt=['', '', 0, None])})
        self.assertEqual(code, 2)
        self.assertIn("oracle: REFUSED: the review of c leaves GNU's side uncompared under usage-body; only gnu-crashes may", out)

    def test_exact_reviews_pass_under_any_rule(self):
        code, _ = self.check({'c': dict(rule='usage-body', case_sha256='s', gnu=['', '', 1, None], molt=['', '', 0, None])})
        self.assertIsNone(code)


class Load(unittest.TestCase):
    def load(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            for name, lines in files.items():
                (pathlib.Path(tmp) / name).write_text(''.join(json.dumps(c) + '\n' for c in lines))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                try:
                    return oracle.load_cases(pathlib.Path(tmp)), out.getvalue()
                except SystemExit as e:
                    return e.code, out.getvalue()

    def test_cases_load_in_file_order(self):
        cases, _ = self.load({'b.jsonl': [{'name': 'b-1', 'argv': []}], 'a.jsonl': [{'name': 'a-1', 'argv': []}]})
        self.assertEqual([c['name'] for c in cases], ['a-1', 'b-1'])

    def test_a_name_twice_is_refused(self):
        code, out = self.load({'a.jsonl': [{'name': 'a-1', 'argv': []}], 'b.jsonl': [{'name': 'a-1', 'argv': []}]})
        self.assertEqual(code, 2)
        self.assertIn('oracle: REFUSED: two cases share the name a-1', out)

    def test_names_that_differ_only_in_case_are_refused(self):
        # each case's scratch directory and diff file is named by the case; macOS folds case
        code, out = self.load({'a.jsonl': [{'name': 'word-b', 'argv': []}, {'name': 'word-B', 'argv': []}]})
        self.assertEqual(code, 2)
        self.assertIn('oracle: REFUSED: two cases share the name word-b, ignoring case', out)


class Evidence(unittest.TestCase):
    """CI's Linux job uploads the harness's summary and diffs, not the scratch tree each
    case leaves under target/oracle/work: a case may leave a file no one can read there
    (inplace-unreadable's, mode 0), and one unreadable file fails the whole upload."""
    def upload_paths(self):
        text = (ROOT / '.github/workflows/ci.yml').read_text()
        linux = text.split('\n  linux:\n', 1)[1].split('\n  macos:\n', 1)[0]
        block = linux[linux.index('uses: actions/upload-artifact@v4'):].split('path: |\n', 1)[1]
        paths = []
        for line in block.splitlines():
            if not line.startswith(' ' * 12):
                break
            paths.append(line.strip())
        return paths

    def test_the_upload_names_the_summary_and_the_diffs(self):
        paths = self.upload_paths()
        self.assertIn('target/oracle/summary.json', paths)
        self.assertIn('target/oracle/diffs', paths)

    def test_the_upload_leaves_out_the_cases_scratch_trees(self):
        work = 'target/oracle/work'
        for path in self.upload_paths():
            path = path.rstrip('/')
            self.assertFalse(path == work or work.startswith(path + '/') or path.startswith(work + '/'),
                             'the upload takes in %s through %s' % (work, path))


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Run),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Load),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Cases),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Verdict),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Reviews),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Evidence)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' oracle-harness')
    raise SystemExit(not result.wasSuccessful())
