#!/usr/bin/env python3
import json, os, sys, shutil, subprocess
REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
for p in ('test/live', 'test/harness', 'tools'): sys.path.insert(0, os.path.join(REPO, p))
import m1_live as L, mock_responses as M
B = sys.argv[1]
CELL = r'''
const q = (s) => "'" + String(s).replace(/'/g, "'\\''") + "'";
const path = '/tmp/cxu-scratch-m1/big.txt', CHUNK = 200000;
const o = [];
const size = 570002;
for (let off = 0, i = 0; off < size && i < 6; i++) {
  const r = await tools.exec_command({ cmd: 'f=' + q(path) + '; o=' + off + '; n=' + CHUNK + '; k=0\n' +
      'while [ $k -lt 3 ]; do b=$(tail -c +$((o+n+1)) "$f" | head -c 1 | od -An -tu1 | tr -d " \\n"); ' +
      '{ [ -n "$b" ] && [ "$b" -ge 128 ] && [ "$b" -lt 192 ]; } || break; n=$((n-1)); k=$((k+1)); done\n' +
      'printf %08d $n; tail -c +$((o+1)) "$f" | head -c $n; printf .', login: false, max_output_tokens: 200000 });
  const s = String(r.output);
  const n = parseInt(s.slice(0, 8), 10);
  o.push({ off, n, len: s.length, end: s.endsWith('.'), head: s.slice(0, 20), tail: JSON.stringify(s.slice(-30)), otc: r.original_token_count, exit: r.exit_code, keys: Object.keys(r) });
  if (!(n > 0)) break;
  off += n;
}
text(JSON.stringify(o));
'''
L.CELLS['probe'] = CELL
E = L.Env(B, 'probe-' + sys.argv[2])
open(L.X + '/big.txt', 'w', encoding='utf-8').write(L.BIG)
try:
    tid = E.thread(); E.turn(tid, 'probe', 120)
    out = E.mock.out.get('probe', '')
    print(out[:200])
    r = json.loads(out.split('Output:\n', 1)[-1].strip())
    for x in r: print(json.dumps(x, ensure_ascii=False))
finally:
    E.close()
