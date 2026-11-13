# usage: python3 -I kagg.py -> per arm: compaction-session turns (g2K_*), first turn vs later turns (post-compaction), with n.
import json, os, sys, subprocess, statistics, collections
S = '/tmp/cxu-scratch-codemode-runtime'; D = S + '/g2'
runs = sorted(r for r in os.listdir(S + '/runs') if r.startswith('g2K_') and os.path.exists(f'{S}/runs/{r}/rc'))
ks = {d['run']: d for d in map(json.loads, subprocess.run([sys.executable, '-I', D + '/kscore.py', *runs], capture_output=True, text=True).stdout.splitlines())}
sv = {d['run']: d for d in map(json.loads, subprocess.run([sys.executable, '-I', D + '/ksurv.py', *runs], capture_output=True, text=True).stdout.splitlines())}
yc = {d['run']: d for d in map(json.loads, subprocess.run([sys.executable, '-I', D + '/yieldcheck.py', *runs], capture_output=True, text=True).stdout.splitlines())}
rc = {r: open(f'{S}/runs/{r}/rc').read().strip() for r in runs}
print('arm\tturns\tsessions\trc!=0\tturn1:wf/n\tturns2+:wf/n\tbootB\tnative\tcompactions_total\tcompactions_per_turn[min-max]\treqs_after_compaction\tmark_nowhere\tmode_channel\tskill_read_turns\tblocked\tpragma1000\tFA_carried_in')
for a in ['bS', 'bA', 'bD', 'dC']:
    R = [r for r in runs if r.startswith(f'g2K_{a}')]
    t1 = [r for r in R if r.endswith('_t1')]; tl = [r for r in R if not r.endswith('_t1')]
    wf = lambda rs: f"{sum(1 for r in rs if ks[r]['wf_cells'] > 0)}/{len(rs)}"
    comp = [ks[r]['root_compactions_this_turn'] for r in R]
    ch = collections.Counter(('tools' if ks[r]['mode_in_tools'] else '') + ','.join(sorted(set(f'{t}/{ro}' for t, ro in ks[r]['mode_in_input_items']))) for r in R)
    print('\t'.join(str(x) for x in [a, len(R), len(set(r.split('_t')[0] for r in R)), [r for r in R if rc[r] != '0'], wf(t1), wf(tl),
        sum(1 for r in R if ks[r]['boot'] == 'b'), sum(ks[r]['native_spawn_calls'] for r in R), sum(comp), f'[{min(comp)}-{max(comp)}]',
        sum(sv[r]['reqs_after_a_compaction'] for r in R), sum(sv[r]['mark_nowhere'] for r in R), dict(ch), sum(1 for r in R if ks[r]['skill_read']),
        sum(1 for r in R if yc[r].get('status') == 'completed'), sum(1 for r in R if ks[r]['yield_ms'] == 1000), sum(ks[r]['final_answer_items_carried'] for r in R)]))
for r in runs:
    k = ks[r]; print(r, k['task'], 'rc', rc[r], 'comp', k['root_compactions_this_turn'], 'wf', k['wf_cells'], k['boot'], 'kids', k['child_threads'], 'y', k['yield_ms'], yc[r].get('status'), 'mark_nowhere', sv[r]['mark_nowhere'], '/', sv[r]['root_reqs'])
