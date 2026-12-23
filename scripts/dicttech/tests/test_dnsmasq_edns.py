#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check UDP retries against a loopback-only resolver, e.g. with
python3 test_dnsmasq_edns.py qemu-aarch64 -L "$root" "$root/usr/sbin/dnsmasq"
"""

import select
import socket
import struct
import subprocess
import sys
import time


def opt(flags=0, data=b''):
    return struct.pack('!BHHIH', 0, 41, 1232, flags, len(data)) + data


def check(server, client, name, kind, extra, retry, flags=0x100):
    question = bytes([len(name)]) + name.encode() + b'\x07example\0' + struct.pack('!HH', kind, 1)
    query = struct.pack('!6H', 100, flags, 1, 0, 0, bool(extra)) + question + extra
    client.send(query)
    first, peer = server.recvfrom(4096)
    assert first[10:] == b'\0\1' + question + (extra or opt()), (name, first)
    if retry is not None:
        second, peer = server.recvfrom(4096)
        expected = first[:10] + struct.pack('!H', bool(retry)) + question + retry
        assert second == expected, (name, second)
    # A valid NOERROR response with no records completes this request.
    server.sendto(first[:2] + b'\x81\x80\0\1' + bytes(6) + question, peer)
    reply = client.recv(4096)
    assert reply[:2] == query[:2] and reply[3] & 15 == 0, (name, reply)
    assert not select.select([server], [], [], .15)[0], name
    print('PASS', name)


def main():
    with socket.socket(type=socket.SOCK_DGRAM) as server, socket.socket(type=socket.SOCK_DGRAM) as client:
        server.bind(('127.0.0.1', 0))
        server.settimeout(3)
        client.settimeout(3)
        with socket.socket() as tmp:
            tmp.bind(('127.0.0.1', 0))
            port = tmp.getsockname()[1]
        client.connect(('127.0.0.1', port))
        proc = subprocess.Popen([*sys.argv[1:], '-d', '-C', '/dev/null', '--no-hosts',
                                 '--no-resolv', '--bind-interfaces', '--listen-address=127.0.0.1',
                                 f'--port={port}', f'--server=127.0.0.1#{server.getsockname()[1]}',
                                 '--cache-size=0', '--fast-dns-retry=100,2000', '--edns-packet-max=1232'])
        try:
            for _ in range(60):
                with socket.socket() as ready:
                    if ready.connect_ex(client.getpeername()) == 0:
                        break
                assert proc.poll() is None
                time.sleep(.05)
            check(server, client, 'healthy', 1, b'', None)
            check(server, client, 'plain', 1, b'', b'')
            check(server, client, 'empty', 28, opt(), b'')
            check(server, client, 'dnssec', 1, opt(0x8000), opt(0x8000))
            cookie = opt(data=b'\0\x0a\0\x08abcdefgh')
            check(server, client, 'cookie', 1, cookie, cookie)
            check(server, client, 'txt', 16, b'', opt())
            check(server, client, 'cd', 1, b'', opt(), flags=0x110)
        finally:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == '__main__':
    main()
