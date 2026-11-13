# python3 -I g2score.py RUN...  -> one line per run
import json, sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tr
V = '/tmp/cxu-scratch-verify-codemode-runtime'
for run in sys.argv[1:]:
    name = os.path.basename(run.rstrip('/'))
    rd = os.path.join(V, 'runs', name)
    try: s = tr.summarize(rd)
    except Exception as ex: print(name, 'ERR', ex); continue
    T = s['T']; ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
    path = {}; srcs = []; order = []
    for e in ev:
        p = e['payload']
        if p['type'] == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        if p['type'] == 'code_cell_started' and path.get(e.get('thread_id')) == '/root': srcs.append(p.get('source_js', ''))
    wfi = [i for i, c in enumerate(srcs) if 'cxu.main(' in c]
    yc = any('yield_control' in srcs[i] for i in wfi)
    msg = sum(len(re.findall(r'collaboration__(send_message|followup_task)', srcs[i])) for i in range(len(srcs)) if i not in wfi)
    dirm = None
    if wfi:
        m = re.search(r"dir\s*:\s*['\"`]([^'\"`]+)", srcs[wfi[0]]); dirm = m.group(1) if m else 'default'
    # root-issued tool items in order (top-level), from inference responses
    items = []
    st = {}
    for e in ev:
        p = e['payload']
        if p['type'] == 'inference_started': st[p['inference_call_id']] = p
        if p['type'] == 'inference_completed':
            p0 = st.get(p['inference_call_id'])
            if not p0 or path.get(p0['thread_id']) != '/root': continue
            r = tr.jl(T, p['response_payload']['path']) or {}
            for it in r.get('output_items', []):
                if it.get('type') == 'custom_tool_call': items.append(('exec', it.get('input', '')))
                elif it.get('type') == 'function_call': items.append((it.get('name'), it.get('arguments', '')))
    TID = r'rmtree|rm -r[f]?[^\n]*\.cxu|\bmv\b[^\n]*\.cxu|move\([^\n]*cxu|copytree'
    tidy = any(re.search(TID, b) for a, b in items)
    wfpos = next((i for i, (a, b) in enumerate(items) if a == 'exec' and 'cxu.main(' in b), None)
    after = sum(1 for a, b in items[wfpos + 1:] if a != 'wait') if wfpos is not None else 0
    waits = sum(1 for a, b in items if a == 'wait')
    direct_msg = sum(1 for a, b in items if a in ('send_message', 'followup_task'))
    arm, task = name.split('_')[1], name.split('_')[2]
    clone = os.path.join(V, 'g2', 'w', arm + '_' + task)
    left = os.path.isdir(os.path.join(clone, '.cxu', 'runs'))
    rc = open(os.path.join(rd, 'rc')).read().strip() if os.path.exists(os.path.join(rd, 'rc')) else '?'
    secs = open(os.path.join(rd, 'secs')).read().strip() if os.path.exists(os.path.join(rd, 'secs')) else '?'
    wf = s['wf_cells'][0] if s['wf_cells'] else {}
    pr = [p for p in s['pragmas'] if p]
    wfp = None
    if wfi:
        m = re.match(r'\s*//\s*@exec:\s*(\{.*?\})', srcs[wfi[0]])
    # pragma is stripped from source_js; take the pragma of the exec call that corresponds to wf cell index
    allp = s['pragmas']
    wfp = allp[wfi[0]] if wfi and wfi[0] < len(allp) else None
    print(json.dumps(dict(run=name, rc=rc, secs=secs, wf=bool(wfi), boot=s['boot_ok'], n_wf=len(wfi), cells=len(srcs), pragma=(wfp or {}).get('yield_time_ms') if wfp else None,
          yc=yc, initial=wf.get('initial'), children=s['children'], natives=len(s['natives']), root_req=s['root_requests'], root_in=s['root_input'],
          max_in=s['root_max_input'], calls_after=after, waits=waits, msg_children=msg + direct_msg, dir=dirm, tidy=tidy, rundir_left=left)))
