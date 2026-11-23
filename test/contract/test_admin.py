"""./codex-ultra: install idempotence and refusal, plugin and trust upkeep, doctor, and uninstall (PLAN §7, ADR 0020, 0024).

Runs the real `codex` on PATH (for `plugin marketplace add` and `plugin add`) against scratch homes, without the live check.
usage: python3 -m pytest test/contract
"""
import json
import os
import shutil
import subprocess
import sys
import tomllib
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not shutil.which('codex'), reason='needs the codex CLI on PATH')

REPO = Path(__file__).resolve().parents[2]
CLI = REPO / 'codex-ultra'
sys.path.insert(0, str(REPO / 'tools'))
from scratch import MANAGED_BLOCK as BLOCK  # noqa: E402

PID = 'codex-ultra@codex-ultra-local'
CONFIG = '''model = "m"
approval_policy = "on-request"

# the provider
# (two comment lines)
[model_providers.p]
name = "p"

[features]
memories = false

[projects."/tmp/a"]
trust_level = "trusted"

[hooks.state."/x/hooks.json:stop:0:0"]
trusted_hash = "sha256:00"
'''


class Home:
    def __init__(self, root):
        self.root = root
        self.home = root / 'home'
        self.home.mkdir(parents=True)
        self.data = root / 'xdg'
        self.cfg = self.home / 'config.toml'
        self.cache = self.home / 'plugins' / 'cache' / 'codex-ultra-local'

    def cli(self, cmd, *flags, ok=True):
        r = subprocess.run([str(CLI), cmd, '--home', str(self.home), *flags] + (['--no-verify'] if cmd == 'install' else []),
                           capture_output=True, text=True, timeout=300,
                           env={'PATH': os.environ['PATH'], 'HOME': os.environ['HOME'], 'XDG_DATA_HOME': str(self.data)})
        assert (r.returncode == 0) == ok, r.stdout + r.stderr
        return r.stdout + r.stderr

    def backups(self):
        return sorted(self.home.glob('config.toml.cxu-bak-*'))

    def ours(self):
        st = tomllib.loads(self.cfg.read_text()).get('hooks', {}).get('state', {})
        return [k for k in st if k.startswith(PID + ':')]


@pytest.fixture
def H():
    root = Path(f'/tmp/cxu-scratch-contract-{os.getpid()}-{uuid.uuid4().hex[:6]}')
    h = Home(root)
    yield h
    shutil.rmtree(root, ignore_errors=True)


def test_install_dry_run_then_apply_then_idempotent(H):
    H.cfg.write_text(CONFIG)
    out = H.cli('install', '--dry-run')
    assert '+[features.code_mode]' in out and 'would runtime: install' in out and 'would plugin: codex plugin add' in out
    assert H.cfg.read_text() == CONFIG and not H.backups() and not H.data.exists() and not H.cache.exists()
    out = H.cli('install')
    assert 'FAIL' not in out and 'ok    plugin hooks trusted: 5 hooks' in out
    new = H.cfg.read_text()
    assert new.startswith(CONFIG.replace('# the provider', BLOCK + '\n# the provider', 1).split('[features]')[0])
    got = tomllib.loads(new)
    assert got['features']['code_mode'] == tomllib.loads(BLOCK)['features']['code_mode'] and got['features']['memories'] is False
    assert got['plugins'][PID] == {'enabled': True} and got['marketplaces']['codex-ultra-local']['source'] == str(REPO / 'marketplace')
    assert len(H.ours()) == 5 and '/x/hooks.json:stop:0:0' in got['hooks']['state']
    assert [b.read_text() for b in H.backups()] == [CONFIG]  # one backup, taken before Codex's own edits
    rt = H.data / 'codex-ultra' / 'runtime'
    src = (REPO / 'runtime' / 'cxu.js').read_bytes()
    assert os.readlink(rt / 'current') == '0.1.0' and (rt / 'current' / 'cxu.js').read_bytes() == src
    man = json.loads((rt / '0.1.0' / 'manifest.json').read_text())
    assert man['version'] == '0.1.0' and man['sha256']['cxu.js'].startswith('sha256:')
    n = len(H.backups())
    out = H.cli('install')
    assert all(f'ok    {s}\n' in out for s in ('config block', 'runtime', 'marketplace', 'plugin', 'hook trust')), out
    assert 'do  ' not in out and H.cfg.read_text() == new and len(H.backups()) == n


@pytest.mark.parametrize('clash', ['[features.code_mode]\nenabled = true\n', '[features]\nmulti_agent_v2.enabled = true\n',
                                   'features.code_mode = true\n'])
def test_install_refuses_existing_tables(H, clash):
    H.cfg.write_text(clash)
    out = H.cli('install', ok=False)
    assert 'merge these keys into it by hand' in out and H.cfg.read_text() == clash and not H.backups()


@pytest.mark.parametrize('cfg', ['', 'model = "m"\n', None])
def test_install_round_trip_without_tables(H, cfg):
    if cfg is not None:
        H.cfg.write_text(cfg)
    H.cli('install')
    assert BLOCK in H.cfg.read_text()
    H.cli('uninstall')
    assert tomllib.loads(H.cfg.read_text()) == tomllib.loads(cfg or '')


def test_stale_plugin_is_re_added_and_re_trusted(H):
    """A cache that differs from the repo: doctor says stale, install re-adds the plugin. The rows were written for the
    repo's content, so they fit again; stale rows are rewritten."""
    H.cfg.write_text(CONFIG)
    H.cli('install')
    hook = next(H.cache.rglob('cxu_hook.py'))
    hook.write_text(hook.read_text() + '\n')
    out = H.cli('doctor', ok=False)
    assert 'FAIL  plugin hooks trusted: untrusted or stale' in out and 'FAIL  plugin cache matches the repo' in out
    out = H.cli('install')
    assert 'do    plugin: codex plugin add' in out and 'ok    hook trust' in out and 'ok    config block' in out
    assert 'FAIL' not in out and len(H.ours()) == 5
    H.cfg.write_text(H.cfg.read_text().replace('trusted_content_hash = "sha256:0', 'trusted_content_hash = "sha256:f'))
    out = H.cli('install')
    assert 'ok    plugin\n' in out and 'do    hook trust' in out and 'FAIL' not in out and len(H.ours()) == 5


def test_marketplace_from_another_checkout_is_re_pointed(H):
    """An empty config is the worst case: the marketplace table is the one right after the block."""
    H.cfg.write_text('')
    H.cli('install')
    H.cfg.write_text(H.cfg.read_text().replace(f'source = "{REPO}/marketplace"', 'source = "/tmp/elsewhere/marketplace"'))
    out = H.cli('install')
    assert 'do    marketplace (was /tmp/elsewhere/marketplace)' in out and 'do    config block' in out and 'FAIL' not in out
    assert tomllib.loads(H.cfg.read_text())['marketplaces']['codex-ultra-local']['source'] == str(REPO / 'marketplace')
    assert 'do  ' not in H.cli('install')


def test_uninstall_restores_config_and_removes_our_files(H):
    H.cfg.write_text(CONFIG)
    H.cli('install')
    (H.home / 'plugins' / 'data' / 'codex-ultra-codex-ultra-local').mkdir(parents=True)
    out = H.cli('uninstall', '--dry-run')
    assert 'would plugin: codex plugin remove' in out and BLOCK.splitlines()[0] in H.cfg.read_text()
    H.cli('uninstall')
    assert H.cfg.read_text() == CONFIG
    assert not (H.data / 'codex-ultra').exists() and not H.cache.exists() and not (H.home / 'plugins' / 'data' / 'codex-ultra-codex-ultra-local').exists()
    assert all(s in H.cli('uninstall') for s in ('ok    plugin\n', 'ok    marketplace\n', 'ok    config block and trust rows\n'))


def test_uninstall_removes_rows_written_by_codex(H):
    """The TUI's trust write (config/batchWrite) adds a [hooks.state] header and rows in this layout (report 19)."""
    H.cfg.write_text(CONFIG.replace('\n[hooks.state."/x/hooks.json:stop:0:0"]\ntrusted_hash = "sha256:00"\n', ''))
    before = H.cfg.read_text()
    H.cli('install')
    txt = ''.join(l for l in H.cfg.read_text().splitlines(True) if 'codex-ultra@' not in l and 'trusted_' not in l)
    H.cfg.write_text(txt + '\n[hooks.state]\n' + ''.join(
        f'\n[hooks.state."{PID}:hooks/hooks.json:{e}:0:0"]\ntrusted_hash = "sha256:1"\ntrusted_content_hash = "sha256:2"\n'
        for e in ('stop', 'session_start')))
    H.cli('uninstall')
    assert tomllib.loads(H.cfg.read_text()) == tomllib.loads(before)


def test_uninstall_refuses_a_hand_edited_block(H):
    H.cfg.write_text(CONFIG)
    H.cli('install')
    H.cfg.write_text(H.cfg.read_text().replace('max_concurrent_threads_per_session = 9', 'max_concurrent_threads_per_session = 4'))
    edited = H.cfg.read_text()
    assert 'edited by hand' in H.cli('uninstall', ok=False)
    assert H.cfg.read_text() == edited and H.cache.exists()
