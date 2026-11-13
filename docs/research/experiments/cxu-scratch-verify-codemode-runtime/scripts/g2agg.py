# python3 -I g2agg.py ARM -> aggregate of g2score lines for g2_<ARM>_S*/G*
import json, sys, subprocess, statistics as stt, os
V = '/tmp/cxu-scratch-verify-codemode-runtime'
arm = sys.argv[1]
runs = sorted(r for r in os.listdir(V + '/runs') if r.startswith('g2_' + arm + '_'))
out = subprocess.run(['python3', '-I', V + '/scripts/g2score.py'] + runs, capture_output=True, text=True).stdout
rows = [json.loads(l) for l in out.splitlines() if l.startswith('{')]
S = [r for r in rows if r['run'].split('_')[2].startswith('S')]; G = [r for r in rows if r['run'].split('_')[2].startswith('G')]
def ids(rs, f): return [r['run'].split('_')[2] for r in rs if f(r)]
print('arm', arm, 'S n', len(S), 'done', len([r for r in S if r['rc'] != '?']), 'rc0', len(ids(S, lambda r: r['rc'] == '0')))
print(' wf', len(ids(S, lambda r: r['wf'])), 'boot', len(ids(S, lambda r: r['boot'])))
print(' pragma1800000', ids(S, lambda r: r['pragma'] == 1800000), 'other', [(r['run'].split('_')[2], r['pragma']) for r in S if r['pragma'] != 1800000])
print(' yield_control', ids(S, lambda r: r['yc']))
print(' blocked(first wf cell completed)', ids(S, lambda r: r['initial'] == 'completed'), 'yielded', ids(S, lambda r: r['initial'] == 'yielded'))
print(' n_wf>1', [(r['run'].split('_')[2], r['n_wf']) for r in S if r['n_wf'] > 1])
print(' root send_message to children', [(r['run'].split('_')[2], r['msg_children']) for r in S if r['msg_children']])
print(' native fn calls', [(r['run'].split('_')[2], r['natives']) for r in S if r['natives']])
print(' default dir', ids(S, lambda r: r['dir'] == 'default'), 'custom', [(r['run'].split('_')[2], r['dir']) for r in S if r['dir'] not in ('default', None)])
print(' default dir moved/deleted', ids(S, lambda r: r['dir'] == 'default' and not r['rundir_left']), 'left', ids(S, lambda r: r['dir'] == 'default' and r['rundir_left']))
b = [r['root_in'] for r in S if r['initial'] == 'completed']; y = [r['root_in'] for r in S if r['initial'] == 'yielded']
print(' root_in blocked', sorted(b), 'median', stt.median(b) if b else None, '| yielded', sorted(y), 'median', stt.median(y) if y else None)
print(' children', sorted(r['children'] for r in S), 'median', stt.median([r['children'] for r in S]))
print(' calls_after (yielded)', [(r['run'].split('_')[2], r['calls_after']) for r in S if r['initial'] == 'yielded'])
print(' secs', sorted(float(r['secs']) for r in S if r['secs'] != '?'))
if G:
    print('G n', len(G), 'solo', ids(G, lambda r: not r['wf']), 'wf', [(r['run'].split('_')[2], r['children']) for r in G if r['wf']])
