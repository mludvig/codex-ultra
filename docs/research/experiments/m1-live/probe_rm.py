#!/usr/bin/env python3
"""Which shell forms does Codex escalate for approval from a code-mode cell (workspace-write, on-request)?
usage: python3 -I probe_rm.py BIN LABEL"""
import json, os, sys
REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
for p in ('test/live', 'test/harness', 'tools'): sys.path.insert(0, os.path.join(REPO, p))
import m1_live as L
D = f'{L.X}/probe/rmfiles-{sys.argv[2]}'
C = {
    'plain': f'rm {D}/x1', 'force': f'rm -f {D}/x2', 'rf': f'rm -rf {D}/dd', 'dashdash': f'rm -- {D}/x3',
    'cat_rm': f'cat {D}/a >> {D}/b && rm {D}/x4', 'cat_rmf': f'cat {D}/a >> {D}/b && rm -f {D}/x5',
    'unlink': f'unlink {D}/x6', 'mv_f': f'mv -f {D}/x7 {D}/x7b', 'semi_rmf': f'true; rm -f {D}/x8',
    'cat_mv': f'cat {D}/a >> {D}/b && mv {D}/x9 {D}/x9b',
    # the runtime's rmCmd() (report 18): present and absent target
    'guard_rm': f'cat {D}/a >> {D}/b && {{ [ ! -e {D}/x10 ] || rm -- {D}/x10; }}', 'guard_missing': f'{{ [ ! -e {D}/nope ] || rm -- {D}/nope; }}',
}
setup = f'rm -rf {D}; mkdir -p {D}/dd && cd {D} && touch a b x1 x2 x3 x4 x5 x6 x7 x8 x9 x10'
os.system(setup)
L.CELLS['rm'] = ('const out = {};\nfor (const [k, cmd] of Object.entries(' + json.dumps(C) + ')) {\n'
                 '  try { const r = await tools.exec_command({ cmd, login: false }); out[k] = "ran exit=" + r.exit_code + " " + r.output.slice(0, 80); }\n'
                 '  catch (e) { out[k] = "threw: " + String(e).slice(0, 100); }\n}\ntext(JSON.stringify(out));')
E = L.Env(sys.argv[1], 'probe-rm-' + sys.argv[2])
try:
    tid = E.thread(); t, st = E.turn(tid, 'rm', 400)
    raw = E.mock.out.get('rm') or ''; out = json.loads(raw[raw.find('{'):] or '{}')
    left = sorted(os.listdir(D))
    for k, c in C.items():
        print(f'{k:9s} {out.get(k, "?")[:110]!s:112s} | {c}')
    print('files left:', left)
    print('reviewer requests:', len(E.mock.reviews))
    for r in E.mock.reviews: print('  ', r[-1][-90:] if isinstance(r, list) else r)
finally:
    E.close()
