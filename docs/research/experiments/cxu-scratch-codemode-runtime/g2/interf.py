# usage: python3 -I interf.py RUN...  -> root calls after the first workflow cell, classified (wait / exec_command shell / steer kids / other cell)
import json, sys, os, re, collections, importlib.util
S = '/tmp/cxu-scratch-codemode-runtime'
spec = importlib.util.spec_from_file_location('score', S + '/g2/score.py'); sc = importlib.util.module_from_spec(spec); spec.loader.exec_module(sc)
for run in sys.argv[1:]:
    items = sc.root_outputs(f'{S}/runs/{run}/trace')
    calls = [(it.get('name'), it.get('input', '')) if it.get('type') == 'custom_tool_call' else ((it.get('namespace') or '') + ':' + it.get('name', ''), it.get('arguments', ''))
             for it in items if it.get('type') in ('custom_tool_call', 'function_call')]
    wf = [i for i, (n, x) in enumerate(calls) if n == 'exec' and ('cxu.main(' in x or 'cxu.run(' in x)]
    if not wf: print(json.dumps({'run': run, 'wf': 0})); continue
    c = collections.Counter(); steer = []; shell = []
    for n, x in calls[wf[0] + 1:]:
        if n.endswith('wait'): c['wait'] += 1; continue
        if n == 'exec' and ('cxu.main(' in x or 'cxu.run(' in x): c['another_wf_cell'] += 1; continue
        if 'collaboration__send_message' in x or 'collaboration__followup_task' in x:
            c['steer'] += 1; steer += re.findall(r'(?:message|prompt)\s*:\s*[`\'"]([^`\'"]{0,90})', x)
        elif 'collaboration__list_agents' in x: c['list_agents'] += 1
        elif 'exec_command' in x:
            c['shell'] += 1; shell += [m[:70] for m in re.findall(r'cmd\s*:\s*[`\'"]([^`\'"]{0,200})', x)][:2]
        else: c['other_' + str(n)] += 1
    lw = max([i for i, (n, _) in enumerate(calls) if n.endswith('wait')], default=wf[0])
    during = [(n, x) for n, x in calls[wf[0] + 1:lw] if not n.endswith('wait')]
    dur = {'cells': len(during), 'steer_calls': sum(1 for n, x in during if 'collaboration__send_message' in x or 'collaboration__followup_task' in x or n.endswith(':send_message') or n.endswith(':followup_task')),
           'shell_cells': sum(1 for n, x in during if 'exec_command' in x or n.endswith('exec_command')), 'names': dict(collections.Counter(n for n, _ in during)), 'reads_run_dir': sum(1 for n, x in during if '.cxu/runs' in x or '/out/' in x)}
    print(json.dumps({'run': run, 'during_wf': dur, 'yield': (re.search(r'"yield_time_ms"\s*:\s*(\d+)', calls[wf[0]][1]) or [None, None])[1], 'after_wf': dict(c), 'steer_texts': steer[:4], 'shell_samples': shell[:5]}))
