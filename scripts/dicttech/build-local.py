#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build Full firmware locally in disposable Docker workspaces."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import llvm_bpf

REPO = Path(__file__).resolve().parents[2]
RELEASE = 'scripts/dicttech/release.py'
DEVICES = ('xr1710g', 'w1701k', 'w1700k')
VARIANTS = tuple(f'{device}-{role}' for role in ('ap', 'gateway') for device in DEVICES)


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def git(repo, *args):
    return output('git', '-C', repo, *args)


def clone(source, dst, revision):
    run('git', 'clone', '-q', '--no-checkout', '--no-hardlinks', source, dst)
    git(dst, 'checkout', '-q', '--detach', revision)
    if git(dst, 'rev-parse', 'HEAD') != revision or (dst/'.git/objects/info/alternates').exists():
        raise ValueError(f'Incomplete checkout of {revision} in {dst}')


def feed_pins(controller):
    for line in (controller/'configs/dicttech-feeds.conf').read_text().splitlines():
        words = line.split()
        if not words or words[0].startswith('#'):
            continue
        if words[0] != 'src-git' or len(words) not in (3, 4):
            raise ValueError(f'Unsupported feed: {line}')
        directory = words[1].removeprefix('--directory=')
        url, revision = words[-1].rsplit('^', 1)
        if any(Path(name).name != name or name in ('', '.', '..') for name in (directory, words[-2])):
            raise ValueError(f'Bad feed directory: {line}')
        if not url.startswith('https://') or len(revision) != 40 or not all(c in '0123456789abcdef' for c in revision):
            raise ValueError(f'Expected a pinned HTTPS source: {line}')
        yield directory, words[-2], url, revision


class Build:
    def __init__(self, path, image, offline):
        self.path = path
        self.cache = path.parents[1]
        self.work = path/'work'
        self.controller = self.work/'controller'
        self.image = image
        self.offline = offline
        self.llvm = None

    def checkout(self, revision):
        clone(REPO, self.controller, revision)
        for name in ('wrtix', 'wrtmesh'):
            lock = json.loads((self.controller/f'configs/{name}-source.json').read_text())
            source = os.getenv(name.upper() + '_SOURCE', REPO.parent/name)
            clone(source, self.work/name, lock['revision'])

    def prepare(self, name, variant, jobs):
        device, role = variant.split('-')
        directory = self.work/name
        with (self.path/'logs'/f'{name}.prepare.log').open('x') as log:
            run('python3', '-B', self.controller/RELEASE, 'prepare', '--device', device,
                '--role', role, '--directory', directory, stdout=log, stderr=subprocess.STDOUT)
            llvm_bpf.install(directory/'source', self.llvm)
            feeds = directory/'source/feeds'
            feeds.mkdir()
            for folder, alias, _, revision in feed_pins(self.controller):
                clone(self.cache/'feeds'/f'{folder}.git', feeds/folder, revision)
                if alias != folder:
                    (feeds/alias).symlink_to(folder)
            self.release(name, jobs, log, '--prepare-only')

    def docker(self, name, jobs, log, *command, network=False):
        args = ['docker', 'run', '--rm', '--pull=never', '--name', f'full-{self.path.name}-{name}',
                '--cpus', str(jobs), '--memory', f'{max(6, jobs)}g',
                '--memory-swap', f'{max(12, jobs*2)}g', '--cpu-shares=512',
                '-e', 'FORCE_UNSAFE_CONFIGURE=1', '-e', 'LANG=C.UTF-8', '-e', 'TZ=UTC',
                '-e', 'PYTHONDONTWRITEBYTECODE=1', '-e', 'GIT_NO_LAZY_FETCH=1',
                '-e', 'GIT_OPTIONAL_LOCKS=0', '-e', 'GIT_TERMINAL_PROMPT=0',
                '-e', 'WRTIX_SOURCE=/wrtix', '-e', 'WRTMESH_SOURCE=/wrtmesh',
                '-v', f'{self.controller}:{self.controller}:ro',
                '-v', f'{self.work}/wrtix:/wrtix:ro', '-v', f'{self.work}/wrtmesh:/wrtmesh:ro',
                '-v', f'{self.work/name}:/build', '-v', f'{self.cache}/downloads:/build/source/dl',
                '-w', '/build/source']
        if self.offline or not network:
            args += ['--network', 'none']
        run(*args, self.image, *command, stdout=log, stderr=subprocess.STDOUT)

    def release(self, name, jobs, log, *options):
        self.docker(name, jobs, log, 'python3', self.controller/RELEASE, 'build',
                    '--directory', '/build', '--jobs', str(jobs), '--reuse-feeds', *options)

    def bootstrap(self, jobs):
        for target in ('tools/install', 'toolchain/install'):
            phase = target.split('/')[0]
            with (self.path/'logs'/f'{phase}.log').open('x') as log:
                print(datetime.now().astimezone().isoformat(), target, flush=True)
                self.docker('bootstrap', jobs, log, 'bash', '-ec',
                            f'umask 022; export SOURCE_DATE_EPOCH=$(git show -s --format=%ct HEAD); '
                            f'make {target} -j{jobs}', network=True)
        print(datetime.now().astimezone().isoformat(), 'toolchain ready', flush=True)

    def update_feeds(self):
        for folder, _, url, revision in feed_pins(self.controller):
            repo = self.cache/'feeds'/f'{folder}.git'
            if not repo.exists():
                if self.offline:
                    raise ValueError(f'Missing local feed: {folder}')
                run('git', 'init', '--bare', '-q', repo)
            if subprocess.call(['git', '-C', repo, 'cat-file', '-e', revision + '^{commit}'],
                               stderr=subprocess.DEVNULL):
                if self.offline:
                    raise ValueError(f'Missing {folder} revision {revision}')
                run('git', '-C', repo, 'fetch', '--no-tags', '--depth=1', url, revision)
            git(repo, 'update-ref', 'refs/heads/pin-' + revision, revision)

    def cache_entry(self, name):
        source = self.work/name/'source'
        inputs = toolchain_inputs(source, self.image)
        key = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
        return self.cache/'toolchains'/key, inputs

    def save_tools(self, name, jobs):
        source = self.work/name/'source'
        entry, inputs = self.cache_entry(name)
        # Let Make finish its own aggregate stamp. Never synthesize build stamps.
        with (self.path/'logs'/'compiler.log').open('x') as log:
            self.docker(name, jobs, log, 'bash', '-ec',
                        'export SOURCE_DATE_EPOCH=$(git show -s --format=%ct HEAD); '
                        'tc=$(make -s val.TOOLCHAIN_DIR); '
                        f'make -j{jobs} "$tc/stamp/.toolchain_compile"; ' + PROBE)
        tc, = (source/'staging_dir').glob('toolchain-*')
        if not (tc/'stamp/.toolchain_compile').is_file():
            raise ValueError('Toolchain did not finish')
        # Cache installed files only. Never include target packages, signing keys,
        # generated feeds, build outputs, or the build directory of the compiler.
        with tempfile.TemporaryDirectory(dir=entry.parent) as tmp:
            staging = Path(tmp)/'entry'
            staging.mkdir()
            archive = staging/'tools.tar.zst'
            run('tar', '--format=posix', '--zstd', '-cf', archive, '-C', source,
                'staging_dir/host', tc.relative_to(source))
            save(staging/'manifest.json', dict(inputs=inputs, sha256=digest(archive),
                                              commit=git(source, 'rev-parse', 'HEAD'),
                                              mtimes=source_mtimes(source)))
            staging.rename(entry)
        return entry

    def restore_tools(self, name, entry):
        source = self.work/name/'source'
        expected, inputs = self.cache_entry(name)
        manifest = json.loads((entry/'manifest.json').read_text())
        archive = entry/'tools.tar.zst'
        if expected != entry or manifest['inputs'] != inputs or digest(archive) != manifest['sha256']:
            raise ValueError(f'Invalid toolchain cache: {entry}')
        # Fresh checkouts are newer than the cached Make stamps. Only normalize
        # the two verified source trees that OpenWrt's timestamp.pl will scan.
        for rel in source_mtimes(source):
            timestamp = manifest['mtimes'][rel]
            os.utime(source/rel, ns=(timestamp, timestamp), follow_symlinks=False)
        (source/'staging_dir/host').rename(self.work/name/'prereq-host')
        run('tar', '--zstd', '-xf', archive, '-C', source)
        with (self.path/'logs'/f'{name}.compiler.log').open('x') as log:
            self.docker(name, 2, log, 'bash', '-ec', PROBE)
        files = compiler_files(source)
        save(self.path/'logs'/f'{name}.compiler.json', files)
        return files

    def variant(self, name, jobs, entry):
        with timed(self.path, name + '.restore'):
            before = self.restore_tools(name, entry)
        with timed(self.path, name + '.build'):
            with (self.path/'logs'/f'{name}.build.log').open('x') as log:
                self.release(name, jobs, log)
            directory = self.work/name
            if self.cache_entry(name)[0] != entry or compiler_files(directory/'source') != before:
                raise ValueError(f'{name}: compiler or build inputs changed during build')
            shutil.copyfile(directory/'source/.config', self.path/f'{name}.config')
            with (self.path/'logs'/f'{name}.verify.log').open('x') as log:
                checksums, = (directory/'public').glob('*.sha256')
                run('sha256sum', '--strict', '-c', checksums.name, cwd=checksums.parent, stdout=log)
            (directory/'public').rename(self.path/'artifacts'/name)

    def assemble(self):
        pair = self.path/'pair'
        with (self.path/'logs/assemble.log').open('x') as log:
            run('python3', '-B', self.controller/RELEASE, 'assemble',
                '--inputs', self.path/'artifacts', '--output', pair,
                stdout=log, stderr=subprocess.STDOUT)
            run('sha256sum', '--strict', '-c', 'sha256sums', cwd=pair, stdout=log)


# The supported AN7581 devices differ in PHY packages and image defaults.
# Retain all other effective Kconfig settings, including tool selection and ABI.
IMAGE_OPTIONS = {
    'PACKAGE_ble-gateway', 'PACKAGE_luci-app-ble-gateway', 'PACKAGE_luci-i18n-ble-gateway-zh-cn',
    'PACKAGE_libmosquitto-ssl', 'PACKAGE_libcares',
    'PACKAGE_luci-app-gps', 'PACKAGE_luci-i18n-gps-zh-cn', 'PACKAGE_gpsd', 'PACKAGE_gpsd-utils',
    'PACKAGE_ucode-mod-socket', 'PACKAGE_libusb-1.0',
    'DEFAULT_rtl8261c-firmware', 'PACKAGE_rtl8261c-firmware',
    'TARGET_airoha_an7581_DEVICE_gemtek_w1700k-ubi',
    'TARGET_PROFILE', 'VERSION_DIST', 'VERSION_NUMBER', 'VERSION_CODE',
    'XR1710G_DEFAULT_ROLE_AP', 'DEFAULT_kmod-phy-airoha-en8811h', 'DEFAULT_rtl826x-firmware',
    'PACKAGE_kmod-phy-airoha-en8811h', 'PACKAGE_kmod-phy-realtek',
    'PACKAGE_airoha-en8811h-firmware', 'PACKAGE_rtl826x-firmware',
    'TARGET_airoha_an7581_DEVICE_gemtek_xr1710g', 'TARGET_airoha_an7581_DEVICE_gemtek_w1701k-ubi',
}
PROBE = """
llvm=staging_dir/host/llvm-bpf
if test -d llvm-bpf; then llvm=llvm-bpf; fi
"$llvm/bin/clang" --version
echo 'int probe;' | "$llvm/bin/clang" -target bpf -x c -c - -o /tmp/probe.o
export STAGING_DIR="$PWD/staging_dir"
cc=(staging_dir/toolchain-*/bin/aarch64-openwrt-linux-musl-gcc)
"${cc[0]}" -dumpmachine
"${cc[0]}" -dumpfullversion
echo 'int main(void) {return 0;}' | "${cc[0]}" -x c - -o /tmp/probe
file /tmp/probe | grep 'ARM aarch64'
"""


def source_mtimes(source):
    paths = git(source, 'ls-files', '-z', 'tools', 'toolchain').rstrip('\0').split('\0')
    return {rel: (source/rel).lstat().st_mtime_ns for rel in paths}


def toolchain_inputs(source, image):
    if git(source, 'status', '--porcelain'):
        raise ValueError(f'Dirty build source: {source}')
    # kernel-headers uses the Linux source hash, files and patches from target/linux/generic.
    trees = git(source, 'ls-files', '--stage', '--', 'Makefile', 'rules.mk', 'Config.in',
                'tools', 'toolchain', 'include', 'config', 'scripts', ':(exclude)scripts/dicttech',
                'target/linux/generic', 'target/linux/airoha/Makefile', 'target/linux/airoha/an7581/target.mk')
    config = {}
    for line in (source/'.config').read_text().splitlines():
        if line.startswith('CONFIG_'):
            key, value = line[7:].split('=', 1)
            if key not in IMAGE_OPTIONS:
                config[key] = value
    if config.get('USE_LLVM_PREBUILT') == 'y':
        # The Kconfig flag alone does not distinguish two prebuilt releases.
        config['LLVM_BPF_SHA256'] = llvm_bpf.pin(source)['sha256']
    elif config.get('USE_LLVM_BUILD') != 'y':
        raise ValueError('Missing BPF toolchain')
    if config.get('TARGET_airoha_an7581') != 'y':
        raise ValueError('Expected Full AN7581')
    return dict(schema=1, image=image, tree=hashlib.sha256(trees.encode()).hexdigest(),
                config=hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest(),
                gcc=json.loads(config['GCC_VERSION']), arch=json.loads(config['TARGET_ARCH_PACKAGES']),
                libc=json.loads(config['LIBC']))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def compiler_files(source):
    files = {}
    llvm = 'llvm-bpf' if (source/'llvm-bpf').is_dir() else 'staging_dir/host/llvm-bpf'
    for pattern in (llvm+'/bin/clang', 'staging_dir/toolchain-*/bin/aarch64-openwrt-linux-musl-gcc',
                    'staging_dir/toolchain-*/lib/libc.so'):
        path, = source.glob(pattern)
        files[pattern] = (path.stat().st_mtime_ns, digest(path))
    return files


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


@contextmanager
def timed(path, phase):
    start = time.monotonic()
    info = dict(start=datetime.now().astimezone().isoformat(), phase=phase, status='FAIL')
    print(info['start'], phase, flush=True)
    try:
        yield
        info['status'] = 'PASS'
    finally:
        info.update(end=datetime.now().astimezone().isoformat(), seconds=round(time.monotonic()-start, 2))
        with (path/'times.jsonl').open('a') as log:
            log.write(json.dumps(info) + '\n')
        print(info['end'], phase, info['status'], info['seconds'], 's', flush=True)


def build(b, args, revision):
    variants = (args.variant,) if args.variant else VARIANTS
    with timed(b.path, 'inputs'):
        b.checkout(revision)
        b.update_feeds()
        b.llvm = llvm_bpf.select(b.controller, b.cache/'llvm', args.llvm, b.offline)
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        def prepare(name):
            with timed(b.path, name + '.prepare'):
                b.prepare(name, name, min(args.jobs, 4))

        list(pool.map(prepare, variants))
        entry, inputs = b.cache_entry(variants[0])
        if any(b.cache_entry(name)[0] != entry for name in variants):
            raise ValueError('Selected variants require different toolchains')
        hit = entry.is_dir()
        save(b.path/'run.json', dict(revision=revision, image=b.image, toolchain=entry.name,
                                     llvm=b.llvm[1] if b.llvm else 'source',
                                     hit=hit, variants=variants, jobs=args.jobs,
                                     parallel=args.parallel, tool_jobs=args.tool_jobs, offline=b.offline))
        print('Cache', 'HIT' if hit else 'MISS', entry, flush=True)
        if not hit:
            with timed(b.path, 'bootstrap'):
                b.prepare('bootstrap', variants[0], min(args.jobs, 4))
                if b.cache_entry('bootstrap')[1] != inputs:
                    raise ValueError('Bootstrap configuration mismatch')
                b.bootstrap(args.tool_jobs)
                if b.save_tools('bootstrap', args.tool_jobs) != entry:
                    raise ValueError('Toolchain inputs changed during bootstrap')
        if not b.offline:
            # Serialize initial downloads. Each board needs its own PHY firmware.
            for name in variants[:len(DEVICES)]:
                with timed(b.path, name + '.download'):
                    with (b.path/'logs'/f'{name}.download.log').open('x') as log:
                        b.docker(name, args.jobs, log, 'make', 'download', f'-j{args.jobs}', network=True)
        list(pool.map(lambda name: b.variant(name, args.jobs, entry), variants))
    if not args.variant:
        with timed(b.path, 'assemble'):
            b.assemble()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=Path('/cache/xr1710g/local-build'))
    parser.add_argument('--image', default='xr1710g-build-env:20261030')
    parser.add_argument('--revision', default='HEAD', help='Committed source only, ignores worktree edits')
    parser.add_argument('--variant', choices=VARIANTS, help='Build one variant instead of a full pair')
    parser.add_argument('--jobs', type=int, default=7, help='Make jobs per firmware')
    parser.add_argument('--parallel', type=int, default=4, help='Concurrent firmware builds')
    parser.add_argument('--tool-jobs', type=int, default=18, help='Make jobs for the shared compiler')
    parser.add_argument('--llvm', choices=('auto', 'source', 'prebuilt'), default='auto',
                        help='Use the pinned BPF tools when available, require them or build from source')
    parser.add_argument('--offline', action='store_true', help='Require cached feeds and downloads')
    args = parser.parse_args()
    if not (1 <= args.parallel <= 4 and 1 <= args.jobs <= 256 and 1 <= args.tool_jobs <= 256):
        parser.error('Use 1..4 parallel builds and 1..256 make jobs')
    os.umask(0o022)
    os.environ.update(GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0')
    if args.offline:
        os.environ['GIT_ALLOW_PROTOCOL'] = 'file'
    revision = git(REPO, 'rev-parse', '--verify', '--end-of-options', args.revision+'^{commit}')
    image = output('docker', 'image', 'inspect', '--format', '{{.Id}}', args.image)
    cache = args.cache.resolve()
    if cache.is_relative_to(REPO) or any(c in str(cache) for c in ' :\n'):
        parser.error('Select a cache outside the repository without spaces or colons')
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    if cache.stat().st_uid != os.geteuid() or cache.stat().st_mode & 0o077:
        parser.error('Use an owner-only cache directory (0700)')
    with (cache/'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for directory in ('downloads', 'feeds', 'toolchains', 'runs'):
            (cache/directory).mkdir(exist_ok=True)
        prefix = datetime.now().strftime('%Y%m%d-%H%M%S-') + revision[:12] + '-'
        path = Path(tempfile.mkdtemp(prefix=prefix, dir=cache/'runs'))
        print('Building committed source only:', revision, 'in', path, flush=True)
        for directory in ('logs', 'work', 'artifacts'):
            (path/directory).mkdir()
        with timed(path, 'total'):
            b = Build(path, image, args.offline)
            build(b, args, revision)
            # Only this run's fresh checkouts are disposable. Preserve failed runs.
            for repo in (b.controller, b.work/'wrtix', b.work/'wrtmesh', *b.work.glob('*/source')):
                if git(repo, 'status', '--porcelain') or git(repo, 'branch', '--show-current'):
                    raise ValueError(f'Unexpected changes in {repo}, keeping work directory')
            shutil.rmtree(b.work)
        print('Results:', path/('artifacts' if args.variant else 'pair'))


if __name__ == '__main__':
    main()
