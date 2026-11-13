# usage: python3 -I ovagg.py  -> over-trigger table: workflow-start rate per mode version x prompt class,
# Wilson 95% CI. A run "started a workflow" if run1.py's kill-on-detect saw a root exec cell containing
# `cxu.main(` or any non-root thread (wf.json non-null); cross-checked against a full re-scan (an.py).
import json, sys, os, glob, math, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an
X = an.X
def wilson(k, n, z=1.96):
    if n == 0: return (0, 0)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)
rows = collections.defaultdict(list); per = collections.defaultdict(list)
for d in sorted(glob.glob(f'{X}/runs/ov*_*') + glob.glob(f'{X}/runs/ho*_*')):
    run = os.path.basename(d)
    if not os.path.exists(d + '/rc'): continue
    pre = run.split('_')[0]; ver = 'v' + pre[2]; task = open(d + '/task').read().strip()
    cls = ('borderline' if task[0] in 'BH' else 'substantive') + ('-heldout' if pre.startswith('ho') else '')
    wf = json.load(open(d + '/wf.json'))
    r = an.analyze(run)
    rescan = (r.get('wf_cells', 0) > 0) or (r.get('kids', 0) > 0)
    started = wf is not None
    if started != rescan: print('MISMATCH', run, wf, r.get('wf_cells'), r.get('kids'))
    rows[(ver, cls)].append(started); per[(ver, task)].append(started)
    if '-v' in sys.argv and (cls.startswith('borderline') or not started):
        print(run, 'WF' if started else 'solo', r.get('secs'), (r.get('final') or '').replace('\n', ' ')[:150])
for (ver, cls), v in sorted(rows.items()):
    k, n = sum(v), len(v); lo, hi = wilson(k, n)
    print(f'{ver} {cls:12s} {k}/{n} = {k/n:.0%}  Wilson95 [{lo:.0%}, {hi:.0%}]')
print('per prompt:', ' '.join(f'{v}:{t}={sum(x)}/{len(x)}' for (v, t), x in sorted(per.items()) if t[0] in 'BHG'))
