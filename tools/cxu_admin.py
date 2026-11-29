#!/usr/bin/env python3
"""codex-ultra installer (PLAN §7, ADR 0024). Each step checks first and acts only when it is out of date;
config.toml is backed up once per run, before the first write (ours or Codex's). Run it through ./codex-ultra.

usage: ./codex-ultra {install,doctor,uninstall} [--home CODEX_HOME] [--codex BIN] [--dry-run] [--no-verify]

install    copy the runtime to ${XDG_DATA_HOME:-~/.local/share}/codex-ultra/runtime/<version>/ (ADR 0003),
           add the managed block to config.toml (ADR 0002, ADR 0020), add the marketplace and the plugin,
           and trust the plugin's hooks; then doctor, and if anything changed, a live `codex exec 'ultra status'`
doctor     read-only check of the runtime, the block, the plugin and its trust
uninstall  remove the plugin, the marketplace, the block and trust rows, the plugin's state, the runtime, and this
           home's thread registry (run dirs under /tmp are shared by every home and stay)
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'tools'))
import hookhash  # noqa: E402
import plughash  # noqa: E402
from scratch import MANAGED_BLOCK as BLOCK, registry_dir  # noqa: E402

MKT, PLUG = 'codex-ultra-local', 'codex-ultra'
PID = f'{PLUG}@{MKT}'
OURS = ('code_mode', 'multi_agent_v2')  # the [features.*] tables in BLOCK
ROW = re.compile(r'^\[hooks\.state\."' + re.escape(PID) + r':[^"]*"\]\s*$')
BEGIN, END = BLOCK.splitlines()[0], BLOCK.splitlines()[-1]
TESTED_UP_TO = '0.170.0'  # keep in step with README "Install"
BANNER = 'codex-ultra: mode '  # the start of the hook's `ultra status` banner (cxu_hook.py)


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
                         'run ./codex-ultra install')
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
        acts.append(f"{'replace' if dst.exists() else 'install'} {dst} ({sha(src)})")
    if not cur.is_symlink() or os.readlink(cur) != ver:
        acts.append(f'point {cur} -> {ver}')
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
        checks.append(('runtime matches the repo', b == src, 'run ./codex-ultra install' if b != src else ver))
    checks.append(('managed block present', BLOCK in txt, 'config.toml'))
    cfg = tomllib.loads(txt)
    checks.append(('plugin enabled', cfg.get('plugins', {}).get(PID, {}).get('enabled') is True, f'[plugins."{PID}"]'))
    try:
        rows, cache = expect_rows(home)
    except SystemExit as e:
        checks.append(('plugin installed', False, str(e)))
    else:
        same = plughash.content_hash(str(cache)) == plughash.content_hash(str(REPO / 'marketplace' / 'plugins' / PLUG))
        checks.append(('plugin cache matches the repo', same, str(cache) if same else 'run ./codex-ultra install'))
        st = cfg.get('hooks', {}).get('state', {})
        bad = [k.rsplit(':', 3)[1] for k, d, c in rows
               if st.get(k, {}).get('trusted_hash') != d or st.get(k, {}).get('trusted_content_hash') != c]
        checks.append(('plugin hooks trusted', not bad, f'untrusted or stale: {bad}; run ./codex-ultra install' if bad else f'{len(rows)} hooks'))
    for name, ok, note in checks:
        print(f"{'ok  ' if ok else 'FAIL'}  {name}: {note}")
    return 0 if all(ok for _, ok, _ in checks) else 1


def write_atomic(p, b):
    tmp = p.with_name(f'.{p.name}.{os.getpid()}.tmp')
    tmp.write_bytes(b)
    if p.exists():
        os.chmod(tmp, p.stat().st_mode & 0o7777)
    os.replace(tmp, p)


class Steps:
    """Prints one line per step: `ok` when it is up to date, else what it does (or would do, with --dry-run)."""

    def __init__(self, a, home, cfg):
        self.a, self.home, self.cfg, self.changed, self.saved = a, home, cfg, False, False
        self.env = dict(os.environ, CODEX_HOME=str(home))

    def backup(self):
        """Once per run, before the first write to config.toml, ours or Codex's (Codex keeps no backup)."""
        if self.saved or not self.cfg.exists():
            return
        bak = self.cfg.with_name(f'config.toml.cxu-bak-{int(time.time())}')
        n = 0
        while bak.exists():
            n += 1
            bak = self.cfg.with_name(f'config.toml.cxu-bak-{int(time.time())}-{n}')
        bak.write_bytes(self.cfg.read_bytes())
        self.saved = True
        print(f'      backup {bak}')

    def write(self, new):
        self.backup()
        self.home.mkdir(parents=True, exist_ok=True)
        write_atomic(self.cfg, new.encode())

    def txt(self):
        return self.cfg.read_text() if self.cfg.exists() else ''

    def step(self, name, todo, do):
        if not todo:
            print(f'ok    {name}')
            return
        print(f"{'would' if self.a.dry_run else 'do   '} {name}: {todo.rstrip()}")
        if not self.a.dry_run:
            do()
            self.changed = True

    def edit(self, name, new):
        txt = self.txt()
        diff = ''.join(difflib.unified_diff(txt.splitlines(True), new.splitlines(True), str(self.cfg),
                                            str(self.cfg) + ' (new)', n=2))
        self.step(name, diff and 'edit config.toml\n' + diff, lambda: self.write(new))

    def codex(self, name, todo, *args):
        def do():
            self.backup()
            p = subprocess.run([self.a.codex, *args], env=self.env, stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, timeout=300)
            if p.returncode:
                raise SystemExit(f'`codex {" ".join(args)}` failed ({p.returncode}):\n{p.stdout}{p.stderr}')
        self.step(name, todo and f'codex {" ".join(args)}', do)


def codex_version(a):
    try:
        out = subprocess.run([a.codex, '--version'], capture_output=True, text=True, timeout=60).stdout
    except FileNotFoundError:
        raise SystemExit(f'{a.codex} not found; install the Codex CLI or pass --codex')
    v = out.split()[-1] if out.split() else '?'
    ok = all(n.isdigit() for n in v.split('.')) and [*map(int, v.split('.'))] <= [*map(int, TESTED_UP_TO.split('.'))]
    print(f'ok    codex {v}' if ok else f'warn  codex {v} is untested (tested up to {TESTED_UP_TO})')


def install(a, home, cfg):
    S = Steps(a, home, cfg)
    codex_version(a)
    plan_install(home, S.txt())  # refuse a clash before changing anything
    acts, src, ver, root = runtime_actions()
    S.step('runtime', '\n'.join(acts), lambda: install_runtime(src, ver, root))
    want = str(REPO / 'marketplace')
    have = tomllib.loads(S.txt()).get('marketplaces', {}).get(MKT, {}).get('source')
    if have not in (None, want):
        if BLOCK in S.txt():  # the block's end comment would go with the marketplace table; the block step re-adds it
            S.edit('config block (out while the marketplace moves)', remove_block(S.txt()))
        S.codex(f'marketplace (was {have})', True, 'plugin', 'marketplace', 'remove', MKT)
    S.codex('marketplace', have != want, 'plugin', 'marketplace', 'add', want)
    try:
        _, cache = expect_rows(home)
        fresh = plughash.content_hash(str(cache)) == plughash.content_hash(str(REPO / 'marketplace' / 'plugins' / PLUG))
    except SystemExit:
        fresh = False
    enabled = tomllib.loads(S.txt()).get('plugins', {}).get(PID, {}).get('enabled') is True
    S.codex('plugin', not (fresh and enabled), 'plugin', 'add', PID)
    # after Codex's own tables exist: a block at the end of the file would take in the tables Codex adds later
    S.edit('config block', plan_install(home, S.txt()))
    if a.dry_run and not (fresh and enabled):
        print('would hook trust: once the plugin is added')
    else:
        S.edit('hook trust', plan_trust(home, S.txt()))
    if a.dry_run:
        return 0
    if doctor(home, S.txt()):
        return 1
    if not S.changed:
        return 0
    print('      restart running Codex sessions to pick up the change')
    return 0 if a.no_verify else verify(a, home)


def verify(a, home):
    """One real `codex exec 'ultra status'` (one model request): the hook's banner must reach the model."""
    # ADR 0026: read the run's rollout, not a rollout trace (0.172.0 zstd-compresses trace payloads); the
    # databases go to the temp dir and the rollout is deleted, so the check leaves no thread behind
    with tempfile.TemporaryDirectory(prefix='cxu-verify-') as d:
        cmd = [a.codex, 'exec', '--skip-git-repo-check', '--json', '-c', 'suppress_unstable_features_warning=true',
               '-c', f'sqlite_home={json.dumps(d)}', 'ultra status']
        print('      live check: codex exec \'ultra status\' ...', flush=True)
        try:
            p = subprocess.run(cmd, cwd=d, env=dict(os.environ, CODEX_HOME=str(home)), stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            print('FAIL  live check: codex exec timed out after 300 s')
            return 1
    events = [json.loads(ln) for ln in p.stdout.splitlines() if ln.strip().startswith('{')]
    tid = next((e['thread_id'] for e in events if e.get('type') == 'thread.started'), None)
    hit = False
    for f in (home / 'sessions').rglob(f'rollout-*-{tid}.jsonl') if tid else ():
        hit = hit or BANNER in f.read_text(errors='replace')
        f.unlink()
    said = [e['item']['text'] for e in events if e.get('type') == 'item.completed' and e['item'].get('type') == 'agent_message']
    reply = said[-1] if said else (p.stderr.strip().splitlines() or ['no reply'])[-1]
    what = 'the hook answered' if hit else 'the hook banner never reached the model'
    print(f"{'ok  ' if hit else 'FAIL'}  live check: {what}; codex said: {reply[:200]}")
    return 0 if hit else 1


def uninstall(a, home, cfg):
    S = Steps(a, home, cfg)
    c = tomllib.loads(S.txt())
    # ours first: Codex counts the block's end comment as part of the table after it, and drops it with that table
    S.edit('config block and trust rows', plan_uninstall(S.txt()))
    cached = (home / 'plugins' / 'cache' / MKT / PLUG).exists()
    S.codex('plugin', PID in c.get('plugins', {}) or cached, 'plugin', 'remove', PID)
    S.codex('marketplace', MKT in c.get('marketplaces', {}), 'plugin', 'marketplace', 'remove', MKT)
    for d in (home / 'plugins' / 'cache' / MKT, home / 'plugins' / 'data' / f'{PLUG}-{MKT}', runtime_root().parent,
              Path(registry_dir(home))):
        S.step(f'remove {d}', d.exists() and f'rm -rf {d}', lambda d=d: shutil.rmtree(d))
    print(f'      kept run dirs under /tmp/codex-ultra-{os.getuid()}/: every CODEX_HOME shares them, '
          'and finished runs go after 7 days')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('cmd', choices=('install', 'doctor', 'uninstall'))
    ap.add_argument('--home', default=os.environ.get('CODEX_HOME') or os.path.expanduser('~/.codex'))
    ap.add_argument('--codex', default='codex', help='the codex binary (default: codex on PATH)')
    ap.add_argument('--dry-run', action='store_true', help='show what would change and change nothing')
    ap.add_argument('--no-verify', action='store_true', help="skip install's live `codex exec 'ultra status'`")
    a = ap.parse_args()
    home = Path(os.path.realpath(a.home))
    cfg = home / 'config.toml'
    print(f'CODEX_HOME {home}')
    if a.cmd == 'doctor':
        return doctor(home, cfg.read_text() if cfg.exists() else '')
    return (install if a.cmd == 'install' else uninstall)(a, home, cfg)


if __name__ == '__main__':
    sys.exit(main())
