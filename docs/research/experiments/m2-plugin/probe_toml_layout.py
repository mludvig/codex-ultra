#!/usr/bin/env python3
"""Where do Codex's own config writes land relative to the codex-ultra managed block?

For each binary and two block placements (appended at EOF; inserted before the first table) this runs the
real `codex plugin marketplace add` + `plugin add` for the repo's marketplace, then the TUI's hook-trust write
(`config/batchWrite` upsert of `hooks.state.<key>.trusted_hash = currentHash`, tui/src/hooks_rpc.rs), and
reports the line layout of config.toml. It also checks the offline trust hashes (hookhash + plughash) against
hooks/list `currentHash`, and that hooks/list shows the plugin's hooks trusted after the write.

usage: python3 -I probe_toml_layout.py BIN [BIN ...]   -> one JSON line per (binary, placement)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.realpath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path[:0] = [os.path.join(REPO, 'tools'), os.path.join(REPO, 'test', 'harness')]
import appserver  # noqa: E402
import hookhash  # noqa: E402
import plughash  # noqa: E402
import scratch  # noqa: E402

X = '/tmp/cxu-scratch-m2/layout'
MKT, PLUG = 'codex-ultra-local', 'codex-ultra'
BEGIN, END = '# >>> codex-ultra (managed block; do not edit by hand)', '# <<< codex-ultra'


def run(cmd, home):
    p = subprocess.run(cmd, env=dict(os.environ, CODEX_HOME=home), stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, timeout=120)
    return p.returncode, (p.stdout + p.stderr).strip()[-300:]


def layout(path):
    """Marker and table-header lines, in file order."""
    out = []
    for i, line in enumerate(open(path).read().splitlines(), 1):
        if line in (BEGIN, END) or re.match(r'^\[', line):
            out.append((i, line[:90]))
    return out


def inside(lay):
    """Table headers that sit between the markers but are not ours."""
    ours = ('[features.code_mode]', '[features.multi_agent_v2]')  # anything else between the markers is Codex's
    b = next(i for i, x in lay if x == BEGIN)
    e = next((i for i, x in lay if x == END), None)
    return [x for i, x in lay if b < i < (e or 10 ** 9) and x not in (BEGIN, END) and x not in ours], e is not None


def probe(binary, i, place):
    base = f'{X}/{i}/{place}'
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base + '/w')
    home = scratch.make_home(base + '/home', managed=True)
    cfg = home + '/config.toml'
    txt = open(cfg).read()
    if place.endswith('-nofeat'):  # a config with no [features] table of its own
        txt = txt.replace('[features]\nmemories = false\n', '')
        assert '[features]' not in txt
    if place.startswith('first'):  # move the block before the first table header
        txt = txt.replace('\n' + scratch.MANAGED_BLOCK, '')
        m = re.search(r'(?m)^\[', txt)
        txt = txt[:m.start()] + scratch.MANAGED_BLOCK + '\n' + txt[m.start():]
    open(cfg, 'w').write(txt)
    tomllib.loads(txt)
    ver = subprocess.run([binary, '--version'], capture_output=True, text=True).stdout.strip()
    res = {'bin': ver, 'place': place, 'before': layout(cfg)[-4:] if place == 'eof' else layout(cfg)[:4]}
    res['install'] = [run([binary, 'plugin', 'marketplace', 'add', REPO + '/marketplace'], home)[0],
                      run([binary, 'plugin', 'add', f'{PLUG}@{MKT}'], home)[0]]
    cache_root = f'{home}/plugins/cache/{MKT}/{PLUG}'
    cache = f'{cache_root}/{os.listdir(cache_root)[0]}'
    ch = plughash.content_hash(cache)
    offline = {k: f'{d}/{ch}' for k, d in hookhash.compute(json.load(open(cache + '/hooks/hooks.json'))['hooks'],
                                                            f'{PLUG}@{MKT}:hooks/hooks.json')}
    s = appserver.AppServer(binary, home, base + '/w', base + '/rpc')
    hl = s.rpc('hooks/list', {'cwds': [base + '/w']})
    ours = [h for e in hl['data'] for h in e['hooks'] if h.get('pluginId') == f'{PLUG}@{MKT}']
    res['hooks_before'] = sorted({h['trustStatus'] for h in ours})
    res['offline_matches_currentHash'] = [offline.get(h['key']) == h['currentHash'] for h in ours]
    s.rpc('config/batchWrite', {'edits': [{'keyPath': 'hooks.state', 'mergeStrategy': 'upsert',
                                           'value': {h['key']: {'trusted_hash': h['currentHash']} for h in ours}}],
                                'filePath': None, 'expectedVersion': None, 'reloadUserConfig': True})
    # two other writes the TUI makes: a project trust and a feature toggle
    s.rpc('config/batchWrite', {'edits': [{'keyPath': 'projects', 'mergeStrategy': 'upsert',
                                           'value': {base + '/w': {'trust_level': 'trusted'}}},
                                          {'keyPath': 'features.chronicle', 'mergeStrategy': 'upsert', 'value': False}],
                                'filePath': None, 'expectedVersion': None, 'reloadUserConfig': True})
    hl = s.rpc('hooks/list', {'cwds': [base + '/w']})
    res['hooks_after'] = sorted({h['trustStatus'] for e in hl['data'] for h in e['hooks'] if h.get('pluginId')})
    s.close()
    lay = layout(cfg)
    res['inside_block'], res['end_marker_kept'] = inside(lay)
    st = tomllib.loads(open(cfg).read())['hooks']['state']
    rows = {k: v for k, v in st.items() if k.startswith(f'{PLUG}@{MKT}:')}
    res['written_rows'] = {'n': len(rows), 'fields': sorted({f for v in rows.values() for f in v}),
                           'match_offline': all(f"{v['trusted_hash']}/{v['trusted_content_hash']}" == offline[k]
                                                for k, v in rows.items())}
    res['row_text'] = next((open(cfg).read().split(f'[hooks.state."{k}"]')[1][:220] for k in rows), '')
    res['after'] = lay[-14:]
    res['valid_toml'] = bool(tomllib.loads(open(cfg).read()))
    return res


if __name__ == '__main__':
    for i, b in enumerate(sys.argv[1:]):
        for place in ('eof', 'first', 'eof-nofeat', 'first-nofeat'):
            print(json.dumps(probe(b, i, place)), flush=True)
