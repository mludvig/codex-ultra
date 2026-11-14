#!/usr/bin/env python3
"""codex-ultra installer (PLAN §7). Shows what it would change; --apply writes it, with a backup of config.toml.

usage: python3 -I tools/cxu_admin.py {install,trust,doctor,uninstall} [--home CODEX_HOME] [--apply]

install    copy the runtime to ${XDG_DATA_HOME:-~/.local/share}/codex-ultra/runtime/<version>/ (ADR 0003)
           and add the managed block to config.toml (ADR 0002, ADR 0020)
trust      write trust rows for the installed plugin's hooks (the TUI's "t" in the hooks dialog does the same)
doctor     read-only check of the runtime, the block, the plugin and its trust
uninstall  remove the block and the plugin's trust rows
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import sys
import time
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'tools'))
import hookhash  # noqa: E402
import plughash  # noqa: E402
from scratch import MANAGED_BLOCK as BLOCK  # noqa: E402

MKT, PLUG = 'codex-ultra-local', 'codex-ultra'
PID = f'{PLUG}@{MKT}'
OURS = ('code_mode', 'multi_agent_v2')  # the [features.*] tables in BLOCK
ROW = re.compile(r'^\[hooks\.state\."' + re.escape(PID) + r':[^"]*"\]\s*$')
BEGIN, END = BLOCK.splitlines()[0], BLOCK.splitlines()[-1]


def sha(b):
    return 'sha256:' + hashlib.sha256(b).hexdigest()


def runtime_src():
    b = (REPO / 'runtime' / 'cxu.js').read_bytes()
    return b, re.search(rb"const VERSION = 'cxu/([^']+)'", b).group(1).decode()


def runtime_root():
    return Path(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')) / 'codex-ultra' / 'runtime'


# ---------------- config.toml text edits (ADR 0020) ----------------
def insert_block(txt):
    """BLOCK before the first table header (and the comment lines right above it), so root keys stay at root."""
    m = re.search(r'(?m)^[ \t]*\[', txt)
    if not m:
        return txt + ('\n' if txt and not txt.endswith('\n') else '') + ('\n' if txt else '') + BLOCK
    head = txt[:m.start()].splitlines(keepends=True)
    while head and head[-1].lstrip().startswith('#'):
        head.pop()
    at = sum(map(len, head))
    return txt[:at] + BLOCK + '\n' + txt[at:]


def remove_block(txt):
    for s in (BLOCK + '\n', '\n' + BLOCK, BLOCK):
        if s in txt:
            return txt.replace(s, '', 1)
    if BEGIN in txt or END in txt:
        raise SystemExit('the codex-ultra block in config.toml was edited by hand; remove it by hand')
    return txt


def remove_rows(txt):
    """Drop our [hooks.state."codex-ultra@..."] tables (each with the blank line before it), and then a [hooks.state]
    header that no longer holds anything."""
    out, skip = [], False
    for line in txt.splitlines(keepends=True):
        if ROW.match(line):
            skip = True
            if out and not out[-1].strip():
                out.pop()
            continue
        if skip and line.strip() and not line.lstrip().startswith(('[', '#')):
            continue  # a key of the dropped table
        skip = False
        out.append(line)
    txt = ''.join(out)
    st = tomllib.loads(txt).get('hooks', {}).get('state')
    if st == {}:
        txt = re.sub(r'(?m)(^\n)?^\[hooks\.state\][ \t]*\n', '', txt, count=1)
    return txt


def without_ours(cfg):
    """A parsed config minus everything codex-ultra owns in config.toml."""
    cfg = json.loads(json.dumps(cfg))
    feats = cfg.get('features', {})
    if [feats.pop(k) for k in OURS if k in feats] and not feats:
        del cfg['features']
    st = cfg.get('hooks', {}).get('state', {})
    if [st.pop(k) for k in list(st) if k.startswith(PID + ':')] and not st:
        del cfg['hooks']['state']
        if not cfg['hooks']:
            del cfg['hooks']
    return cfg


def expect_rows(home):
    """[(key, declaration hash, content hash)] for the plugin's hooks as Codex installed them (plughash, hookhash)."""
    root = Path(home) / 'plugins' / 'cache' / MKT / PLUG
    vers = sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    if len(vers) != 1:
        raise SystemExit(f'expected one installed version of {PID} under {root}, found {[v.name for v in vers]}; '
                         f'run `codex plugin marketplace add {REPO}/marketplace` and `codex plugin add {PID}`')
    ch = plughash.content_hash(str(vers[0]))
    events = json.loads((vers[0] / 'hooks' / 'hooks.json').read_text())['hooks']
    return [(k, d, ch) for k, d in hookhash.compute(events, f'{PID}:hooks/hooks.json')], vers[0]


# ---------------- commands ----------------
def plan_install(home, txt):
    cfg = tomllib.loads(txt)
    if BLOCK in txt:
        return txt
    if BEGIN in txt or END in txt:
        raise SystemExit('config.toml holds a different codex-ultra block; run uninstall first')
    clash = [k for k in OURS if k in cfg.get('features', {})]
    if clash:
        raise SystemExit(f"config.toml already sets {', '.join('features.' + k for k in clash)}; merge these keys into it "
                         f"by hand instead:\n{BLOCK}")
    new = insert_block(txt)
    want = json.loads(json.dumps(cfg))
    for k, v in tomllib.loads(BLOCK)['features'].items():
        want.setdefault('features', {})[k] = v
    assert tomllib.loads(new) == want, 'the inserted block did not parse as expected'
    return new


def runtime_actions():
    src, ver = runtime_src()
    root = runtime_root()
    dst = root / ver / 'cxu.js'
    cur = root / 'current'
    acts = []
    if not dst.is_file() or dst.read_bytes() != src:
        acts.append(f"runtime: {'replace' if dst.exists() else 'install'} {dst} ({sha(src)})")
    if not cur.is_symlink() or os.readlink(cur) != ver:
        acts.append(f'runtime: point {cur} -> {ver}')
    return acts, src, ver, root


def install_runtime(src, ver, root):
    d = root / ver
    d.mkdir(parents=True, exist_ok=True)
    write_atomic(d / 'cxu.js', src)
    write_atomic(d / 'manifest.json', (json.dumps({'version': ver, 'sha256': {'cxu.js': sha(src)}}) + '\n').encode())
    tmp = root / f'.current.{os.getpid()}'
    tmp.unlink(missing_ok=True)
    os.symlink(ver, tmp)
    os.replace(tmp, root / 'current')


def plan_trust(home, txt):
    rows, _ = expect_rows(home)
    base = remove_rows(txt)
    new = base + ('\n' if base and not base.endswith('\n') else '') + ''.join(
        f'\n[hooks.state."{k}"]\ntrusted_hash = "{d}"\ntrusted_content_hash = "{c}"\n' for k, d, c in rows)
    got = tomllib.loads(new)
    assert without_ours(got) == without_ours(tomllib.loads(txt)), 'trust would change more than our rows'
    assert all(got['hooks']['state'][k] == {'trusted_hash': d, 'trusted_content_hash': c} for k, d, c in rows)
    return new


def plan_uninstall(txt):
    new = remove_rows(remove_block(txt))
    got = tomllib.loads(new)
    if got != without_ours(tomllib.loads(txt)):
        raise SystemExit('uninstall would change more than the codex-ultra block and trust rows; refusing')
    return new


def doctor(home, txt):
    checks = []
    src, ver = runtime_src()
    cur = runtime_root() / 'current'
    man = runtime_root() / ver / 'manifest.json'
    inst = cur / 'cxu.js'
    link = os.readlink(cur) if cur.is_symlink() else None
    checks.append(('runtime installed', inst.is_file() and link == ver, f'{cur} -> {link}'))
    if inst.is_file() and man.is_file():
        b = inst.read_bytes()
        checks.append(('runtime matches its manifest', json.loads(man.read_text())['sha256']['cxu.js'] == sha(b), str(man)))
        checks.append(('runtime matches the repo', b == src, 're-run install' if b != src else ver))
    checks.append(('managed block present', BLOCK in txt, 'config.toml'))
    cfg = tomllib.loads(txt)
    checks.append(('plugin enabled', cfg.get('plugins', {}).get(PID, {}).get('enabled') is True, f'[plugins."{PID}"]'))
    try:
        rows, cache = expect_rows(home)
    except SystemExit as e:
        checks.append(('plugin installed', False, str(e)))
    else:
        same = plughash.content_hash(str(cache)) == plughash.content_hash(str(REPO / 'marketplace' / 'plugins' / PLUG))
        checks.append(('plugin cache matches the repo', same, str(cache) if same else f'`codex plugin add {PID}` again'))
        st = cfg.get('hooks', {}).get('state', {})
        bad = [k.rsplit(':', 3)[1] for k, d, c in rows
               if st.get(k, {}).get('trusted_hash') != d or st.get(k, {}).get('trusted_content_hash') != c]
        checks.append(('plugin hooks trusted', not bad, f'untrusted or stale: {bad}; run trust' if bad else f'{len(rows)} hooks'))
    for name, ok, note in checks:
        print(f"{'ok  ' if ok else 'FAIL'}  {name}: {note}")
    return 0 if all(ok for _, ok, _ in checks) else 1


def write_atomic(p, b):
    tmp = p.with_name(f'.{p.name}.{os.getpid()}.tmp')
    tmp.write_bytes(b)
    if p.exists():
        os.chmod(tmp, p.stat().st_mode & 0o7777)
    os.replace(tmp, p)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('cmd', choices=('install', 'trust', 'doctor', 'uninstall'))
    ap.add_argument('--home', default=os.environ.get('CODEX_HOME') or os.path.expanduser('~/.codex'))
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    home = Path(os.path.realpath(a.home))
    cfg = home / 'config.toml'
    txt = cfg.read_text() if cfg.exists() else ''
    print(f'CODEX_HOME {home}')
    if a.cmd == 'doctor':
        return doctor(home, txt)
    acts = []
    if a.cmd == 'install':
        new = plan_install(home, txt)
        acts, src, ver, root = runtime_actions()
    elif a.cmd == 'trust':
        new = plan_trust(home, txt)
    else:
        new = plan_uninstall(txt)
    diff = ''.join(difflib.unified_diff(txt.splitlines(True), new.splitlines(True), str(cfg), str(cfg) + ' (new)', n=2))
    print(diff + '\n'.join(acts) if diff or acts else 'nothing to change')
    if not a.apply:
        if diff or acts:
            print('(dry run: add --apply to write this)')
        return 0
    if diff:
        if cfg.exists():
            bak = cfg.with_name(f'config.toml.cxu-bak-{int(time.time())}')
            n = 0
            while bak.exists():
                n += 1
                bak = cfg.with_name(f'config.toml.cxu-bak-{int(time.time())}-{n}')
            bak.write_bytes(cfg.read_bytes())
            print(f'backup {bak}')
        home.mkdir(parents=True, exist_ok=True)
        write_atomic(cfg, new.encode())
    if acts:
        install_runtime(src, ver, root)
    if a.cmd == 'install':
        print(f'next: `codex plugin marketplace add {REPO}/marketplace`, `codex plugin add {PID}`, then trust its hooks '
              f'(press t in the TUI hooks dialog, or run trust --apply)')
    if a.cmd == 'uninstall':
        print(f'also: `codex plugin remove {PID}`, `codex plugin marketplace remove {MKT}`, and '
              f'`rm -rf {runtime_root().parent} /tmp/codex-ultra-{os.getuid()}`')
    return 0


if __name__ == '__main__':
    sys.exit(main())
