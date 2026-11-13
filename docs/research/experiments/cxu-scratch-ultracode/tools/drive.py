# Drive claude-aws in stream-json mode: send steps, wait for result events.
import json, subprocess, sys, os, time
steps = json.load(open(sys.argv[1]))
cwd = sys.argv[2]
extra = sys.argv[3:]
cmd = ['claude-aws','-p','--input-format','stream-json','--output-format','stream-json','--verbose'] + extra
p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(os.path.join(cwd,'err.txt'),'w'), text=True, bufsize=1)
log = open(os.path.join(cwd,'events.jsonl'),'w')
def send(o):
    p.stdin.write(json.dumps(o)+'\n'); p.stdin.flush()
def wait_for(pred, timeout=240):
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
    if s['kind']=='user':
        send({"type":"user","message":{"role":"user","content":s['text']}})
        r = wait_for(lambda o: o.get('type')=='result')
        print(i,'user ->', r and (r.get('session_id'), r.get('result')))
    else:
        rid=f"req{i}"
        send({"type":"control_request","request_id":rid,"request":{"subtype":"apply_flag_settings","settings":s['settings']}})
        r = wait_for(lambda o: o.get('type')=='control_response')
        print(i,'control ->', json.dumps(r)[:300] if r else None)
p.stdin.close()
try: p.wait(timeout=60)
except Exception: p.kill()
