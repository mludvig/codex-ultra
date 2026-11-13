# usage: python3 -I kscore.py RUN...  (g2K_<arm><idx>_t<k>) -> per turn: root compactions, mode-text presence in the
# first root request of the turn (input items vs tool descriptions), FINAL_ANSWER items carried in, plus score.py fields.
import json, sys, os, glob, importlib.util
S = '/tmp/cxu-scratch-codemode-runtime'
spec = importlib.util.spec_from_file_location('score', S + '/g2/score.py'); sc = importlib.util.module_from_spec(spec); spec.loader.exec_module(sc)
MARK = 'codex-ultra mode is ON'
for run in sys.argv[1:]:
    T = max(glob.glob(f'{S}/runs/{run}/trace/trace-*'), key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
    path, first, ncomp, nreq = {}, None, 0, 0
    for e in ev:
        p = e['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'compaction_request_started' and path.get(p['thread_id']) == '/root': ncomp += 1
        elif t == 'inference_started' and path.get(p['thread_id']) == '/root':
            nreq += 1
            if first is None: first = json.load(open(os.path.join(T, p['request_payload']['path'])))
    inp = first.get('input', []) if first else []
    in_items = [it for it in inp if MARK in json.dumps(it)]
    in_tools = MARK in json.dumps(first.get('tools', [])) if first else False
    fa = sum(1 for it in inp if it.get('type') == 'agent_message' and 'FINAL_ANSWER' in json.dumps(it))
    comp_items = sum(1 for it in inp if it.get('type') in ('compaction', 'compaction_summary') or 'summary' in str(it.get('type')))
    users = [''.join(c.get('text', '') for c in it.get('content') or [] if isinstance(c, dict))[:60] for it in inp if it.get('role') == 'user']
    r = sc.score(run)
    print(json.dumps({'run': run, 'task': open(f'{S}/runs/{run}/task').read().strip() if os.path.exists(f'{S}/runs/{run}/task') else None,
                      'root_reqs': nreq, 'root_compactions_this_turn': ncomp, 'first_req_items': len(inp), 'first_req_compaction_items': comp_items,
                      'mode_in_input_items': [(it.get('type'), it.get('role')) for it in in_items], 'mode_in_tools': in_tools,
                      'final_answer_items_carried': fa, 'n_user_msgs': len(users),
                      **{k: r[k] for k in ('wf_cells', 'boot', 'agents_started', 'child_threads', 'out_files', 'pre_wf_calls', 'pre_wf_names', 'native_spawn_calls', 'skill_read', 'final_chars', 'yield_ms', 'journal_dirs')}}))
