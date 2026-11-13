import json, sys
path, tag, rc, secs = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
cmds, final, errs = [], None, []
for line in open(path, errors='replace'):
    line=line.strip()
    if not line.startswith('{'): continue
    try: e = json.loads(line)
    except Exception: continue
    it = e.get('item') or {}
    if e.get('type') == 'item.completed' and it.get('type') == 'command_execution':
        out = (it.get('aggregated_output') or '').replace('\n','\\n')[:140]
        cmds.append(f"[exit={it.get('exit_code')} {it.get('status')}] {it.get('command','')[:90]!r} -> {out!r}")
    if e.get('type') == 'item.completed' and it.get('type') == 'agent_message':
        final = it.get('text')
    if e.get('type') in ('error','turn.failed'):
        errs.append(json.dumps(e)[:200])
print(f"== {tag} rc={rc} secs={float(secs):.1f} ncmd={len(cmds)}")
for c in cmds: print("   ", c)
print("   final:", repr((final or '')[:160]))
for x in errs: print("   ERR:", x)
