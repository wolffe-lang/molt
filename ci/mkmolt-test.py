#!/usr/bin/env python3
"""tools/mkmolt: refused unless two static builds give one digest, and unless the binary is a static
x86-64 ELF executable; sums.txt written last, only when everything held. Its build, version, strip
and libc steps are stood in for, and its ELF check is fed headers made here, so this runs anywhere.
On Linux with a C compiler, the check also meets a real `cc -static` program and a dynamic one, and
must agree with readelf about them. Own code."""
import contextlib
import importlib.machinery
import importlib.util
import io
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
ROOT = pathlib.Path(__file__).resolve().parents[1]
LOADER = importlib.machinery.SourceFileLoader('mkmolt', str(ROOT / 'tools/mkmolt'))
SPEC = importlib.util.spec_from_loader('mkmolt', LOADER)
mkmolt = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(mkmolt)

PT_LOAD, PT_DYNAMIC, PT_INTERP, PT_NOTE = 1, 2, 3, 4


def elf(e_type=2, machine=62, segments=(PT_LOAD, PT_NOTE), klass=2, data=1, body=b'molt'):
    """An ELF header and its program headers, then a body: enough for the check, not a program."""
    phoff, phentsize = 64, 56
    ident = b'\x7fELF' + bytes([klass, data, 1, 0]) + b'\0' * 8
    header = ident + struct.pack('<HHIQQQIHHHHHH', e_type, machine, 1, 0x401000, phoff, 0, 0, 64, phentsize,
                                 len(segments), 64, 0, 0)
    table = b''.join(struct.pack('<IIQQQQQQ', p, 5, 0, 0x400000, 0x400000, 4096, 4096, 4096) for p in segments)
    return header + table + body


class Check(unittest.TestCase):
    def problems(self, data):
        with tempfile.NamedTemporaryFile() as f:
            f.write(data)
            f.flush()
            return mkmolt.static_elf(pathlib.Path(f.name))

    def test_a_static_x86_64_executable_passes(self):
        self.assertEqual(self.problems(elf()), [])

    def test_an_interpreter_is_refused(self):
        self.assertIn('a PT_INTERP (not static)', self.problems(elf(segments=(PT_LOAD, PT_INTERP))))

    def test_a_dynamic_segment_is_refused(self):
        self.assertIn('a PT_DYNAMIC (not static)', self.problems(elf(segments=(PT_LOAD, PT_DYNAMIC))))

    def test_a_position_independent_executable_is_refused(self):
        self.assertIn('ET_DYN, not ET_EXEC', self.problems(elf(e_type=3)))

    def test_another_machine_is_refused(self):
        self.assertIn('machine 183, not x86-64 (62)', self.problems(elf(machine=183)))

    def test_32_bit_and_big_endian_are_refused(self):
        self.assertEqual(self.problems(elf(klass=1)), ['not a 64-bit ELF (class 1)'])
        self.assertEqual(self.problems(elf(data=2)), ['not little-endian (data 2)'])

    def test_something_that_is_not_elf_is_refused(self):
        self.assertEqual(self.problems(b'#!/bin/sh\n'), ['not an ELF file'])

    def test_a_cut_header_is_refused(self):
        self.assertEqual(self.problems(elf()[:70]), ['its program headers run past its end'])


class Make(unittest.TestCase):
    """main() in a scratch checkout, each step stood in for."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.out = self.root / 'target' / 'mkmolt'
        self.builds = [elf(), elf()]
        self.built = 0
        for name, value in (('ROOT', self.root), ('build', self.build), ('version', lambda p: 'molt 0.3.0'),
                            ('strip', self.strip), ('libc', lambda: ('/usr/lib/x86_64-linux-gnu/libc.a', 'ab' * 32))):
            p = mock.patch.object(mkmolt, name, value)
            p.start()
            self.addCleanup(p.stop)

    def build(self):
        path = self.root / 'target' / 'static' / 'molt'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.builds[self.built])
        self.built += 1
        return path

    def strip(self, path, dest):
        shutil.copyfile(path, dest)
        with open(dest, 'r+b') as f:
            f.truncate(100)

    def main(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = mkmolt.main(['mkmolt', str(self.out)])
            except SystemExit as e:
                code = e.code
        return code, out.getvalue() + err.getvalue()

    def test_two_equal_builds_give_sums(self):
        code, said = self.main()
        self.assertEqual(code, 0, said)
        self.assertEqual(self.built, 2, 'built twice')
        digest = mkmolt.digest(self.out / 'molt')
        self.assertEqual((self.out / 'sums.txt').read_text(), 'molt %s %d\n' % (digest, len(elf())))
        about = (self.out / 'about.txt').read_text()
        self.assertIn('stripped: 100 bytes, sha256 %s' % mkmolt.digest(self.out / 'molt.stripped'), about)
        self.assertIn('linked against: /usr/lib/x86_64-linux-gnu/libc.a sha256 ' + 'ab' * 32, about)
        self.assertIn('version: molt 0.3.0', about)

    def test_two_different_builds_are_refused(self):
        self.builds = [elf(body=b'one'), elf(body=b'two')]
        code, said = self.main()
        self.assertEqual(code, 1)
        self.assertIn('REFUSED', said)
        self.assertIn('two builds differ', said)
        self.assertFalse((self.out / 'sums.txt').exists())
        self.assertFalse((self.out / 'molt').exists())

    def test_a_binary_that_is_not_static_is_refused(self):
        self.builds = [elf(segments=(PT_LOAD, PT_INTERP))] * 2
        code, said = self.main()
        self.assertEqual(code, 1)
        self.assertIn('PT_INTERP', said)
        self.assertFalse((self.out / 'sums.txt').exists())

    def test_an_earlier_runs_sums_do_not_survive_a_refusal(self):
        self.out.mkdir(parents=True)
        (self.out / 'sums.txt').write_text('molt 00 1\n')
        self.builds = [elf(body=b'one'), elf(body=b'two')]
        self.assertEqual(self.main()[0], 1)
        self.assertFalse((self.out / 'sums.txt').exists())

    def test_a_failed_build_is_refused(self):
        def fails():
            raise subprocess.CalledProcessError(1, ['tools/build', '--static'])
        with mock.patch.object(mkmolt, 'build', fails):
            code, said = self.main()
        self.assertEqual(code, 1)
        self.assertIn('tools/build --static', said)
        self.assertFalse((self.out / 'sums.txt').exists())

    def test_a_binary_that_cannot_say_its_version_is_refused(self):
        def fails(path):
            raise subprocess.CalledProcessError(126, [str(path), '--version'])
        with mock.patch.object(mkmolt, 'version', fails):
            code, said = self.main()
        self.assertEqual(code, 1)
        self.assertFalse((self.out / 'sums.txt').exists())

    def test_no_outdir_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(mkmolt.main(['mkmolt']), 2)


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('cc') and shutil.which('readelf'),
                     'a real static and dynamic pair needs Linux, cc and readelf')
class RealPrograms(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        (self.dir / 'p.c').write_text('#include <stdio.h>\nint main(void) { puts("p"); return 0; }\n')

    def compile(self, *flags):
        out = self.dir / ('p' + ''.join(flags).replace('-', '_'))
        subprocess.run(['cc', *flags, '-o', str(out), str(self.dir / 'p.c')], check=True)
        return out

    def readelf_says_static(self, path):
        header = subprocess.run(['readelf', '-hW', str(path)], capture_output=True, text=True, check=True).stdout
        segments = subprocess.run(['readelf', '-lW', str(path)], capture_output=True, text=True, check=True).stdout
        return 'EXEC' in header.split('Type:')[1].splitlines()[0] and 'INTERP' not in segments and 'DYNAMIC' not in segments

    def test_a_static_program_passes_as_readelf_says(self):
        p = self.compile('-static')
        self.assertTrue(self.readelf_says_static(p))
        self.assertEqual(mkmolt.static_elf(p), [])

    def test_a_dynamic_program_is_refused_as_readelf_says(self):
        p = self.compile()
        self.assertFalse(self.readelf_says_static(p))
        self.assertNotEqual(mkmolt.static_elf(p), [])


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(Check),
                                unittest.defaultTestLoader.loadTestsFromTestCase(Make),
                                unittest.defaultTestLoader.loadTestsFromTestCase(RealPrograms)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(('PASS' if result.wasSuccessful() else 'FAIL') + ' mkmolt')
    raise SystemExit(not result.wasSuccessful())
