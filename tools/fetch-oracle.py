#!/usr/bin/env python3
"""Build the pinned GNU sed and stage it as .oracle/sed; never examine its source.

Adapted from wolffe-lang/scent bc3be25a tools/fetch-oracle.py; own code.
The tarball is accepted only on molt-oracle.toml's sha256, read twice, and its
signature only at the pinned signer's fingerprint. It is configured and built
at fixed paths (they reach the binary's debug information) and the logs are
deleted unread. The binary is checked by its version line (run as `sed`, since
GNU sed names itself by argv[0]), the image's C library line and, once pinned,
its digest. While binary_sha256 is empty the measured digest is printed as
UNPINNED and recorded in .oracle/identity.json; the harness then compares no
case. A download that fails on every URL exits 75: not a verdict.

    python3 -I tools/fetch-oracle.py            stage .oracle/sed (in the container)
    python3 -I tools/fetch-oracle.py --verify   prove .oracle/sed is the pinned binary

--verify builds nothing: it refuses an empty pin, a missing .oracle/sed and a
binary of another digest, then checks the version and C library lines. CI runs
it after both byte comparisons, so no run compares against another binary.
"""
import hashlib, json, pathlib, shutil, subprocess, sys, tempfile, tomllib, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PIN = tomllib.loads((ROOT / 'molt-oracle.toml').read_text())['oracle']
SOURCE = pathlib.Path('/tmp/molt-oracle-source')
BUILD = pathlib.Path('/tmp/molt-oracle-build')


def digest(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def require(ok, text):
    if not ok:
        raise SystemExit('fetch-oracle: REFUSED: ' + text)


def fetch(urls, out):
    for url in urls:
        try:
            with urllib.request.urlopen(url, timeout=120) as r, open(out, 'wb') as f:
                shutil.copyfileobj(r, f)
            print('fetch-oracle: %s' % url, flush=True)
            return
        except OSError as e:
            print('fetch-oracle: %s did not answer (%s)' % (url, e), flush=True)
    print('FETCH-FAILURE %s: no URL answered' % out.name, flush=True)
    raise SystemExit(75)


def identity(binary):
    version = subprocess.check_output(['sed', '--version'], executable=str(binary)).splitlines()[0].decode()
    libc = subprocess.check_output(['ldd', '--version']).splitlines()[0].decode()
    symbols = subprocess.run(['nm', '-D', str(binary)], capture_output=True, text=True).stdout.split('\n')
    undefined = {line.split()[-1].split('@')[0] for line in symbols if line.split()[:1] == ['U']}
    imports = sorted(undefined & {'re_search', 're_compile_pattern', 'regcomp', 'regexec'})
    return dict(version_line=version, glibc_line=libc, binary_sha256=digest(binary), libc_regex_imports=imports)


def verify(binary):
    seen = identity(binary)
    require(seen['version_line'] == PIN['version_line'], 'version identity: ' + seen['version_line'])
    require(seen['glibc_line'] == PIN['glibc_line'], 'libc identity: ' + seen['glibc_line'])
    if PIN['binary_sha256']:
        require(seen['binary_sha256'] == PIN['binary_sha256'], 'binary digest %s' % seen['binary_sha256'])
    else:
        print('fetch-oracle: UNPINNED binary sha256 %s (molt-oracle.toml binary_sha256 is empty)'
              % seen['binary_sha256'], flush=True)
    return seen


def verify_staged():
    require(PIN['binary_sha256'], 'binary_sha256 is empty: the oracle is not pinned')
    staged = ROOT / '.oracle' / 'sed'
    require(staged.is_file(), 'no oracle at .oracle/sed')
    seen = digest(staged)
    require(seen == PIN['binary_sha256'], '.oracle/sed is not the pinned binary: sha256 %s' % seen)
    verify(staged)
    print('fetch-oracle: VERIFIED .oracle/sed is the pinned binary, sha256 %s' % seen)
    return 0


def main():
    if sys.argv[1:] == ['--verify']:
        return verify_staged()
    require(not sys.argv[1:], 'usage: fetch-oracle.py [--verify]')
    stage = ROOT / '.oracle'
    stage.mkdir(exist_ok=True)
    if (stage / 'sed').exists() and PIN['binary_sha256']:
        verify(stage / 'sed')
        print('fetch-oracle: pinned binary verified')
        return 0
    require(not SOURCE.exists() and not BUILD.exists(), 'build paths are not empty')
    with tempfile.TemporaryDirectory(prefix='molt-oracle-', dir=stage) as tmp:
        tmp = pathlib.Path(tmp)
        fetch(PIN['urls'], tmp / 'sed.tar.xz')
        fetch(PIN['sig_urls'], tmp / 'sed.tar.xz.sig')
        fetch(PIN['keyring_urls'], tmp / 'keyring.gpg')
        require(digest(tmp / 'sed.tar.xz') == PIN['sha256'], 'tarball digest')
        require(digest(tmp / 'sed.tar.xz') == PIN['sha256'], 'tarball digest, second read')
        home = tmp / 'gnupg'
        home.mkdir(mode=0o700)
        sig = subprocess.run(['gpg', '--batch', '--homedir', str(home), '--no-default-keyring', '--keyring',
                              str(tmp / 'keyring.gpg'), '--status-fd', '1', '--verify', str(tmp / 'sed.tar.xz.sig'),
                              str(tmp / 'sed.tar.xz')], capture_output=True)
        # gpg may start an agent for this home; stop it, so none outlives the check.
        subprocess.run(['gpgconf', '--homedir', str(home), '--kill', 'all'], capture_output=True)
        require(sig.returncode == 0 and ('[GNUPG:] VALIDSIG %s ' % PIN['signing_fingerprint']).encode() in sig.stdout,
                'signature fingerprint')
        SOURCE.mkdir()
        BUILD.mkdir()
        try:
            subprocess.run(['tar', '-xJf', str(tmp / 'sed.tar.xz'), '-C', str(SOURCE)], check=True)
            with open(tmp / 'configure.log', 'wb') as log:
                subprocess.run([str(SOURCE / 'sed-4.10' / 'configure')] + PIN['configure_args'], cwd=BUILD,
                               stdout=log, stderr=subprocess.STDOUT, check=True)
            with open(tmp / 'make.log', 'wb') as log:
                subprocess.run(['make', '-j4'], cwd=BUILD, stdout=log, stderr=subprocess.STDOUT, check=True)
            seen = verify(BUILD / 'sed' / 'sed')
            shutil.copy2(BUILD / 'sed' / 'sed', stage / 'sed')
            record = dict(PIN, observed=seen, keyring_sha256_observed=digest(tmp / 'keyring.gpg'))
            (stage / 'identity.json').write_text(json.dumps(record, sort_keys=True, indent=1) + '\n')
        finally:
            shutil.rmtree(SOURCE)
            shutil.rmtree(BUILD)
    print('fetch-oracle: staged .oracle/sed, sha256 %s' % digest(stage / 'sed'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
