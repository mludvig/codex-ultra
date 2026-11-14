#!/usr/bin/env python3
"""PostToolUse calls per minute while a workflow waits on one long child (the agentmemory cost question, PLAN §7).

m2_live's runs are short, so all their polls fall in the runtime's first band (500 ms for 10 s after a spawn).
Here one child sleeps 150 s; the home's matcher-less PostToolUse stand-in logs each call, and the calls are
bucketed by time since the child started: [0, 10), [10, 60) and [60, 150) s.

usage: python3 -I probe_post_rate.py BIN [BIN ...]   -> one JSON line per binary
"""
import json
import os
import subprocess
import sys
import time

REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'test', 'live'))
import m2_live as T  # noqa: E402

T.WF['rate'] = ['r0 SLEEP=150']
BANDS = [(0, 10), (10, 60), (60, 150)]


def probe(binary, i):
    ver = subprocess.run([binary, '--version'], capture_output=True, text=True).stdout.strip()
    E = T.Env(binary, f'rate-{i}')
    try:
        tid = E.thread()
        E.toggle(tid, 'ultra on')
        t0 = time.time()
        tu = E.ask(tid, 'rate', 240)
        post = [p for p in T.L.jsonl(E.post) if p['t'] >= t0]
        start = next(int(ln.split()[1]) / 1000 for ln in open(E.base + '/conc.log') if ln.startswith('start '))
        res = {'bin': ver, 'turn': tu.get('status'), 'run': T.brief(E.mock.out.get('rate')).get('status')}
        for a, b in BANDS:
            by = {}
            for p in post:
                if a <= p['t'] - start < b:
                    k = ('child:' if p['agent'] else 'root:') + p['tool']
                    by[k] = by.get(k, 0) + 1
            res[f'{a}-{b}s'] = {'calls': by, 'root_per_min': round(sum(v for k, v in by.items() if k.startswith('root:')) * 60 / (b - a), 1)}
        return res
    finally:
        E.close()


if __name__ == '__main__':
    for i, b in enumerate(sys.argv[1:]):
        print(json.dumps(probe(b, i)), flush=True)
