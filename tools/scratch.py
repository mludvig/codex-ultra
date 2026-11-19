"""Scratch CODEX_HOME builder and safety guards for codex-ultra probes and tests.

Every home lives under /tmp/cxu-scratch-*/. The user's ~/.codex/config.toml is read, never written.
The copy drops [mcp_servers.*] and [hooks.*] tables, sets memories = false, and gets the same managed
block the installer will write (ADR 0002), so probes see the configuration users will run.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hookhash  # noqa: E402

USER_HOME = os.path.realpath(os.path.expanduser('~/.codex'))
SCRATCH_PREFIX = '/tmp/cxu-scratch-'

# ADR 0002: the managed block. Hint texts are the ones tested in reports 14-16 (mkhome.py).
MANAGED_BLOCK = '''# >>> codex-ultra (managed block; do not edit by hand)
[features.code_mode]
enabled = true
default_exec_yield_time_ms = 1800000

[features.multi_agent_v2]
enabled = true
non_code_mode_only = false
max_concurrent_threads_per_session = 9
root_agent_usage_hint_text = "Collaboration tools (spawn_agent, list_agents, followup_task, send_message, interrupt_agent) are callable from inside exec cells as tools.collaboration__<name>. Never call wait_agent from inside an exec cell; poll list_agents instead."
multi_agent_mode_hint_text = "Spawn sub-agents only when the user, AGENTS.md, a skill, or a running workflow script asks for it."
# <<< codex-ultra
'''


def daemon_socket(home):
    """Daemon socket path Codex derives for a CODEX_HOME (verified against the user's live link)."""
    link = os.path.join(home, 'app-server-control', 'app-server-control.sock')
    return f'/tmp/codex-daemon-{os.getuid()}/' + hashlib.sha256(link.encode()).hexdigest()


def registry_dir(home):
    """The runtime's threads/ and names/ dir for a CODEX_HOME (cxu.js ENV_CMD, ADR 0023)."""
    return f'/tmp/codex-ultra-{os.getuid()}/.' + hashlib.sha256(os.path.realpath(home).encode()).hexdigest()[:12]


def project_dir(work):
    """The runtime's run dirs for a work dir that is a git toplevel (cxu.js ENV_CMD repoKey, ADR 0023)."""
    r = os.path.realpath(work)
    return (f'/tmp/codex-ultra-{os.getuid()}/' + re.sub(r'[^A-Za-z0-9._-]', '_', os.path.basename(r))[:24] + '_'
            + hashlib.sha256(r.encode()).hexdigest()[:8])


def sandbox_path(binary, base):
    """PATH with a codex-linux-sandbox alias for binary. Codex makes no alias for a CODEX_HOME under /tmp, so a sandboxed
    command fails with `bwrap: execvp codex-linux-sandbox` unless the caller's PATH already holds one (report 21, finding 2)."""
    d = os.path.join(base, 'sandbox-bin')
    os.makedirs(d, exist_ok=True)
    link = os.path.join(d, 'codex-linux-sandbox')
    if os.path.lexists(link):
        os.unlink(link)
    os.symlink(os.path.realpath(binary), link)
    return d + os.pathsep + os.environ.get('PATH', '')


def assert_scratch_home(home):
    """Refuse any home that is not a fresh scratch dir or whose socket could be the user's."""
    real = os.path.realpath(home)
    assert real.startswith(SCRATCH_PREFIX), f'not a scratch home: {real}'
    assert not real.startswith(USER_HOME), real
    assert daemon_socket(real) != daemon_socket(USER_HOME), 'socket collides with the user daemon'
    return real


def assert_socket_is_scratch(home):
    """Call before connecting to a daemon socket: the home's link must point at its own hash."""
    real = assert_scratch_home(home)
    link = os.path.join(real, 'app-server-control', 'app-server-control.sock')
    target = os.readlink(link)
    assert target == daemon_socket(real), f'socket link {target} is not keyed to {real}'
    return target


def strip_user_config(text, model_provider=None):
    """User config minus [mcp_servers*] and [hooks*] tables and the user's own codex-ultra install (its managed
    block, marketplace and plugin tables), with memories off. A scratch home then installs codex-ultra itself."""
    out, skip, block = [], False, False
    for line in text.splitlines(keepends=True):
        if line.rstrip() in (MANAGED_BLOCK.splitlines()[0], MANAGED_BLOCK.splitlines()[-1]):
            block = line.startswith('# >>>')
            continue
        m = re.match(r'^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*(#.*)?$', line)
        if m:
            name = m.group(1).strip()
            skip = name.strip('"').startswith(('mcp_servers', 'hooks')) or \
                name in ('marketplaces.codex-ultra-local', 'plugins."codex-ultra@codex-ultra-local"')
        if skip or block:
            continue
        if re.match(r'^\s*memories\s*=', line):
            line = 'memories = false\n'
        if model_provider and re.match(r'^\s*model_provider\s*=', line):
            line = f'model_provider = "{model_provider}"\n'
        out.append(line)
    return ''.join(out)


def mock_provider_block(port):
    return f'''
[model_providers.cxumock]
name = "cxumock"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
env_key = "CXU_MOCK_KEY"
request_max_retries = 0
stream_max_retries = 0
'''


def dump_catalog(binary, path):  # ADR 0017
    """Write the model catalog the user's own provider sees (`codex debug models`, stripped home).

    A mock-provider home must load this through model_catalog_json. Otherwise Codex uses the OpenAI
    catalog, where the user's model slug is unknown, and children get no collaboration tools.
    """
    home = make_home(os.path.join(os.path.dirname(path), 'catalog-home'))
    p = subprocess.run([binary, 'debug', 'models'], env=dict(os.environ, CODEX_HOME=home),
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=True)
    json.loads(p.stdout)
    with open(path, 'w') as f:
        f.write(p.stdout)
    return path


def make_home(home, *, mock_port=None, catalog=None, hooks=None, trust_hooks=True, trusted_dirs=(),
              managed=True, extra_toml=''):
    """Create a scratch CODEX_HOME. hooks: dict for hooks.json ({'hooks': {...}}) or None.

    Returns the home's real path. With mock_port the model provider is a loopback mock; pass the
    dump_catalog() file as catalog so the mock sees the production catalog entry for the model.
    """
    os.makedirs(home, exist_ok=True)
    home = assert_scratch_home(home)
    assert not os.path.lexists(daemon_socket(home)), 'socket already exists for a fresh home'
    with open(os.path.join(USER_HOME, 'config.toml')) as f:
        txt = strip_user_config(f.read(), 'cxumock' if mock_port else None)
    if mock_port:
        if not re.search(r'(?m)^model_provider\s*=', txt):
            txt = 'model_provider = "cxumock"\n' + txt
        txt += mock_provider_block(mock_port)
    if catalog:
        txt = f'model_catalog_json = "{os.path.realpath(catalog)}"\n' + txt
    if managed:
        txt += '\n' + MANAGED_BLOCK
    for d in trusted_dirs:
        txt += f'\n[projects."{os.path.realpath(d)}"]\ntrust_level = "trusted"\n'
    txt += extra_toml
    if hooks is not None:
        hp = os.path.join(home, 'hooks.json')
        s = json.dumps(hooks, indent=1)
        json.loads(s)
        with open(hp, 'w') as f:
            f.write(s)
        if trust_hooks:
            for key, h in hookhash.compute(hooks['hooks'], hp):
                txt += f'\n[hooks.state."{key}"]\ntrusted_hash = "{h}"\n'
    cfg = tomllib.loads(txt)  # fail loudly on invalid TOML
    assert 'mcp_servers' not in cfg
    assert cfg.get('features', {}).get('memories') in (None, False)
    with open(os.path.join(home, 'config.toml'), 'w') as f:
        f.write(txt)
    return home
