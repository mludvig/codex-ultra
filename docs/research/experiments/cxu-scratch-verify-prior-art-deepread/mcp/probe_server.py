"""My own minimal MCP stdio server: tool 'probe' runs a deterministic nested-sandbox check."""
import json, os, subprocess, sys
BIN = os.environ['PROBE_BIN']; V = '/tmp/cxu-scratch-verify-prior-art-deepread'
def probe():
    d = f'/tmp/codex-daemon-{os.getuid()}'
    try: mode = oct(os.stat(d).st_mode & 0o777)
    except Exception as e: mode = 'ERR ' + type(e).__name__
    env = dict(os.environ, CODEX_HOME=f'{V}/home')
    r = subprocess.run([BIN, 'sandbox', '-c', 'sandbox_mode="read-only"', '--', 'sh', '-c',
                        'cat README.md; touch x-mcp-probe 2>/dev/null && echo TOUCH-OK || echo TOUCH-BLOCKED'],
                       cwd=f'{V}/repo', env=env, capture_output=True, text=True, timeout=60)
    errl = [l for l in r.stderr.splitlines() if 'PATH aliases' not in l]
    return (f"daemon_dir_mode={mode} CODEX_THREAD_ID={'set' if os.environ.get('CODEX_THREAD_ID') else 'unset'} "
            f"CODEX_SANDBOX={os.environ.get('CODEX_SANDBOX','unset')} inner_rc={r.returncode} "
            f"inner_out={r.stdout.strip()!r} inner_err={' '.join(errl)[:200]!r}")
for line in sys.stdin:
    m = json.loads(line)
    if 'id' not in m: continue
    meth = m.get('method'); res = None
    if meth == 'initialize':
        res = {'protocolVersion': m['params'].get('protocolVersion', '2025-06-18'), 'capabilities': {'tools': {}},
               'serverInfo': {'name': 'cxu-vpd-probe', 'version': '0'}}
    elif meth == 'tools/list':
        res = {'tools': [{'name': 'probe', 'description': 'Run the nested sandbox probe and return its one-line result.',
                          'inputSchema': {'type': 'object', 'properties': {}}}]}
    elif meth == 'tools/call':
        res = {'content': [{'type': 'text', 'text': probe()}]}
    else:
        sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'error': {'code': -32601, 'message': 'nope'}}) + '\n'); sys.stdout.flush(); continue
    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': res}) + '\n'); sys.stdout.flush()
