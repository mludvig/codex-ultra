# usage: python3 -I kan.py HOME IDX...  compaction sessions K<IDX>_t<k>: per turn, task, workflow started,
# compactions (rollout `compacted` items, split by task_started), whether the compacted replacement history
# kept the FULL mode text, SessionStart{compact} hook firings + FULL re-injections (hook log, by time),
# FULL / SPARSE copies in each root request of the turn, root requests, children, secs.
import json, sys, os, glob, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an
X = an.X
home = sys.argv[1]
H = f'{X}/homes/{home}'
hook = [json.loads(l) for l in open(H + '/hooklog.jsonl')]
def ts(s): return datetime.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
for idx in sys.argv[2:]:
    if not os.path.exists(f'{X}/runs/K{idx}_t1/tid'):
        print(json.dumps({'session': idx, 'status': 'turn 1 running'})); continue
    tid = open(f'{X}/runs/K{idx}_t1/tid').read().strip()
    f = glob.glob(f'{H}/sessions/*/*/*/rollout-*{tid}.jsonl')[0]
    turns = []
    for l in open(f):
        e = json.loads(l); p = e.get('payload') if isinstance(e.get('payload'), dict) else {}
        if e.get('type') == 'event_msg' and p.get('type') == 'task_started':
            turns.append({'t0': ts(e['timestamp']), 'compacted': 0, 'repl_full': [], 'at': []})
        elif e.get('type') == 'compacted' and turns:
            turns[-1]['compacted'] += 1
            turns[-1]['repl_full'].append(json.dumps(p.get('replacement_history')).count(an.FULL))
            turns[-1]['at'].append(round(ts(e['timestamp']) - turns[-1]['t0']))
    hs = [h for h in hook if h['sid'] == tid and h['ev'] == 'SessionStart' and h['src'] == 'compact']
    k = 0; prior = 0
    while os.path.exists(f'{X}/runs/K{idx}_t{k+1}'):
        k += 1; run = f'K{idx}_t{k}'
        if not os.path.exists(f'{X}/runs/{run}/rc'):
            print(json.dumps({'run': run, 'status': 'running'})); continue
        r = an.analyze(run)
        tw = turns[k - 1] if k - 1 < len(turns) else {}
        t1 = turns[k]['t0'] if k < len(turns) else 1e12
        ssc = [h for h in hs if tw and tw['t0'] <= h['t'] < t1]
        print(json.dumps({'run': run, 'task': r.get('task'), 'secs': r.get('secs'), 'rc': r.get('rc'),
                          'wf': r.get('wf_cells', 0) > 0, 'wf_status': r.get('wf_status'), 'kids': r.get('kids'),
                          'compactions': tw.get('compacted'), 'compact_at': tw.get('at'), 'prior_compactions': prior, 'wf_at': round(r['wf_t0'] / 1000 - tw['t0']) if r.get('wf_t0') and tw else None, 'repl_full': tw.get('repl_full'),
                          'ss_compact': len(ssc), 'ss_compact_full': sum(1 for h in ssc if h['action'] == 'full' and h['ctx_chars'] > 4000),
                          'root_reqs': r.get('root_reqs'), 'req_full': r.get('req_full'), 'req_sparse': r.get('req_sparse'),
                          'waits': r.get('waits'), 'yc': r.get('yield_control_cells'), 'final_head': (r.get('final') or '')[:120]}))
        prior += tw.get('compacted') or 0
