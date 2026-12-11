#!/usr/bin/env python3
"""The byte harness itself: what reaches each program, and what it records of the
directory a case leaves behind. tools/oracle.py's run() is called directly, with
/bin/sh standing in for both programs, so this runs anywhere without GNU sed or
molt. Own code."""
import contextlib
import importlib.util
import io
import json
import os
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

    def test_a_repeat_gives_the_text_that_many_times(self):
        out = self.run_case({'argv': ['-c', 'wc -c < f; head -c 6 f'], 'files': {'f': {'text': 'ab', 'repeat': 5000}},
                             'stdin': {'text': 'x', 'repeat': 3}})
        self.assertEqual(bytes.fromhex(out[0]).split(), [b'10000', b'ababab'])

    def test_a_failed_rename_masks_the_temporary_name(self):
        out = self.run_case({'argv': ['-c', 'echo "sed: cannot rename ./sedAb12Z9 to f: Operation not permitted" >&2; '
                                            'echo "sed: cannot rename d/sedAb12Z9: Operation not permitted" >&2']})
        self.assertEqual(out[1], 'sed: cannot rename ./sedXXXXXX to f: Operation not permitted\n'
                                 'sed: cannot rename d/sedXXXXXX: Operation not permitted\n')

    def test_a_plain_tree_names_no_owner(self):
        out = self.run_case({'argv': ['-c', ':'], 'tree': True, 'files': {'f': {'text': 'a\n'}}})
        self.assertEqual(len(self.entries(out)['f']), 6)


class RootLeg(unittest.TestCase):
    """The root leg's case fields. What a non-root user may do here (give a file its own owner) runs
    anywhere; what needs root runs only as root, as the root leg itself does."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.count = 0

    def run_case(self, case):
        self.count += 1
        return oracle.run(SH, case, pathlib.Path(self.tmp.name) / str(self.count), owners=True)

    def entries(self, outcome):
        return {entry[0]: entry for entry in outcome[3]}

    def refusal(self, call, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                call(*args)
            except SystemExit as e:
                return e.code, out.getvalue()
        return None, out.getvalue()

    def test_the_tree_names_each_entrys_owner(self):
        me = [os.getuid(), os.getgid()]
        out = self.run_case({'argv': ['-c', ':'], 'tree': True,
                             'files': {'f': {'text': 'a\n', 'owner': me, 'mode': 0o640}}, 'dir': {'owner': me, 'mode': 0o750}})
        f = self.entries(out)['f']
        self.assertEqual(f[-1], '%d:%d' % tuple(me))
        self.assertEqual(f[1], '0o640')

    def test_the_case_directory_takes_its_mode(self):
        me = [os.getuid(), os.getgid()]
        out = self.run_case({'argv': ['-c', 'stat -c %a . 2>/dev/null || stat -f %Lp .'], 'tree': True,
                             'dir': {'owner': me, 'mode': 0o750}})
        self.assertEqual(bytes.fromhex(out[0]), b'750\n')

    def test_a_plain_case_may_not_ask_for_owners_or_a_user(self):
        for case in ({'name': 'x', 'argv': [], 'run_as': [1000, 1000]},
                     {'name': 'x', 'argv': [], 'dir': {'owner': [0, 0], 'mode': 0o755}},
                     {'name': 'x', 'argv': [], 'files': {'f': {'text': '', 'owner': [0, 0]}}}):
            code, out = self.refusal(oracle.check_leg, [case], False)
            self.assertEqual(code, 2)
            self.assertIn('oracle: REFUSED: x asks for an owner or a user: it belongs in tests/root', out)

    def test_a_root_case_may_ask_for_them(self):
        code, _ = self.refusal(oracle.check_leg, [{'name': 'x', 'argv': [], 'run_as': [1000, 1000]}], True)
        self.assertIsNone(code)

    @unittest.skipIf(os.geteuid() == 0, 'runs as a user')
    def test_the_root_leg_refuses_a_user(self):
        code, out = self.refusal(oracle.root_ready)
        self.assertEqual(code, 2)
        self.assertIn('oracle: REFUSED: the root leg runs as root (tools/in-container --root)', out)

    @unittest.skipUnless(os.geteuid() == 0, 'needs root')
    def test_run_as_runs_the_program_as_that_user_with_no_other_group(self):
        out = self.run_case({'argv': ['-c', 'id -u; id -G'], 'run_as': [1000, 1000], 'dir': {'owner': [1000, 1000], 'mode': 0o755}})
        self.assertEqual(bytes.fromhex(out[0]), b'1000\n1000\n')

    @unittest.skipUnless(os.geteuid() == 0, 'needs root')
    def test_an_owner_change_keeps_the_stated_mode(self):
        # an owner change clears set-user-ID; the harness sets the mode after the owner
        out = self.run_case({'argv': ['-c', ':'], 'tree': True,
                             'files': {'f': {'text': 'a\n', 'owner': [1000, 2000], 'mode': 0o4755}}})
        f = self.entries(out)['f']
        self.assertEqual((f[1], f[-1]), ('0o4755', '1000:2000'))

    @unittest.skipUnless(os.geteuid() == 0, 'needs root')
    def test_a_symbolic_links_owner_is_its_own(self):
        out = self.run_case({'argv': ['-c', ':'], 'tree': True,
                             'files': {'t': {'text': 'a\n'}, 'l': {'kind': 'symlink', 'target': 't', 'owner': [1000, 1000]}}})
        self.assertEqual(self.entries(out)['l'][-1], '1000:1000')
        self.assertEqual(self.entries(out)['t'][-1], '0:0')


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
    def load(self, *directories):
        with contextlib.ExitStack() as stack:
            paths = []
            for files in directories:
                tmp = pathlib.Path(stack.enter_context(tempfile.TemporaryDirectory()))
                for name, lines in files.items():
                    (tmp / name).write_text(''.join(json.dumps(c) + '\n' for c in lines))
                paths.append(tmp)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                try:
                    return oracle.load_cases(*paths), out.getvalue()
                except SystemExit as e:
                    return e.code, out.getvalue()

    def test_cases_load_in_file_order(self):
        cases, _ = self.load({'b.jsonl': [{'name': 'b-1', 'argv': []}], 'a.jsonl': [{'name': 'a-1', 'argv': []}]})
        self.assertEqual([c['name'] for c in cases], ['a-1', 'b-1'])

    def test_a_name_twice_is_refused(self):
        code, out = self.load({'a.jsonl': [{'name': 'a-1', 'argv': []}], 'b.jsonl': [{'name': 'a-1', 'argv': []}]})
        self.assertEqual(code, 2)
        self.assertIn('oracle: REFUSED: two cases share the name a-1', out)

    def test_a_name_in_both_directories_is_refused(self):
        code, out = self.load({'a.jsonl': [{'name': 'owner-a', 'argv': []}]}, {'b.jsonl': [{'name': 'owner-a', 'argv': []}]})
        self.assertEqual(code, 2)
        self.assertIn('oracle: REFUSED: two cases share the name owner-a', out)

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

    def test_the_upload_names_the_root_legs_summary_and_diffs(self):
        paths = self.upload_paths()
        self.assertIn('target/oracle-root/summary.json', paths)
        self.assertIn('target/oracle-root/diffs', paths)

    def test_the_root_leg_runs_after_both_oracle_legs_as_root(self):
        text = (ROOT / '.github/workflows/ci.yml').read_text()
        linux = text.split('\n  linux:\n', 1)[1].split('\n  macos:\n', 1)[0]
        release = linux.index('tools/oracle --bin target/release/molt')
        root = linux.index('tools/in-container --root')
        self.assertLess(release, root)
        self.assertIn('tools/oracle --root', linux[root:].splitlines()[0])

    def test_the_upload_leaves_out_the_cases_scratch_trees(self):
        work = 'target/oracle/work'
        for path in self.upload_paths():
            path = path.rstrip('/')
            self.assertFalse(path == work or work.startswith(path + '/') or path.startswith(work + '/'),
                             'the upload takes in %s through %s' % (work, path))


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Run),
                                unittest.defaultTestLoader.loadTestsFromTestCase(RootLeg),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Load),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Cases),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Verdict),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Reviews),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Evidence)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' oracle-harness')
    raise SystemExit(not result.wasSuccessful())
