#!/usr/bin/env python3
"""cxu_admin.py against real Codex config writes, per binary (PLAN §7 install and uninstall, ADR 0020).

A scratch home without the managed block goes through:
1. `cxu_admin install --apply`;
2. the real `codex plugin marketplace add` and `plugin add`;
3. hooks/list (expect untrusted);
4. trust, written either by `cxu_admin trust --apply` (offline hashes) or by the TUI's `config/batchWrite`;
5. hooks/list again from a fresh app-server (expect trusted);
6. two more Codex writes (a project trust and a feature toggle);
7. `cxu_admin doctor`;
8. `codex plugin remove` and `marketplace remove`;
9. `cxu_admin uninstall --apply`.
It then compares the final config.toml with the original.

usage: python3 -I probe_admin.py BIN [BIN ...]   -> one JSON line per (binary, trust writer)
"""
import difflib
import json
import os
import shutil
import subprocess
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.realpath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path[:0] = [os.path.join(REPO, 'tools'), os.path.join(REPO, 'test', 'harness')]
import appserver  # noqa: E402
import scratch  # noqa: E402

X = '/tmp/cxu-scratch-m2/admin'
PID = 'codex-ultra@codex-ultra-local'


def run(cmd, home, xdg):
    p = subprocess.run(cmd, env=dict(os.environ, CODEX_HOME=home, XDG_DATA_HOME=xdg), stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout + p.stderr


def admin(cmd, home, xdg, apply=True):
    return run([sys.executable, '-I', REPO + '/tools/cxu_admin.py', cmd, '--home', home] + (['--apply'] if apply else []),
               home, xdg)


def ours(s, work):
    hl = s.rpc('hooks/list', {'cwds': [work]})
    return [h for e in hl['data'] for h in e['hooks'] if h.get('pluginId') == PID]


def probe(binary, i, writer):
    base = f'{X}/{i}/{writer}'
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base + '/w')
    xdg = base + '/xdg'
    home = scratch.make_home(base + '/home', managed=False)
    cfg = home + '/config.toml'
    orig = open(cfg).read()
    ver = subprocess.run([binary, '--version'], capture_output=True, text=True).stdout.strip()
    res = {'bin': ver, 'trust_writer': writer}
    res['install'] = admin('install', home, xdg)[0]
    res['plugin_add'] = [run([binary, 'plugin', 'marketplace', 'add', REPO + '/marketplace'], home, xdg)[0],
                         run([binary, 'plugin', 'add', PID], home, xdg)[0]]
    s = appserver.AppServer(binary, home, base + '/w', base + '/rpc1', env={'XDG_DATA_HOME': xdg})
    hooks = ours(s, base + '/w')
    res['trust_before'] = sorted({h['trustStatus'] for h in hooks})
    if writer == 'tui':
        s.rpc('config/batchWrite', {'edits': [{'keyPath': 'hooks.state', 'mergeStrategy': 'upsert',
                                               'value': {h['key']: {'trusted_hash': h['currentHash']} for h in hooks}}],
                                    'filePath': None, 'expectedVersion': None, 'reloadUserConfig': True})
    s.rpc('config/batchWrite', {'edits': [{'keyPath': 'projects', 'mergeStrategy': 'upsert',
                                           'value': {base + '/w': {'trust_level': 'trusted'}}},
                                          {'keyPath': 'features.chronicle', 'mergeStrategy': 'upsert', 'value': False}],
                                'filePath': None, 'expectedVersion': None, 'reloadUserConfig': True})
    s.close()
    if writer == 'admin':
        res['trust'] = admin('trust', home, xdg)[0]
    s = appserver.AppServer(binary, home, base + '/w', base + '/rpc2', env={'XDG_DATA_HOME': xdg})
    res['trust_after'] = sorted({h['trustStatus'] for h in ours(s, base + '/w')})
    s.close()
    rc, out = admin('doctor', home, xdg, apply=False)
    res['doctor'] = [rc, [ln for ln in out.splitlines() if ln.startswith(('ok', 'FAIL'))]]
    res['plugin_remove'] = [run([binary, 'plugin', 'remove', PID], home, xdg)[0],
                            run([binary, 'plugin', 'marketplace', 'remove', 'codex-ultra-local'], home, xdg)[0]]
    rc, out = admin('uninstall', home, xdg)
    res['uninstall'] = rc if rc == 0 else [rc, out[-400:]]
    final = open(cfg).read()
    # what Codex's own writes in step 6 should leave behind, and nothing else
    want = tomllib.loads(orig)
    want.setdefault('projects', {})[base + '/w'] = {'trust_level': 'trusted'}
    want.setdefault('features', {})['chronicle'] = False
    res['final_equals_orig_plus_codex_writes'] = tomllib.loads(final) == want
    res['final_diff'] = [ln.rstrip('\n') for ln in difflib.unified_diff(orig.splitlines(True), final.splitlines(True), n=0)
                         if ln[:1] in '+-' and not ln.startswith(('+++', '---'))]
    res['leftovers'] = [ln for ln in final.splitlines() if 'codex-ultra' in ln]
    return res


if __name__ == '__main__':
    for i, b in enumerate(sys.argv[1:]):
        for writer in ('admin', 'tui'):
            print(json.dumps(probe(b, i, writer)), flush=True)
