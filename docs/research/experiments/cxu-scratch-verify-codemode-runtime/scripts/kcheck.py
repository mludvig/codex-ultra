# python3 -I kcheck.py RUN... -> per compaction-session turn: root compactions, mode marker survival, FINAL_ANSWER carry/drop
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tr
V = '/tmp/cxu-scratch-verify-codemode-runtime'; MARK = 'codex-ultra mode is ON'
def fas(req):
    return [json.dumps(it)[:400] for it in req.get('input', []) if it.get('type') == 'agent_message' and 'Message Type: FINAL_ANSWER' in json.dumps(it)]
for run in sys.argv[1:]:
    rd = os.path.join(V, 'runs', run); T, ev = tr.load(rd)
    path = {}; ncomp = 0; nreq = 0; post = 0; nowhere = 0; last = None; pending_comp = False
    fa_before_after = []; first_fa = None
    for e in ev:
        p = e['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'compaction_request_started' and path.get(p['thread_id']) == '/root':
            ncomp += 1; pending_comp = True
        elif t == 'inference_started' and path.get(p['thread_id']) == '/root':
            req = tr.jl(T, p['request_payload']['path']) or {}
            nreq += 1; post += ncomp > 0
            if MARK not in json.dumps(req.get('input', [])) and MARK not in json.dumps(req.get('tools', [])): nowhere += 1
            cur = fas(req)
            if first_fa is None: first_fa = len(cur)
            if pending_comp and last is not None:
                kept = sum(1 for x in fas(last) if x in cur)
                fa_before_after.append((len(fas(last)), kept))
            pending_comp = False; last = req
    task = open(os.path.join(rd, 'task')).read().strip() if os.path.exists(os.path.join(rd, 'task')) else None
    rc = open(os.path.join(rd, 'rc')).read().strip() if os.path.exists(os.path.join(rd, 'rc')) else '?'
    print(json.dumps(dict(run=run, task=task, rc=rc, root_reqs=nreq, root_compactions=ncomp, reqs_after_comp=post, mark_nowhere=nowhere,
                          fa_in_first_req=first_fa, fa_before_vs_kept_per_comp=[x for x in fa_before_after if x[0]][:8])))
