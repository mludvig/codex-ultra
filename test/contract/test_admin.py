"""cxu_admin.py: install idempotence and refusal, trust rows, doctor, and byte-identical uninstall (PLAN §7, ADR 0020).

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

REPO = Path(__file__).resolve().parents[2]
ADMIN = REPO / 'tools' / 'cxu_admin.py'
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

    def admin(self, cmd, apply=False, ok=True):
        r = subprocess.run([sys.executable, '-I', str(ADMIN), cmd, '--home', str(self.home)] + (['--apply'] if apply else []),
                           capture_output=True, text=True, timeout=60,
                           env={'PATH': os.environ['PATH'], 'HOME': os.environ['HOME'], 'XDG_DATA_HOME': str(self.data)})
        assert (r.returncode == 0) == ok, r.stdout + r.stderr
        return r.stdout + r.stderr

    def backups(self):
        return sorted(self.home.glob('config.toml.cxu-bak-*'))

    def plugin(self, enabled=True):
        """The plugin as `codex plugin add` leaves it: a cache copy and an enabled row."""
        shutil.copytree(REPO / 'marketplace' / 'plugins' / 'codex-ultra', self.home / 'plugins' / 'cache' /
                        'codex-ultra-local' / 'codex-ultra' / '0.1.0')
        if enabled:
            with open(self.cfg, 'a') as f:
                f.write(f'\n[plugins."{PID}"]\nenabled = true\n')


@pytest.fixture
def H():
    root = Path(f'/tmp/cxu-scratch-contract-{os.getpid()}-{uuid.uuid4().hex[:6]}')
    h = Home(root)
    yield h
    shutil.rmtree(root, ignore_errors=True)


def test_install_dry_run_then_apply_then_idempotent(H):
    H.cfg.write_text(CONFIG)
    out = H.admin('install')
    assert '+[features.code_mode]' in out and 'dry run' in out and 'runtime: install' in out
    assert H.cfg.read_text() == CONFIG and not H.backups() and not H.data.exists()
    H.admin('install', apply=True)
    new = H.cfg.read_text()
    assert new == CONFIG.replace('# the provider', BLOCK + '\n# the provider', 1)  # before the comments over the first table
    want = tomllib.loads(CONFIG)
    want['features'].update(tomllib.loads(BLOCK)['features'])
    assert tomllib.loads(new) == want
    assert [b.read_text() for b in H.backups()] == [CONFIG]
    rt = H.data / 'codex-ultra' / 'runtime'
    src = (REPO / 'runtime' / 'cxu.js').read_bytes()
    assert os.readlink(rt / 'current') == '0.1.0' and (rt / 'current' / 'cxu.js').read_bytes() == src
    man = json.loads((rt / '0.1.0' / 'manifest.json').read_text())
    assert man['version'] == '0.1.0' and man['sha256']['cxu.js'].startswith('sha256:')
    assert 'nothing to change' in H.admin('install', apply=True)
    assert H.cfg.read_text() == new and len(H.backups()) == 1


@pytest.mark.parametrize('clash', ['[features.code_mode]\nenabled = true\n', '[features]\nmulti_agent_v2.enabled = true\n',
                                   'features.code_mode = true\n'])
def test_install_refuses_existing_tables(H, clash):
    H.cfg.write_text(clash)
    out = H.admin('install', apply=True, ok=False)
    assert 'merge these keys into it by hand' in out and H.cfg.read_text() == clash and not H.backups()


@pytest.mark.parametrize('cfg', ['', 'model = "m"\n', None])
def test_install_round_trip_without_tables(H, cfg):
    if cfg is not None:
        H.cfg.write_text(cfg)
    H.admin('install', apply=True)
    assert BLOCK in H.cfg.read_text()
    H.admin('uninstall', apply=True)
    assert H.cfg.read_text() == (cfg or '')


def test_trust_doctor_and_byte_identical_uninstall(H):
    H.cfg.write_text(CONFIG)
    H.admin('install', apply=True)
    H.plugin()
    out = H.admin('doctor', ok=False)
    assert 'FAIL  plugin hooks trusted' in out and 'ok    managed block present' in out
    H.admin('trust', apply=True)
    st = tomllib.loads(H.cfg.read_text())['hooks']['state']
    assert len([k for k in st if k.startswith(PID + ':')]) == 5 and '/x/hooks.json:stop:0:0' in st
    out = H.admin('doctor')
    assert 'FAIL' not in out and 'ok    plugin hooks trusted: 5 hooks' in out
    assert 'nothing to change' in H.admin('trust', apply=True)
    # a plugin update changes the content hash: doctor says stale, trust rewrites the rows without duplicates
    hook = next((H.home / 'plugins' / 'cache').rglob('cxu_hook.py'))
    hook.write_text(hook.read_text() + '\n')
    out = H.admin('doctor', ok=False)
    assert 'FAIL  plugin hooks trusted: untrusted or stale' in out and 'FAIL  plugin cache matches the repo' in out
    H.admin('trust', apply=True)
    assert 'ok    plugin hooks trusted' in H.admin('doctor', ok=False)
    H.admin('uninstall', apply=True)
    assert H.cfg.read_text() == CONFIG + f'\n[plugins."{PID}"]\nenabled = true\n'


def test_uninstall_removes_rows_written_by_codex(H):
    """The TUI's trust write (config/batchWrite) adds a [hooks.state] header and rows in this layout (report 19)."""
    H.cfg.write_text(CONFIG.replace('\n[hooks.state."/x/hooks.json:stop:0:0"]\ntrusted_hash = "sha256:00"\n', ''))
    before = H.cfg.read_text()
    H.admin('install', apply=True)
    with open(H.cfg, 'a') as f:
        f.write('\n[hooks.state]\n' + ''.join(f'\n[hooks.state."{PID}:hooks/hooks.json:{e}:0:0"]\ntrusted_hash = "sha256:1"\n'
                                              f'trusted_content_hash = "sha256:2"\n' for e in ('stop', 'session_start')))
    H.admin('uninstall', apply=True)
    assert H.cfg.read_text() == before


def test_uninstall_refuses_a_hand_edited_block(H):
    H.cfg.write_text(CONFIG)
    H.admin('install', apply=True)
    H.cfg.write_text(H.cfg.read_text().replace('max_concurrent_threads_per_session = 9', 'max_concurrent_threads_per_session = 4'))
    edited = H.cfg.read_text()
    assert 'edited by hand' in H.admin('uninstall', apply=True, ok=False)
    assert H.cfg.read_text() == edited


def test_trust_needs_the_installed_plugin(H):
    H.cfg.write_text(CONFIG)
    assert 'codex plugin add' in H.admin('trust', ok=False)
