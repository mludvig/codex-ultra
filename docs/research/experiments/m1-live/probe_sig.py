#!/usr/bin/env python3
import json, os, sys, shutil, subprocess
REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
for p in ('test/live', 'test/harness', 'tools'): sys.path.insert(0, os.path.join(REPO, p))
import m1_live as L, mock_responses as M
B = sys.argv[1]
CELL = r'''
const r = await tools.exec_command({ cmd: 'grep -E "^Sig(Ign|Blk)" /proc/self/status; trap -p; yes | head -c 3; echo; echo rc=$?', login: false });
text(JSON.stringify(r));
'''
L.CELLS['probe'] = CELL
E = L.Env(B, 'probe-' + sys.argv[2])
open(L.X + '/big.txt', 'w', encoding='utf-8').write(L.BIG)
try:
    tid = E.thread(); E.turn(tid, 'probe', 120)
    out = E.mock.out.get('probe', '')
    print(out[:200])
    print(out)
finally:
    E.close()
