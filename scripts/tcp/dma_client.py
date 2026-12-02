#!/usr/bin/env python3
"""
宿主机侧 TCP 客户端：控制 pciefpga 上的 dma_scan_server
用法：
  dma_client.py ping
  dma_client.py probe 0x7a8a00580
  dma_client.py scan <start_hex> <end_hex> <step_hex> [--out results.csv]
"""
import socket, sys, argparse

DEFAULT_HOST = '166.111.238.97'
DEFAULT_PORT = 9900


def session(host, port, cmd, outfile=None):
    s = socket.create_connection((host, port), timeout=15)
    f = s.makefile('rwb', buffering=0)
    f.write((cmd + '\n').encode())
    fo = open(outfile, 'w') if outfile else None
    cmd_word = cmd.split()[0].upper()
    terminator = {'PING': 'PONG', 'PROBE': 'PROBE '}.get(cmd_word, None)
    try:
        for raw in f:
            ln = raw.decode(errors='replace').rstrip('\n')
            if fo and (ln.startswith('PROBE ') or ln.startswith('DONE ')
                       or (ln and ln[0] in '0123456789abcdef' and ',' in ln)):
                fo.write(ln + '\n')
            if not fo:
                print(ln, flush=True)
            if (terminator and ln.startswith(terminator)) or \
               ln.startswith(('DONE', 'ABORT', 'FATAL')):
                break
    finally:
        if fo:
            fo.close()
        s.close()


def session_list(host, port, addrs, outfile=None):
    """LIST 模式：一次连接发整个地址列表，服务端紧循环扫描并流式回传"""
    s = socket.create_connection((host, port), timeout=15)
    f = s.makefile('rwb', buffering=0)
    f.write(f"LIST {len(addrs)}\n".encode())
    for a in addrs:
        f.write((a + '\n').encode())
    fo = open(outfile, 'w') if outfile else None
    try:
        for raw in f:
            ln = raw.decode(errors='replace').rstrip('\n')
            if fo and (ln.startswith('DONE ') or (ln and ln[0] in '0123456789abcdef' and ',' in ln)):
                fo.write(ln + '\n')
            if not fo:
                print(ln, flush=True)
            if ln.startswith(('DONE', 'ABORT', 'FATAL')):
                break
    finally:
        if fo:
            fo.close()
        s.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['ping', 'probe', 'scan', 'blocks'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('--host', default=DEFAULT_HOST)
    ap.add_argument('--port', type=int, default=DEFAULT_PORT)
    ap.add_argument('--out')
    a = ap.parse_args()

    if a.cmd == 'ping':
        session(a.host, a.port, 'PING')
    elif a.cmd == 'probe':
        session(a.host, a.port, f"PROBE {a.args[0]}")
    elif a.cmd == 'scan':
        session(a.host, a.port, f"SCAN {a.args[0]} {a.args[1]} {a.args[2]}", a.out)
    elif a.cmd == 'blocks':
        addrs = [ln.strip() for ln in open(a.args[0]) if ln.strip()]
        session_list(a.host, a.port, addrs, a.out)


if __name__ == '__main__':
    main()
