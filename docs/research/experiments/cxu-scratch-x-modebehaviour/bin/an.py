# usage: python3 -I an.py RUN...  (RUN = dir under runs/) -> one JSON line per run
# From the largest rollout trace of the run: root requests (input tokens, FULL-mode-text presence and copy count,
# SPARSE presence), root exec cells (workflow = source contains `cxu.main(`; initial status), root tool calls,
# wait calls with yield_time_ms (None = tool default 10000), compaction protocol events, sub-agent threads,
# spawn calls, final answer (exec events.jsonl or app-server rpc.jsonl).
import json, sys, os, glob, re, collections
X = '/tmp/cxu-scratch-x-modebehaviour'
FULL = 'codex-ultra mode is ON'
SPARSE = 'codex-ultra mode is still ON'


def trace_dir(run):
    ds = glob.glob(f'{X}/runs/{run}/trace/trace-*')
    return max(ds, key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl'))) if ds else None


def final_answer(run):
    d = f'{X}/runs/{run}'
    final = ''
    if os.path.exists(d + '/events.jsonl'):
        for l in open(d + '/events.jsonl'):
            try: e = json.loads(l)
            except Exception: continue
            if e.get('type') == 'item.completed' and e['item'].get('type') == 'agent_message': final = e['item']['text']
    elif os.path.exists(d + '/rpc.jsonl'):
        tid = json.load(open(d + '/times.json')).get('thread') if os.path.exists(d + '/times.json') else None
        for l in open(d + '/rpc.jsonl'):
            m = json.loads(l)['m']
            if m.get('method') == 'item/completed':
                pr = m.get('params') or {}; it = pr.get('item') or {}
                if it.get('type') == 'agentMessage' and (tid is None or pr.get('threadId') == tid): final = it.get('text', '')
    return final


def analyze(run):
    T = trace_dir(run)
    r = {'run': run}
    for k in ('task', 'home', 'rc', 'secs'):
        p = f'{X}/runs/{run}/{k}'
        r[k] = open(p).read().strip() if os.path.exists(p) else None
    if not T:
        return r
    path, started = {}, {}
    cells, calls, reqs = {}, [], []
    proto = collections.Counter()
    spawns = 0
    child_reqs = child_full = child_in = 0
    for l in open(os.path.join(T, 'trace.jsonl')):
        e = json.loads(l); p = e['payload']; t = p.get('type')
        if t == 'thread_started':
            path[p['thread_id']] = p.get('agent_path')
        elif t == 'protocol_event_observed' and path.get(e.get('thread_id')) in ('/root', None):
            proto[p.get('event_type')] += 1
        elif t == 'tool_call_started' and (p.get('kind') or {}).get('type') == 'spawn_agent':
            spawns += 1
        elif t == 'code_cell_started' and path.get(e.get('thread_id')) == '/root':
            src = p.get('source_js', '')
            cells[p['runtime_cell_id']] = {'t0': e['wall_time_unix_ms'], 'wf': 'cxu.main(' in src, 'yc': 'yield_control' in src}
        elif t == 'code_cell_initial_response' and p.get('runtime_cell_id') in cells:
            c = cells[p['runtime_cell_id']]; c['status'] = p.get('status'); c['ms'] = e['wall_time_unix_ms'] - c['t0']
        elif t == 'inference_started':
            started[p['inference_call_id']] = p
        elif t == 'inference_completed':
            p0 = started.get(p['inference_call_id'])
            if p0 and path.get(p0['thread_id']) not in (None, '/root'):
                child_reqs += 1
                try:
                    cresp = json.load(open(os.path.join(T, p['response_payload']['path'])))
                    child_in += (cresp.get('token_usage') or {}).get('input_tokens') or 0
                except Exception:
                    pass
                try:
                    creq = json.load(open(os.path.join(T, p0['request_payload']['path'])))
                    if FULL in json.dumps(creq.get('input')): child_full += 1
                except Exception:
                    pass
                continue
            if not p0 or path.get(p0['thread_id']) != '/root': continue
            q = {'t': e['wall_time_unix_ms']}
            try:
                req = json.load(open(os.path.join(T, p0['request_payload']['path'])))
                inp = req.get('input') or []
                q['full'] = sum(json.dumps(it).count(FULL) for it in inp)
                q['sparse'] = sum(json.dumps(it).count(SPARSE) for it in inp)
                q['n_items'] = len(inp)
            except Exception as ex:
                q['err'] = str(ex)
            try:
                resp = json.load(open(os.path.join(T, p['response_payload']['path'])))
                q['in'] = (resp.get('token_usage') or {}).get('input_tokens') or 0
                for it in resp.get('output_items') or []:
                    if it.get('type') == 'custom_tool_call': calls.append((it.get('name'), it.get('input', '')))
                    elif it.get('type') == 'function_call': calls.append((it.get('name'), it.get('arguments', '')))
            except Exception:
                q['in'] = 0
            reqs.append(q)
    waits = []
    wf_pragma = []
    for n, a in calls:
        if n == 'exec' and 'cxu.main(' in (a or ''):
            m = re.search(r'"yield_time_ms"\s*:\s*(\d+)', a.split('\n', 1)[0]) if a.lstrip().startswith('// @exec') else None
            wf_pragma.append(int(m.group(1)) if m else None)
    for n, a in calls:
        if n == 'wait':
            try: waits.append(json.loads(a).get('yield_time_ms'))
            except Exception: waits.append('?')
    r.update({
        'root_reqs': len(reqs), 'root_in': sum(q.get('in', 0) for q in reqs),
        'req_full': [q.get('full') for q in reqs], 'req_sparse': [q.get('sparse') for q in reqs],
        'cells': len(cells), 'wf_cells': sum(c['wf'] for c in cells.values()),
        'wf_status': [c.get('status') for c in cells.values() if c['wf']],
        'yield_control_cells': sum(c['yc'] for c in cells.values()), 'wf_pragma': wf_pragma,
        'wf_t0': min([c['t0'] for c in cells.values() if c['wf']] or [None], key=lambda v: v or 0),
        'calls': collections.Counter(n for n, _ in calls), 'waits': waits,
        'kids': sum(1 for v in path.values() if v not in (None, '/root')), 'spawns': spawns, 'child_reqs': child_reqs, 'child_full': child_full, 'child_in': child_in,
        'compact_events': {k: v for k, v in proto.items() if 'compact' in (k or '')},
        'final': final_answer(run)[:3000],
    })
    wfp = f'{X}/runs/{run}/wf.json'
    if os.path.exists(wfp): r['wf_detected'] = json.load(open(wfp))
    return r


if __name__ == '__main__':
    for run in sys.argv[1:]:
        print(json.dumps(analyze(run), default=str))
