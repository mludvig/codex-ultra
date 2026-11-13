import sys, json, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tr
V = '/tmp/cxu-scratch-verify-codemode-runtime'
for run in sys.argv[1:]:
    rd = os.path.join(V, 'runs', run)
    s = tr.summarize(rd)
    T, ev = tr.load(rd)
    paths = set(e['payload'].get('agent_path') for e in ev if e['payload'].get('type') == 'thread_started')
    deep = [p for p in paths if p and p.count('/') >= 3]
    print(run, 'natives', json.dumps(s['natives'])[:300], 'deep', deep[:4], 'nthreads', len(paths))
