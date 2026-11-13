# usage: python3 -I steer_an.py LABEL...  -> per steer run: cell start, steer time, initial response status/time, later root
# requests (relative s), root tool calls, final answer contains BANANA / steer-cell-done
import json, sys, os, glob
C = '/tmp/cxu-scratch-critic2'
for lab in sys.argv[1:]:
    R = f'{C}/runs/steer_{lab}'; tm = json.load(open(R + '/times.json'))
    T = max(glob.glob(R + '/trace/trace-*'), key=lambda d: os.path.getsize(d + '/trace.jsonl'))
    path, st, cell0, out, reqs, calls = {}, {}, None, [], [], []
    for l in open(T + '/trace.jsonl'):
        e = json.loads(l); p = e['payload']; t = p.get('type'); w = e['wall_time_unix_ms'] / 1000
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        if path.get(e.get('thread_id')) != '/root' and t not in ('inference_completed',): continue
        if t == 'code_cell_started': cell0 = cell0 or w; out.append(('cell_started', p['runtime_cell_id'], round(w - tm['t_start'], 1)))
        if t in ('code_cell_initial_response', 'code_cell_ended'): out.append((t, p['runtime_cell_id'], p.get('status'), round(w - tm['t_start'], 1)))
        if t == 'inference_started': st[p['inference_call_id']] = p; reqs.append(round(w - tm['t_start'], 1))
        if t == 'inference_completed' and p['inference_call_id'] in st:
            r = json.load(open(T + '/' + p['response_payload']['path']))
            for it in r.get('output_items') or []:
                if it.get('type') in ('custom_tool_call', 'function_call'): calls.append((it.get('name'), round(w - tm['t_start'], 1)))
    final = ''
    for l in open(R + '/rpc.jsonl'):
        m = json.loads(l)['m']
        if m.get('method') == 'item/completed' and m['params'].get('threadId') == tm['thread'] and m['params']['item'].get('type') == 'agentMessage': final = m['params']['item']['text']
    print(json.dumps({'run': lab, 'steer_at': round(tm['t_steer'] - tm['t_start'], 1), 'done_at': round(tm['t_done'] - tm['t_start'], 1),
                      'cells': out, 'root_reqs_at': reqs, 'root_calls': calls, 'BANANA': 'BANANA' in final,
                      'cell_done_text': 'steer-cell-done' in final, 'final': final[:160]}))
