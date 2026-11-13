# python3 -I cellout.py RUNDIR -> print every root custom_tool_call_output text (exec cell outputs) and secs
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tr
s = tr.summarize(sys.argv[1]); T = s['T']
seen = set()
for r in s['rootinf']:
    req = json.load(open(os.path.join(T, r['req'])))
    for it in req.get('input', []):
        if it.get('type') == 'custom_tool_call_output' and it.get('call_id') not in seen:
            seen.add(it.get('call_id'))
            out = it.get('output')
            txt = ''.join(x.get('text', '') for x in out) if isinstance(out, list) else str(out)
            print('---', it.get('call_id')); print(txt[:int(sys.argv[2]) if len(sys.argv) > 2 else 6000])
