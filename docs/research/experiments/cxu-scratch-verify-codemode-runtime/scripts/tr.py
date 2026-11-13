# Trace analyzer.  python3 -I tr.py RUNDIR   -> JSON summary
import json, sys, os, glob, re
def load(run):
    root = os.path.join(run, 'trace')
    dirs = glob.glob(os.path.join(root, 'trace-*'))
    T = max(dirs, key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
    return T, ev
def jl(T, p):
    try: return json.load(open(os.path.join(T, p)))
    except Exception: return None
def summarize(run):
    T, ev = load(run)
    path, st = {}, {}
    rootinf, cells, natives, pragmas, childinf = [], {}, [], [], []
    keys = set()
    for e in ev:
        p = e['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'inference_started': st[p['inference_call_id']] = p
        elif t == 'inference_completed':
            p0 = st.get(p['inference_call_id'])
            if not p0: continue
            isroot = path.get(p0['thread_id']) == '/root'
            resp = jl(T, p['response_payload']['path']) or {}
            req = jl(T, p0['request_payload']['path']) or {}
            keys.add(req.get('prompt_cache_key'))
            u = resp.get('token_usage') or {}
            row = dict(thread=path.get(p0['thread_id']), inp=u.get('input_tokens'), cached=u.get('cached_input_tokens'), out=u.get('output_tokens'),
                       n_items=len(req.get('input', [])), wall=e['wall_time_unix_ms'], req=p0['request_payload']['path'])
            fa = [it for it in req.get('input', []) if it.get('type') in ('agent_message','message') and 'Message Type: FINAL_ANSWER' in json.dumps(it)]
            row['fa'] = len(fa)
            row['fa_chars'] = sum(len(json.dumps(it)) for it in fa)
            if isroot:
                for it in resp.get('output_items', []):
                    if it.get('type') == 'custom_tool_call' and it.get('name') == 'exec':
                        m = re.match(r'\s*//\s*@exec:\s*(\{.*?\})', it.get('input', ''))
                        pragmas.append(json.loads(m.group(1)) if m else None)
                    if it.get('type') == 'function_call':
                        nm = (it.get('namespace') or '') + ':' + it.get('name', '')
                        if 'spawn_agent' in nm or 'wait_agent' in nm or 'send_message' in nm or 'followup_task' in nm:
                            natives.append(nm)
                rootinf.append(row)
            else: childinf.append(row)
        elif t == 'code_cell_started' and path.get(e.get('thread_id')) == '/root':
            cells[p['runtime_cell_id']] = dict(src=p.get('source_js', ''), initial=None, ended=None, t0=e['wall_time_unix_ms'])
        elif t == 'code_cell_initial_response' and p['runtime_cell_id'] in cells:
            cells[p['runtime_cell_id']]['initial'] = p.get('status'); cells[p['runtime_cell_id']]['t_init'] = e['wall_time_unix_ms']
        elif t == 'code_cell_ended' and p['runtime_cell_id'] in cells:
            cells[p['runtime_cell_id']]['ended'] = p.get('status'); cells[p['runtime_cell_id']]['t_end'] = e['wall_time_unix_ms']
    children = [v for v in path.values() if v and v != '/root']
    wf = [(k, c) for k, c in cells.items() if 'cxu.main(' in c['src']]
    boot = [k for k, c in wf if 'proto/runtime.js' in c['src'] and 'constructor' in c['src']]
    return dict(T=T, children=len(children), child_paths=children[:60], root_requests=len(rootinf), root_input=sum(r['inp'] or 0 for r in rootinf),
                root_max_input=max([r['inp'] or 0 for r in rootinf] or [0]), natives=natives, pragmas=pragmas, n_cells=len(cells),
                wf_cells=[dict(id=k, initial=c['initial'], ended=c['ended'], secs_to_initial=round(((c.get('t_init') or c['t0'])-c['t0'])/1000,1)) for k, c in wf],
                boot_ok=len(boot) > 0, cache_keys=len(keys - {None}), rootinf=rootinf, child_cached=sum(r['cached'] or 0 for r in childinf), child_inp=sum(r['inp'] or 0 for r in childinf))
if __name__ == '__main__':
    s = summarize(sys.argv[1])
    if '-v' not in sys.argv: s.pop('rootinf'); s.pop('child_paths')
    print(json.dumps(s, indent=1))
