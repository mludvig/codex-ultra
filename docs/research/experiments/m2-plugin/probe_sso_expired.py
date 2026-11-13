"""Real expired-SSO auth string (report 18 gap): codex exec with the user's own Bedrock profile while its
SSO token is expired. Scratch home from the user config (read-only); the user's AWS files are only read.
usage: python3 -I probe_sso_expired.py BIN [BIN ...]"""
import json, os, re, shutil, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..', 'tools'))
import scratch  # noqa: E402

X = '/tmp/cxu-scratch-m2/sso'
for i, b in enumerate(sys.argv[1:]):
    base = f'{X}/{i}'
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base + '/w')
    home = scratch.make_home(base + '/home', trusted_dirs=[base + '/w'])
    t0 = time.time()
    p = subprocess.run([b, 'exec', '--skip-git-repo-check', '--json', '-s', 'read-only', 'CXU-M2-SSO-PROBE reply OK'],
                       cwd=base + '/w', env=dict(os.environ, CODEX_HOME=home), stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=300)
    ver = subprocess.run([b, '--version'], capture_output=True, text=True).stdout.strip()
    evs = [e for e in (json.loads(l) for l in p.stdout.splitlines() if l.startswith('{')) if e.get('type') in ('error', 'turn.failed')]
    last = evs[-1] if evs else {}
    msg = (last.get('error') or {}).get('message') or last.get('message')
    print(json.dumps({'bin': ver, 'rc': p.returncode, 'secs': round(time.time() - t0, 1), 'n_error_events': len(evs),
                      'reconnects': sum('Reconnecting' in (e.get('message') or '') for e in evs), 'final': msg}))
