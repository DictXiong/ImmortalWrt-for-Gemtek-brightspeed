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


def unpack(archive, dest, info):
    """Extract only the native llvm-bpf symlink and its versioned directory."""
    require(archive.stat().st_size == info['size'] and sha256(archive) == info['sha256'],
            'LLVM archive size or SHA-256 mismatch')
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('check-tag')
    sub.add_parser('package').add_argument('output', type=Path)
    args = parser.parse_args()
    if args.action == 'check-tag':
        check_tag(os.environ['GITHUB_REF_NAME'], recipe(ROOT)['version'])
    elif args.action == 'package':
        package(args.output)


if __name__ == '__main__':
    main()
