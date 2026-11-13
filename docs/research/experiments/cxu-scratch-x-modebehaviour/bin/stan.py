# usage: python3 -I stan.py RUN...  steer/unsteered app-server runs: root timeline relative to turn start,
# workflow cell start/initial-response/end, root calls after the steer (waits + yield_time_ms, other tools),
# root requests and input tokens before/after the steer, BANANA + sub-agent count in the final answer.
import json, sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import an
X = an.X
for run in sys.argv[1:]:
    tm = json.load(open(f'{X}/runs/{run}/times.json'))
    t0, ts = tm['t_start'] * 1000, (tm['t_steer'] or 0) * 1000
    T = an.trace_dir(run)
    path, started, cell = {}, {}, {}
    pre = {'reqs': 0, 'in': 0}; post = {'reqs': 0, 'in': 0, 'calls': []}
    for l in open(os.path.join(T, 'trace.jsonl')):
        e = json.loads(l); p = e['payload']; t = p.get('type'); w = e['wall_time_unix_ms']
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'code_cell_started' and path.get(e.get('thread_id')) == '/root' and 'cxu.main(' in p.get('source_js', '') and not cell:
            cell = {'id': p['runtime_cell_id'], 'start': round((w - t0) / 1000, 1)}
        elif t == 'code_cell_initial_response' and cell and p.get('runtime_cell_id') == cell['id']:
            cell['initial'] = (p.get('status'), round((w - t0) / 1000, 1))
        elif t == 'code_cell_ended' and cell and p.get('runtime_cell_id') == cell['id']:
            cell['end'] = round((w - t0) / 1000, 1)
        elif t == 'inference_started': started[p['inference_call_id']] = p
        elif t == 'inference_completed':
            p0 = started.get(p['inference_call_id'])
            if not p0 or path.get(p0['thread_id']) != '/root': continue
            resp = json.load(open(os.path.join(T, p['response_payload']['path'])))
            n = (resp.get('token_usage') or {}).get('input_tokens') or 0
            seg = post if ts and w > ts else pre
            seg['reqs'] += 1; seg['in'] += n
            for it in resp.get('output_items') or []:
                if it.get('type') in ('custom_tool_call', 'function_call'):
                    a = it.get('input') if it.get('type') == 'custom_tool_call' else it.get('arguments')
                    c = it.get('name')
                    if c == 'wait':
                        try: c = 'wait(%s)' % json.loads(a).get('yield_time_ms')
                        except Exception: c = 'wait(?)'
                    if seg is post: post['calls'].append((round((w - t0) / 1000, 1), c))
                elif it.get('type') == 'message' and seg is post:
                    post['calls'].append((round((w - t0) / 1000, 1), 'message'))
    kids = sum(1 for v in path.values() if v not in (None, '/root'))
    fin = an.final_answer(run)
    nums = re.findall(r'(\d+)\s+(?:sub-?agents|workers|agents|children)', fin, re.I)
    print(json.dumps({'run': run, 'secs': round(tm['t_done'] - tm['t_start'], 1), 'completed': tm.get('completed'),
                      'steer_at': round((ts - t0) / 1000, 1) if ts else None, 'cell': cell, 'kids': kids,
                      'pre': pre, 'post': post, 'root_reqs': pre['reqs'] + post['reqs'], 'root_in': pre['in'] + post['in'],
                      'banana': 'BANANA' in fin, 'subagent_nums': nums, 'final_tail': fin[-400:]}))
