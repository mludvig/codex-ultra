# usage: python3 -I run1.py HOME TASK WORKDIR RUN [--killwf] [--tmo S] [--extra '-c k=v' ...]
# One `codex exec` turn (0.168.0, feature-route code mode, scratch home) with a rollout trace.
# --killwf: poll the trace every 1 s; on the first root exec cell whose source contains `cxu.main(`
# or the first non-root thread (sub-agent spawn), record it in wf.json and kill the process group.
import json, os, sys, time, glob, signal, subprocess, shlex
X = '/tmp/cxu-scratch-x-modebehaviour'
B3 = '/home/mludvig/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin/codex'
a = sys.argv[1:]
home, task, wn, run = a[:4]
killwf = '--killwf' in a
tmo = int(a[a.index('--tmo') + 1]) if '--tmo' in a else 1500
extra = shlex.split(a[a.index('--extra') + 1]) if '--extra' in a else []
H = f'{X}/homes/{home}'; W = f'{X}/w/{wn}'; OUT = f'{X}/runs/{run}'
assert os.path.isdir(H) and not H.startswith(os.path.expanduser('~/.codex'))
subprocess.run(['rm', '-rf', OUT, W]); os.makedirs(OUT + '/trace')
subprocess.run(['git', 'clone', '-q', X + '/repo', W], check=True)
prompt = json.load(open(X + '/mode/tasks.json'))[task]
open(OUT + '/prompt.txt', 'w').write(prompt); open(OUT + '/task', 'w').write(task); open(OUT + '/home', 'w').write(home)
env = dict(os.environ, CODEX_HOME=H, CODEX_ROLLOUT_TRACE_ROOT=OUT + '/trace')
cmd = [B3, 'exec', '--skip-git-repo-check', '-s', 'workspace-write', '--json', '--dangerously-bypass-hook-trust',
       '-c', 'suppress_unstable_features_warning=true'] + extra + [prompt]
t0 = time.time()
p = subprocess.Popen(cmd, cwd=W, env=env, stdin=subprocess.DEVNULL, stdout=open(OUT + '/events.jsonl', 'w'),
                     stderr=open(OUT + '/stderr.txt', 'w'), start_new_session=True)
wf = None
def scan():
    for f in glob.glob(OUT + '/trace/trace-*/trace.jsonl'):
        path = {}
        try:
            lines = open(f).read().splitlines()
        except Exception:
            continue
        for l in lines:
            try: e = json.loads(l)
            except Exception: continue
            pl = e.get('payload', {}); t = pl.get('type')
            if t == 'thread_started':
                path[pl['thread_id']] = pl.get('agent_path')
                if pl.get('agent_path') not in (None, '/root'):
                    return {'why': 'subagent', 'agent_path': pl.get('agent_path')}
            elif t == 'code_cell_started' and path.get(e.get('thread_id')) == '/root' and 'cxu.main(' in pl.get('source_js', ''):
                return {'why': 'cxu.main cell'}
    return None
while p.poll() is None and time.time() - t0 < tmo:
    time.sleep(1)
    if killwf and wf is None:
        wf = scan()
        if wf:
            wf['secs'] = round(time.time() - t0, 1)
            time.sleep(2)  # let the trace record the cell
            os.killpg(p.pid, signal.SIGTERM)
if p.poll() is None:
    os.killpg(p.pid, signal.SIGTERM)
try: p.wait(15)
except subprocess.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait()
if killwf and wf is None: wf = scan()
json.dump(wf, open(OUT + '/wf.json', 'w'))
open(OUT + '/rc', 'w').write(str(p.returncode)); open(OUT + '/secs', 'w').write('%.1f' % (time.time() - t0))
print(f'run={run} rc={p.returncode} secs={time.time()-t0:.0f} wf={wf}', flush=True)
