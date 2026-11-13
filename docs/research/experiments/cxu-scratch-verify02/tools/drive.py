# Drive claude-aws in stream-json mode. steps: [{"user":"text"} | {"control":{...request...}}]
import json, subprocess, sys, os, time
steps = json.load(open(sys.argv[1])); cwd = sys.argv[2]; extra = sys.argv[3:]
cmd = ['claude-aws','-p','--input-format','stream-json','--output-format','stream-json','--verbose'] + extra
p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=open(os.path.join(cwd,'err.txt'),'w'), text=True, bufsize=1)
log = open(os.path.join(cwd,'events.jsonl'),'w')
def send(o): p.stdin.write(json.dumps(o)+'\n'); p.stdin.flush()
def wait_for(pred, timeout=300):
    t0=time.time()
    while time.time()-t0 < timeout:
        line = p.stdout.readline()
        if not line: return None
        log.write(line); log.flush()
        try: o=json.loads(line)
        except Exception: continue
        if pred(o): return o
    return None
for i,s in enumerate(steps):
    if 'user' in s:
        send({"type":"user","message":{"role":"user","content":s['user']}})
        r = wait_for(lambda o: o.get('type')=='result')
        print(i,'user ->', r and (r.get('session_id'), r.get('result'), r.get('num_turns')), flush=True)
    else:
        rid=f"req{i}"
        send({"type":"control_request","request_id":rid,"request":s['control']})
        r = wait_for(lambda o: o.get('type')=='control_response')
        print(i,'control', s['control'].get('subtype'), '->', json.dumps(r) if r else None, flush=True)
p.stdin.close()
try: p.wait(timeout=60)
except Exception: p.kill()
