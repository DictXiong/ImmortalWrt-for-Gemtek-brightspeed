#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Release and verify OpenWrt's native host LLVM toolchain for eBPF."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HOST = 'Linux-x86_64'
MANIFEST = 'llvm-bpf.json'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def recipe(root):
    makefile = (root/'tools/llvm-bpf/Makefile').read_text()
    version, = re.findall(r'^PKG_VERSION:=(\d+\.\d+\.\d+)$', makefile, re.M)
    source, = re.findall(r'^PKG_HASH:=([0-9a-f]{64})$', makefile, re.M)
    files = subprocess.check_output([
        'git', 'ls-files', '--stage', '-z', '--', 'tools/llvm-bpf', 'target/llvm-bpf',
        'include/cmake.mk', 'include/host-build.mk', 'scripts/rstrip.sh',
    ], cwd=root)
    return dict(version=version, source_sha256=source, recipe_sha256=hashlib.sha256(files).hexdigest(),
                host=HOST, asset=f'llvm-bpf-{version}.{HOST}.tar.zst')


def check_tag(tag, version):
    require(re.fullmatch(r'llvm-bpf-' + re.escape(version) + r'-r[1-9][0-9]*', tag),
            f'Expected llvm-bpf-{version}-rN, got {tag}')


def probe(directory, version):
    """Exercise the clang -> opt -> llvm-dis -> llc -> llvm-strip path in include/bpf.mk."""
    require((directory/'.llvm-version').read_text().strip() == version, 'LLVM version mismatch')
    tools = directory/'bin'
    banner = subprocess.check_output([tools/'clang', '--version'], text=True)
    require(banner.splitlines()[0].split()[:3] == ['clang', 'version', version], 'Unexpected clang version')
    print(banner.strip())
    data = b'int probe(void *ctx) { return 1; }\n'
    for cmd in (['clang', '-target', 'aarch64-linux-gnu', '-g', '-O2', '-emit-llvm',
                 '-Xclang', '-disable-llvm-passes', '-x', 'c', '-c', '-', '-o', '-'],
                ['opt', '-O2', '-mtriple=bpfel'], ['llvm-dis', '-o', '-'],
                ['llc', '-march=bpfel', '-mcpu=v3', '-filetype=obj', '-o', '-']):
        data = subprocess.check_output([tools/cmd[0], *cmd[1:]], input=data)
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp)/'probe.o'
        obj.write_bytes(data)
        subprocess.run([tools/'llvm-strip', '--strip-debug', obj], check=True)
        header = obj.read_bytes()[:20]
        require(header.startswith(b'\x7fELF\x02\x01') and header[18:20] == b'\xf7\x00',
                'Expected a little-endian ELF64 BPF object')


def tree_hash(directory):
    """Include relative links and executable bits, independent of tar ownership and timestamps."""
    entries = []
    for path in sorted(directory.rglob('*')):
        name = path.relative_to(directory).as_posix()
        if path.is_symlink():
            entries.append((name, 'link', os.readlink(path)))
        elif path.is_file():
            entries.append((name, path.stat().st_mode & 0o111, sha256(path)))
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


def verify_archive(archive, info):
    require(not archive.is_symlink() and archive.is_file() and archive.stat().st_size == info['size']
            and sha256(archive) == info['sha256'], 'LLVM archive size or SHA-256 mismatch')


def unpack(archive, dest, info):
    """Extract only the native llvm-bpf symlink and its versioned directory."""
    verify_archive(archive, info)
    prefix = info['asset'].removesuffix('.tar.zst')

    def checked(member, path):
        parts = Path(member.name).parts
        if member.name == 'llvm-bpf':
            require(member.issym() and member.linkname == prefix, 'Invalid LLVM root link')
        else:
            require(parts and parts[0] == prefix and '..' not in parts, 'Unexpected LLVM archive path')
            if member.issym():
                require(Path(member.linkname).name == member.linkname and member.linkname not in ('', '..'),
                        'Unexpected LLVM symlink')
            else:
                require(member.isfile() or member.isdir(), 'Unexpected LLVM archive member')
        return tarfile.data_filter(member, path)

    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        with tempfile.TemporaryFile(dir=tmp) as raw:
            subprocess.run(['zstd', '-dc', archive], check=True, stdout=raw)
            raw.seek(0)
            with tarfile.open(fileobj=raw, mode='r:') as tar:
                tar.extractall(tmp, filter=checked)
        tree = Path(tmp)/prefix
        require((Path(tmp)/'llvm-bpf').is_symlink() and tree.is_dir() and not tree.is_symlink(),
                'Incomplete LLVM archive')
        if 'tree_sha256' in info:
            require(tree_hash(tree) == info['tree_sha256'], 'Installed LLVM files differ from pin')
        require(not dest.exists() and not dest.is_symlink(), 'Refusing to overwrite LLVM')
        tree.rename(dest)


def package(output):
    info = recipe(ROOT)
    tag = os.environ['GITHUB_REF_NAME']
    check_tag(tag, info['version'])
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    require(commit == os.environ['GITHUB_SHA'], 'Wrong checkout')
    require(not subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT), 'Dirty source')
    require(f'{platform.system()}-{platform.machine()}' == HOST, 'Unsupported build host')
    source = ROOT/'dl'/f"llvm-project-{info['version']}.src.tar.xz"
    require(sha256(source) == info['source_sha256'], 'LLVM source archive mismatch')
    archive, = (ROOT/'bin/targets').glob('*/*/' + info['asset'])
    info.update(schema=1, repository=os.environ['GITHUB_REPOSITORY'], tag=tag, commit=commit,
                run_id=int(os.environ['GITHUB_RUN_ID']), attempt=int(os.environ['GITHUB_RUN_ATTEMPT']),
                sha256=sha256(archive), size=archive.stat().st_size)
    with tempfile.TemporaryDirectory() as tmp:
        installed = Path(tmp)/'llvm-bpf'
        unpack(archive, installed, info)
        probe(installed, info['version'])
        info['tree_sha256'] = tree_hash(installed)
    output.mkdir()
    shutil.copyfile(archive, output/archive.name)
    shutil.copyfile(ROOT/'build_dir/host'/source.name.removesuffix('.tar.xz')/'LICENSE.TXT',
                    output/'LICENSE.TXT')
    (output/MANIFEST).write_text(json.dumps(info, indent=2) + '\n')
    (output/'sha256sums').write_text(''.join(
        f'{sha256(output/name)}  {name}\n' for name in (archive.name, MANIFEST, 'LICENSE.TXT')))
    print(json.dumps(info, indent=2))


def pin(root):
    info = json.loads((root/'configs'/MANIFEST).read_text())
    require(info['schema'] == 1 and re.fullmatch(r'[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+', info['repository'])
            and re.fullmatch(r'\d+\.\d+\.\d+', info['version'])
            and all(type(info[k]) is int and info[k] > 0 for k in ('size', 'run_id', 'attempt'))
            and re.fullmatch(r'[0-9a-f]{40}', info['commit'])
            and all(re.fullmatch(r'[0-9a-f]{64}', info[k])
                    for k in ('sha256', 'tree_sha256', 'recipe_sha256', 'source_sha256')),
            'Invalid LLVM pin')
    check_tag(info['tag'], info['version'])
    return info


def compatible(root, info):
    return (f'{platform.system()}-{platform.machine()}' == HOST
            and all(info[k] == value for k, value in recipe(root).items()))


def select(root, cache, mode, offline=False):
    """Resolve once per build. A bad pin or corrupted download never silently downgrades."""
    if mode == 'source':
        print('LLVM: building from source by request')
        return None
    info = pin(root) if (root/'configs'/MANIFEST).is_file() else None
    if info is None or not compatible(root, info):
        require(mode == 'auto', 'No pinned LLVM matching this host and recipe')
        print('LLVM: no matching pin, building from source')
        return None
    archive = cache/info['sha256']/info['asset']
    if not archive.exists():
        if offline:
            require(mode == 'auto', 'Pinned LLVM missing from offline cache')
            print('LLVM: offline archive missing, building from source')
            return None
        archive.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/{info['repository']}/releases/download/{info['tag']}/{info['asset']}"
        with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
            partial = Path(tmp)/'download'
            subprocess.run(['curl', '--disable', '--fail', '--location', '--proto', '=https',
                            '--max-time', '240', '--retry', '2', '--silent', '--show-error',
                            '--max-filesize', str(info['size']), '-o', partial, url], check=True)
            verify_archive(partial, info)
            partial.rename(archive)
    verify_archive(archive, info)
    print(f"LLVM: {info['repository']}@{info['tag']} {info['commit']} SHA-256 {info['sha256']}")
    return archive, info


def install(root, selected):
    dest = root/'llvm-bpf'
    require(not dest.exists() and not dest.is_symlink(), 'Use a fresh source checkout for LLVM')
    if selected is not None:
        archive, info = selected
        unpack(archive, dest, info)


def audit(root, output):
    config = set((root/'.config').read_text().splitlines())
    directory = root/'llvm-bpf'
    prebuilt = directory.exists() or directory.is_symlink()
    expected = 'PREBUILT' if prebuilt else 'BUILD'
    modes = {line for line in config if line.startswith('CONFIG_USE_LLVM_') and line.endswith('=y')}
    require(modes == {f'CONFIG_USE_LLVM_{expected}=y'} and 'CONFIG_NEED_BPF_TOOLCHAIN=y' in config,
            'Unexpected BPF toolchain selection')
    if prebuilt:
        info = pin(root)
        require(compatible(root, info) and not directory.is_symlink()
                and tree_hash(directory) == info['tree_sha256'], 'Unverified LLVM toolchain')
        probe(directory, info['version'])
    else:
        info = recipe(root)
        info.pop('asset')
        info['host'] = f'{platform.system()}-{platform.machine()}'
    data = dict(passed=True, mode='prebuilt' if prebuilt else 'source', toolchain=info)
    output.write_text(json.dumps(data, indent=2) + '\n')
    print('LLVM:', json.dumps(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('check-tag')
    sub.add_parser('package').add_argument('output', type=Path)
    p = sub.add_parser('install')
    p.add_argument('source', type=Path)
    p.add_argument('--cache', type=Path, required=True)
    p.add_argument('--mode', choices=('auto', 'source', 'prebuilt'), default='auto')
    sub.add_parser('audit').add_argument('output', type=Path)
    args = parser.parse_args()
    if args.action == 'check-tag':
        check_tag(os.environ['GITHUB_REF_NAME'], recipe(ROOT)['version'])
    elif args.action == 'package':
        package(args.output)
    elif args.action == 'install':
        install(args.source, select(args.source, args.cache, args.mode))
    elif args.action == 'audit':
        audit(ROOT, args.output)


if __name__ == '__main__':
    main()
