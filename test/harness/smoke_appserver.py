#!/usr/bin/env python3
"""Smoke test for appserver.py against a mock model: a plain turn, a steer during a cell, an interrupt.

usage: python3 -I test/harness/smoke_appserver.py --bin PATH [--bin PATH ...]
Mechanics only (the mock plays the model). Exit 0 if every case passes on every binary.
"""
import argparse
import os
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
import appserver  # noqa: E402
import mock_responses as M  # noqa: E402
import scratch  # noqa: E402

X = '/tmp/cxu-scratch-smoke'
seen = {k: threading.Event() for k in ('steer', 'int')}


def script(req, raw):
    k = M.tool_outputs(req)
    if 'CXU-SMOKE-PLAIN' in raw:
        return 'plain', M.msg('PLAIN-OK')
    if 'CXU-SMOKE-STEER' in raw:
        seen['steer'].set()
        if 'CXU-STEER-TEXT' in raw:
            return 'steer', M.msg('SAW-STEER')
        return 'steer', (M.custom("await new Promise(r => setTimeout(r, 8000)); text('CELL-DONE');") if k == 0
                         else M.msg('NO-STEER'))
    if 'CXU-SMOKE-INT' in raw:
        seen['int'].set()
        return 'int', (M.custom("await new Promise(r => setTimeout(r, 60000)); text('NOT-INTERRUPTED');") if k == 0
                       else M.msg('INT-AFTER-CELL'))
    return 'other', M.msg('OK')


def run(binary, label):
    base = f'{X}/{label}'
    shutil.rmtree(base, ignore_errors=True)
    work = f'{base}/w'
    os.makedirs(work)
    subprocess.run(['git', 'init', '-q', work], check=True)
    for e in seen.values():
        e.clear()
    mock = M.MockModel(f'{base}/mock', script).start()
    home = scratch.make_home(f'{base}/home', mock_port=mock.port, catalog=scratch.dump_catalog(binary, f'{base}/catalog.json'),
                             trusted_dirs=[work])
    srv = appserver.AppServer(binary, home, work, f'{base}/rpc', env={'CXU_MOCK_KEY': 'mock'})
    res = {}
    try:
        tid = srv.thread_start(work)
        turn = srv.turn_start(tid, 'CXU-SMOKE-PLAIN')
        t = srv.wait_turn(tid, turn, 60)
        res['plain'] = (t.get('status') == 'completed' and srv.agent_messages(tid) == ['PLAIN-OK'],
                        f'status={t.get("status")} messages={srv.agent_messages(tid)}')

        tid = srv.thread_start(work)
        turn = srv.turn_start(tid, 'CXU-SMOKE-STEER')
        assert seen['steer'].wait(30)
        time.sleep(1.5)
        srv.turn_steer(tid, turn, 'CXU-STEER-TEXT')
        t = srv.wait_turn(tid, turn, 60)
        res['steer'] = (t.get('status') == 'completed' and srv.agent_messages(tid)[-1:] == ['SAW-STEER'],
                        f'status={t.get("status")} messages={srv.agent_messages(tid)}')

        tid = srv.thread_start(work)
        turn = srv.turn_start(tid, 'CXU-SMOKE-INT')
        assert seen['int'].wait(30)
        time.sleep(1.5)
        t0 = time.monotonic()
        srv.turn_interrupt(tid, turn)
        t = srv.wait_turn(tid, turn, 30)
        res['interrupt'] = (t.get('status') == 'interrupted', f'status={t.get("status")} after '
                            f'{time.monotonic() - t0:.1f}s; messages={srv.agent_messages(tid)}')
    finally:
        rc = srv.close()
        mock.stop()
    res['exit'] = (rc is not None, f'app-server exit code {rc}')
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bin', action='append', required=True)
    a = ap.parse_args()
    all_ok = True
    for i, b in enumerate(a.bin):
        v = subprocess.run([b, '--version'], capture_output=True, text=True).stdout.strip()
        res = run(b, f'{v.split()[-1]}-{i}')
        print(f'== {v} ({b})')
        for k, (ok, detail) in res.items():
            all_ok &= ok
            print(f'  {"PASS" if ok else "FAIL"}  {k:10s} {detail}')
    print('ALL PASS' if all_ok else 'FAILURES')
    return 0 if all_ok else 1


if __name__ == '__main__':
    sys.exit(main())
