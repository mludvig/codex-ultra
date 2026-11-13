#!/usr/bin/env python3
"""What happens to a code-mode cell that outlives its turn?

probe_m2 showed that a UPS-blocked steer ends the root turn with the cell still yielded, and that the cell's
next exec_command ran only when the next turn began (that turn ran a cell of its own). Here the cell calls
exec_command once a second for 45 s; each call appends `i js_ms sh_ms` to a trace file (js_ms: when the cell
made the call; sh_ms: when the shell ran it, both relative to the cell start).

The root turn ends early in one of three ways:
  blocked    the steer `ultra status` is blocked by the plugin UPS hook
  no_wait    the steer `PROBE-STEER` passes; the mock acks it and ends the turn without waiting on the cell
  interrupt  turn/interrupt (Esc)
Then: T2 at 12 s a plain reply, T3 at 24 s a turn that runs a trivial cell, T4 at 36 s a plain reply.
Two more no_wait variants replace T2: `rewait` calls `wait` on cell 1 (yield 5 s), `terminate` calls
`wait {terminate: true}` on it.
A gap between js_ms and sh_ms shows a stalled call; what ends the gap shows what services it.

usage: python3 -I probe_stall.py BIN [BIN ...]   -> JSON lines on stdout, logs under /tmp/cxu-scratch-m2/stall/
"""
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe_m2 as P  # noqa: E402

X = '/tmp/cxu-scratch-m2/stall'
TURNS = ((12, 'PROBE-T2'), (24, 'PROBE-T3-CELL'), (36, 'PROBE-T4'))
T2 = {'rewait': 'PROBE-T2-WAIT', 'terminate': 'PROBE-T2-TERM'}

LOOP_JS = r'''const t0 = Date.now(); const sleep = (ms) => new Promise((r) => setTimeout(r, ms)); let err = '';
for (let i = 0; i < 45; i++) {
  const js = Date.now() - t0;
  const r = await tools.exec_command({ cmd: `echo ${i} ${js} $(( $(date +%s%3N) - ${t0} )) ${err.length} >> TRACE`, login: false })
    .catch((e) => ({ err: String(e) }));
  err = r.err || '';
  await sleep(1000);
}
text('LOOP-DONE');'''


class Mock(P.Mock):
    def __init__(self, base, trace):
        self.trace = trace
        super().__init__(base)

    def _script(self, req):
        u, outs = P.after_last(req, lambda t: 'PROBE-' in t)
        if not u:
            return 'other', P.M.msg('OK')
        if 'PROBE-LOOP' in u:
            return 'root:loop', P.M.custom(LOOP_JS.replace('TRACE', self.trace)) if not outs else P.M.msg('LOOP-TURN-END')
        if 'PROBE-STEER' in u:
            return 'root:steer', P.M.msg('STEER-ACK, not waiting')
        if 'PROBE-T2-WAIT' in u or 'PROBE-T2-TERM' in u:
            if outs:
                self.wait_out = [o.get('output') for o in outs]
                return 'root:t2wait', P.M.msg('T2-WAIT-DONE')
            args = {'cell_id': '1', 'yield_time_ms': 5000} if 'WAIT' in u else {'cell_id': '1', 'terminate': True}
            return 'root:t2wait', P.M.func('wait', args)
        if 'PROBE-T3-CELL' in u:
            return 'root:t3', P.M.custom("text('T3-CELL')") if not outs else P.M.msg('T3-DONE')
        return 'root:' + u.split()[0], P.M.msg('DONE')


def variant(binary, base, name, steer_text):
    """steer_text None: end T1 with turn/interrupt instead of a steer."""
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    trace = base + '/trace.txt'
    mock = Mock(base, trace)
    mock.wait_out = None
    catalog = P.scratch.dump_catalog(binary, base + '/catalog.json')
    home, work, log, _, _ = P.build(binary, base + '/t', mock.m.port, catalog, trust=True)
    s = P.appserver.AppServer(binary, home, work, base + '/t/rpc', env={'CXU_MOCK_KEY': 'mock', 'XDG_DATA_HOME': base + '/xdg'})
    tid = s.rpc('thread/start', {'cwd': work, 'sandbox': 'workspace-write', 'approvalPolicy': 'on-request'})['thread']['id']
    t0 = time.time()
    turn = s.turn_start(tid, 'PROBE-LOOP')
    time.sleep(2.5)
    marks = {'steer': round(time.time() - t0, 1)}
    if steer_text is None:
        s.turn_interrupt(tid, turn)
    else:
        s.turn_steer(tid, turn, steer_text)
    marks['t1_status'] = s.wait_turn(tid, turn, 60).get('status')
    marks['t1_end'] = round(time.time() - t0, 1)
    for at, text in ((at, T2.get(name, text) if at == 12 else text) for at, text in TURNS):
        time.sleep(max(0, t0 + at - time.time()))
        marks[text] = [round(time.time() - t0, 1)]
        st = s.wait_turn(tid, s.turn_start(tid, text), 60).get('status')
        marks[text] += [round(time.time() - t0, 1), st]
    time.sleep(max(0, t0 + 50 - time.time()))
    s.close()
    mock.m.stop()
    rows = [list(map(int, x.split())) for x in open(trace)] if os.path.exists(trace) else []
    # times relative to the probe's t0, not the cell's: shift by the cell's start (first call has js ~0)
    shift = None
    if rows:
        first_req = next(r['t'] for r in mock.reqs if r['role'] == 'root:loop')
        shift = round(first_req - t0, 1)
    return {'variant': name, 'marks': marks, 'cell_start_approx_s': shift, 'wait_out': mock.wait_out,
            'trace': [(i, js, sh, e) for i, js, sh, e in rows], 'roles': [r['role'] for r in mock.reqs]}


if __name__ == '__main__':
    for i, b in enumerate(sys.argv[1:]):
        ver = subprocess.run([b, '--version'], capture_output=True, text=True).stdout.strip()
        only = os.environ.get('VARIANTS', 'no_wait,blocked,interrupt,rewait,terminate').split(',')
        steer = {'no_wait': 'PROBE-STEER', 'blocked': 'ultra status', 'interrupt': None, 'rewait': 'PROBE-STEER', 'terminate': 'PROBE-STEER'}
        for name in only:
            text = steer[name]
            print(json.dumps(dict(bin=ver, **variant(b, f'{X}/{i}-{name}', name, text))), flush=True)
