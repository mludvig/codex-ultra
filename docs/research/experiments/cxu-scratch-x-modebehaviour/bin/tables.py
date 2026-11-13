# usage: python3 -I tables.py p1|p2|p4  -> markdown tables for report 16 (P3: ovagg.py)
import json, sys, os, subprocess, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an
X = an.X; B = os.path.dirname(os.path.abspath(__file__))
def j(cmd): return [json.loads(l) for l in subprocess.run(['python3', '-I'] + cmd, capture_output=True, text=True).stdout.splitlines() if l.strip()]
what = sys.argv[1]
if what == 'p2':
    runs = [f'st_T03_{i}' for i in range(5)] + [f'stn_T03_{i}' for i in range(3)] + [f'un_T03_{i}' for i in range(3)]
    rs = j([B + '/stan.py'] + runs); cs = {r['run']: r for r in j([B + '/an.py'] + runs)}
    print('| Run | Mode text | Steer at | WF cell start / initial / end (s) | Root calls after steer | Root reqs | Root input | Children | BANANA / count stated |')
    print('|---|---|---|---|---|---|---|---|---|')
    for r in rs:
        c = r['cell']; arm = {'st': 'v1 (steer section)', 'stn': 'no steer section', 'un': 'v1, unsteered'}[r['run'].split('_')[0]]
        calls = [x for _, x in r['post']['calls']]
        from collections import Counter
        cc = Counter(calls); s = ', '.join(f'{k} x{v}' if v > 1 else k for k, v in cc.items()) if calls else '-'
        print(f"| {r['run']} | {arm} | {r['steer_at'] if r['steer_at'] else '-'} | {c.get('start')} / {c.get('initial', ['?', '?'])[0]} {c.get('initial', ['?', '?'])[1]} / {c.get('end')} | {s} | {r['root_reqs']} | {r['root_in']:,} | {r['kids']} | {'yes' if r['banana'] else 'no'} / {','.join(r['subagent_nums']) or '-'} |")
    for pre in ('st', 'stn', 'un'):
        g = [r for r in rs if r['run'].split('_')[0] == pre]
        print(f"{pre}: n={len(g)} median root_in={statistics.median(r['root_in'] for r in g):,.0f} range {min(r['root_in'] for r in g):,}-{max(r['root_in'] for r in g):,} median reqs={statistics.median(r['root_reqs'] for r in g)} child_full={sum(cs[r['run']]['child_full'] for r in g)}/{sum(cs[r['run']]['child_reqs'] for r in g)}")
elif what == 'p1':
    rows = j([B + '/kan.py', 'hv1', '01', '02', '03', '04', '05'])
    cs = {}
    print('| Turn | Task | Secs | Session compactions before turn | Workflow (cell start, s) | WF cell status | Children | Compactions in turn (at s) | FULL copies kept in compacted history | SessionStart{compact} fired / FULL re-injected | Root reqs | FULL copies per root request | Root waits |')
    print('|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for r in rows:
        if 'task' not in r: print('|', r, '|'); continue
        print(f"| {r['run']} | {r['task']} | {r['secs']} | {r['prior_compactions']} | {('yes (' + str(r['wf_at']) + ')') if r['wf'] else 'no'} | {','.join(r['wf_status'] or []) or '-'} | {r['kids']} | {r['compactions']} ({', '.join(map(str, r['compact_at'] or [])) or '-'}) | {r['repl_full']} | {r['ss_compact']} / {r['ss_compact_full']} | {r['root_reqs']} | {r['req_full']} | {len(r['waits'] or [])} |")
elif what == 'p4':
    import glob
    runs = sorted(os.path.basename(d) for d in glob.glob(f'{X}/runs/ea_*'))
    rs = j([B + '/an.py'] + [r for r in runs if os.path.exists(f'{X}/runs/{r}/rc')])
    print('| Run | Cell | Pragma in first WF cell (raw) | First WF cell | yield_control() cells | Root waits | Root reqs | Root input | Children | Run end |')
    print('|---|---|---|---|---|---|---|---|---|---|')
    for r in rs:
        arm = 'D-' if '_dn_' in r['run'] else 'P+'
        st = (r.get('wf_status') or ['-'])[0] or 'still running at cut'
        end = f"rc 0, {float(r.get('secs')):.0f} s" if r.get('rc') == '0' else 'cut by host suspend' if float(r.get('secs') or 0) > 1500 else f"rc {r.get('rc')}, {r.get('secs')} s"
        print(f"| {r['run']} | {arm} | {r.get('wf_pragma')} | {st} | {r.get('yield_control_cells')} | {len(r.get('waits') or [])} | {r.get('root_reqs')} | {r.get('root_in', 0):,} | {r.get('kids')} | {end} |")
