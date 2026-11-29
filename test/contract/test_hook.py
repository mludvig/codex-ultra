"""Golden stdin -> stdout cases for the plugin hook (PLAN §8). Each case pipes one hook event into cxu_hook.py.

usage: python3 -m pytest test/contract
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / 'marketplace' / 'plugins' / 'codex-ultra'
HOOK = PLUGIN / 'hooks' / 'cxu_hook.py'
sys.path.insert(0, str(REPO / 'tools'))
import hookhash  # noqa: E402

FULL = (PLUGIN / 'text' / 'FULL.md').read_text().strip()
LOADER = next(line for line in FULL.splitlines() if line.startswith('const cxu = '))
TXT = {n: (PLUGIN / 'text' / f'{n}.md').read_text().strip() for n in ('SPARSE', 'EXIT', 'KEYWORD', 'CHILD')}


class Env:
    """A scratch CODEX_HOME + PLUGIN_DATA, the runtime registry the hook derives from CODEX_HOME, and a project dir."""

    def __init__(self, root):
        self.root = root
        self.home = os.path.realpath(root / 'home')
        self.data = root / 'data'
        base = Path(f'/tmp/codex-ultra-{os.getuid()}')
        base.mkdir(mode=0o700, exist_ok=True)  # as the runtime makes it (cxu.js ENV_CMD)
        self.state = base / ('.' + hashlib.sha256(self.home.encode()).hexdigest()[:12])  # ADR 0023
        self.sid = str(uuid.uuid4())
        self.project = base / f'contract_{self.sid[:8]}'
        self.n = 0

    def hook(self, ev, **kw):
        p = dict({'hook_event_name': ev, 'session_id': self.sid, 'cwd': str(self.root), 'transcript_path': '/x.jsonl'}, **kw)
        r = subprocess.run([sys.executable, '-I', str(HOOK)], input=json.dumps(p), capture_output=True, text=True, timeout=20,
                           env={'PATH': os.environ['PATH'], 'HOME': os.environ['HOME'], 'CODEX_HOME': self.home,
                                'PLUGIN_DATA': str(self.data), 'PLUGIN_ROOT': str(PLUGIN)})
        assert r.returncode == 0 and not r.stderr, r.stderr
        return json.loads(r.stdout) if r.stdout.strip() else None

    def prompt(self, text, turn=None):
        """A UPS; a new turn unless `turn` names an earlier one (a steer)."""
        if turn is None:
            self.n += 1
            turn = f't{self.n}'
        return self.hook('UserPromptSubmit', prompt=text, turn_id=turn)

    def session(self):
        return json.loads((self.data / 'sessions' / f'{self.sid}.json').read_text())

    def thread(self, status, run_id='wf_abc', name='rev'):
        d = self.state / 'threads'
        d.mkdir(parents=True, exist_ok=True)
        run_dir = self.project / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (d / f'{self.sid}.json').write_text(json.dumps({'runId': run_id, 'name': name, 'repoKey': self.project.name,
                                                         'runDir': str(run_dir), 'status': status}))
        return run_dir


@pytest.fixture
def E():
    root = Path(f'/tmp/codex-ultra/contract/{os.getpid()}-{uuid.uuid4().hex[:6]}')
    (root / 'home').mkdir(parents=True)
    e = Env(root)
    yield e
    for d in (e.state, e.project, root):
        shutil.rmtree(d, ignore_errors=True)
    try:
        root.parent.rmdir()
    except OSError:
        pass


def ctx(out):
    return (out or {}).get('hookSpecificOutput', {}).get('additionalContext', '')


def blocked(out):
    return (out or {}).get('decision') == 'block'


# ---------------- SessionStart ----------------
def test_mode_off_by_default_injects_nothing(E):
    assert E.hook('SessionStart', source='startup') is None
    assert E.prompt('review this repo') is None


def test_default_on_gives_full_at_startup_and_resume_dedupes(E):
    out = E.prompt('ultra default on')
    assert not blocked(out) and 'new sessions now start with the mode on' in ctx(out)
    E.sid = str(uuid.uuid4())  # a new session
    assert ctx(E.hook('SessionStart', source='startup')) == FULL
    assert '<!-- cxu:full v1 -->' in FULL
    assert E.hook('SessionStart', source='resume') is None  # FULL already in this context
    assert ctx(E.hook('SessionStart', source='compact')) == FULL  # compaction dropped it
    assert E.hook('SessionStart', source='resume') is None


def test_resume_line_names_an_unfinished_run(E):
    E.thread('running')
    out = E.hook('SessionStart', source='resume')
    assert ctx(out) == ('codex-ultra: workflow run wf_abc (rev) in this session is running; '
                        '`ultra resume` continues it and `ultra cancel` stops it.')
    E.thread('completed')
    assert E.hook('SessionStart', source='resume') is None


# ---------------- UserPromptSubmit: toggles (ADR 0021: never blocked, the model relays the banner) ----------------
def note(banner):
    return (f"[codex-ultra hook] The user's message is a codex-ultra command and is already handled: {banner} "
            "Tell the user this in one sentence and take no other action this turn.")


def test_on_off_status_banners_and_cadence(E):
    out = E.prompt('ultra on')
    assert not blocked(out) and ctx(out) == FULL + '\n\n' + note('codex-ultra: mode ON for this session.')
    out = E.prompt('ULTRA status.')
    assert not blocked(out) and ctx(out) == note('codex-ultra: mode ON for this session (new sessions: off). '
                                                 'No workflow run in this session.')
    outs = [E.prompt(f'task {i}') for i in range(11)]
    assert [ctx(o) for o in outs[:10]] == [''] * 10 and ctx(outs[10]) == TXT['SPARSE']  # SPARSE at the 11th prompt
    out = E.prompt('$ultra off')
    assert not blocked(out) and ctx(out) == TXT['EXIT'] + '\n\n' + note('codex-ultra: mode OFF for this session.')
    assert E.prompt('next') is None  # EXIT only once


def test_on_warns_when_the_session_is_read_only(E):
    """Report 23: under Codex's :read-only profile the runtime cannot write its state; `ultra on` says so."""
    tr = E.root / 'rollout.jsonl'
    root = {'path': {'type': 'special', 'value': {'kind': 'root'}}, 'access': 'read'}
    tmp = {'path': {'type': 'special', 'value': {'kind': 'slash_tmp'}}, 'access': 'write'}
    tc = lambda *es: json.dumps({'type': 'turn_context', 'payload': {'permission_profile': {
        'type': 'managed', 'file_system': {'type': 'restricted', 'entries': list(es)}}}})
    tr.write_text('\n'.join([json.dumps({'type': 'session_meta', 'payload': {}}), tc(root), '{"type":"event_msg"}']) + '\n')
    out = E.hook('UserPromptSubmit', prompt='ultra on', turn_id='t1', transcript_path=str(tr))
    assert "Warning: this session's sandbox is read-only" in ctx(out) and '/permissions' in ctx(out)
    with tr.open('a') as f:
        f.write(tc(root, tmp) + '\n')  # the user switched with /permissions
    assert ctx(E.hook('UserPromptSubmit', prompt='ultra on', turn_id='t2', transcript_path=str(tr))) == note(
        'codex-ultra: mode ON for this session.')


def test_status_shows_phase_and_counts_from_progress(E):
    run_dir = E.thread('running')
    (run_dir / 'progress.json').write_text(json.dumps({'phase': 'Review', 'counts': {'agents': 5, 'ok': 2, 'failed': 0, 'running': 3}}))
    out = E.prompt('ultra status')
    assert ctx(out) == note("codex-ultra: mode OFF for this session (new sessions: off). Latest workflow run wf_abc (rev): "
                            "running, phase 'Review', agents 5, ok 2, failed 0, running 3.")
    assert 'resume waiting' not in ctx(out)  # a typed toggle must not send the model to wait on an orphaned cell


def test_steer_is_never_blocked(E):
    """ADR 0019: a UPS with an already seen turn_id is a steer; blocking it would end the running turn."""
    E.prompt('ultra on')
    assert E.prompt('review the repo') is None
    run_dir = E.thread('running')
    (run_dir / 'progress.json').write_text(json.dumps({'phase': 'Scan', 'counts': {'agents': 1, 'running': 1}}))
    turn = f't{E.n}'
    out = E.prompt('ultra status', turn=turn)
    assert not blocked(out)
    assert "Latest workflow run wf_abc (rev): running, phase 'Scan'" in ctx(out)
    assert 'resume waiting on it' in ctx(out)
    out = E.prompt('ultra off', turn=turn)
    assert not blocked(out) and 'mode OFF' in ctx(out) and 'keeps going; `ultra cancel` stops it' in ctx(out)
    assert TXT['EXIT'] not in ctx(out)  # deferred: the running turn keeps waiting on its cell
    assert E.prompt('please also check docs', turn=turn) is None  # a plain steer: no injection
    assert ctx(E.prompt('next turn')) == TXT['EXIT']


def test_steer_on_defers_full_to_the_next_turn(E):
    E.prompt('hello')
    out = E.prompt('ultra on', turn='t1')
    assert not blocked(out) and FULL not in ctx(out) and 'mode ON' in ctx(out)
    assert ctx(E.prompt('next')) == FULL


def test_resume_and_cancel_pass_through_with_a_run_and_relay_a_banner_without(E):
    out = E.prompt('ultra resume')
    assert not blocked(out) and ctx(out) == note('codex-ultra: no unfinished workflow run in this session.')
    assert 'no unfinished workflow run' in ctx(E.prompt('ultra cancel'))
    run_dir = E.thread('incomplete')
    out = E.prompt('ultra resume')
    assert not blocked(out)
    assert "`runId: 'wf_abc'` added" in ctx(out) and f'{run_dir}/script.js' in ctx(out)
    out = E.prompt('ultra cancel')
    assert not blocked(out) and "text(await cxu.cancel('wf_abc'));" in ctx(out)
    loader = next(line for line in FULL.splitlines() if line.startswith('const cxu = '))
    assert loader in ctx(out)  # the cancel cell loads the runtime exactly like the FULL template


# ---------------- UserPromptSubmit: keyword and filters ----------------
@pytest.mark.parametrize('prompt,hit', [
    ('ultracode: review the auth flow', True),
    ('please ULTRACODE this', True),
    ('see `ultracode` docs', False),
    ('"ultracode" is a word', False),
    ('open src/ultracode/x.py', False),
    ('ultracode.py is broken', False),
    ('is ultracode? on', False),
    ('/ultracode do it', False),
    ('pre-ultracode', False),
])
def test_keyword_matcher(E, prompt, hit):
    out = E.prompt(prompt)
    assert (ctx(out) == FULL + '\n\n' + TXT['KEYWORD']) if hit else out is None


def test_keyword_is_one_turn_when_off(E):
    assert ctx(E.prompt('ultracode review it')) == FULL + '\n\n' + TXT['KEYWORD']
    assert ctx(E.prompt('ultracode again')) == TXT['KEYWORD']  # FULL already in context
    assert ctx(E.prompt('thanks')) == TXT['EXIT']


def test_children_and_memory_agent_skipped(E):
    E.prompt('ultra on')
    assert E.hook('UserPromptSubmit', prompt='ultra off', turn_id='c1', agent_id='a1') is None
    assert E.session()['on'] is True
    mem = E.root / 'memories'
    mem.mkdir()
    assert E.hook('SessionStart', source='startup', transcript_path=None, cwd=str(mem)) is None
    assert E.hook('UserPromptSubmit', prompt='ultra off', turn_id='m1', transcript_path=None, cwd=str(mem)) is None
    assert E.session()['on'] is True


# ---------------- PreToolUse (ADR 0007) ----------------
def spawn(E, name, fork='none', agent_id=None):
    kw = {'agent_id': agent_id} if agent_id else {}
    return E.hook('PreToolUse', tool_name='collaborationspawn_agent', turn_id='t9',
                  tool_input={'task_name': name, 'message': 'm', 'fork_turns': fork}, **kw)


def test_lever_b_denies_every_child_spawn(E):
    out = spawn(E, 'scan_ab12cd_1', agent_id='child-1')
    assert out['hookSpecificOutput']['permissionDecision'] == 'deny'
    assert 'may not spawn further sub-agents' in out['hookSpecificOutput']['permissionDecisionReason']


def test_root_rule_only_while_on(E):
    assert spawn(E, 'helper') is None  # mode off: ad-hoc root spawns allowed
    E.prompt('ultra on')
    assert spawn(E, 'scan_ab12cd_1') is None
    for name, fork in (('helper', 'none'), ('scan_ab12cd_1', 'all'), ('Scan_ab12cd_1', 'none'), ('scan_ab12c_1', 'none')):
        out = spawn(E, name, fork)
        assert out['hookSpecificOutput']['permissionDecision'] == 'deny', (name, fork)
    assert E.hook('PreToolUse', tool_name='Bash', tool_input={'command': 'ls'}) is None


# ---------------- SubagentStart ----------------
def test_child_text_only_for_runtime_children(E):
    rollout = E.root / 'child.jsonl'
    rollout.write_text(json.dumps({'type': 'session_meta', 'payload': {'agent_path': '/root/scan_ab12cd_1'}}) + '\n{}\n')
    assert E.hook('SubagentStart', agent_id='a1', agent_type='default', transcript_path=str(rollout)) is None
    (E.state / 'names').mkdir(parents=True)
    (E.state / 'names' / 'scan_ab12cd_1').write_text('{}')
    assert ctx(E.hook('SubagentStart', agent_id='a1', agent_type='default', transcript_path=str(rollout))) == TXT['CHILD']
    assert E.hook('SubagentStart', agent_id='a1', agent_type='default', transcript_path=str(E.root / 'missing')) is None


# ---------------- Stop (ADR 0012) ----------------
def test_stop_guard_blocks_once_per_epoch(E):
    stop = lambda **kw: E.hook('Stop', turn_id='t1', stop_hook_active=kw.get('active', False), last_assistant_message='ok')
    assert stop() is None  # no run
    E.thread('running')
    out = stop()
    assert blocked(out) and 'wf_abc (rev) in this session is still running' in out['reason']
    assert "`runId: 'wf_abc'` added" in out['reason'] and 'wait({cell_id:' in out['reason'] and not set('<>&') & set(out['reason'])
    assert stop() is None  # same epoch
    time.sleep(0.01)
    E.thread('running')  # a cell took the run again
    assert stop(active=True) is None  # never re-block a continuation
    assert blocked(stop())
    for s in ('completed', 'incomplete', 'paused', 'cancelled', 'failed'):
        time.sleep(0.01)
        E.thread(s)
        assert stop() is None, s


def test_unsafe_state_dir_is_ignored(E):
    """The hook trusts /tmp/codex-ultra-$UID only if it is a real dir owned by the user (ADR 0011)."""
    E.thread('running')
    src = HOOK.read_text().replace("f'/tmp/codex-ultra-{os.getuid()}'", repr(str(E.root / 'link')))
    (E.root / 'link').symlink_to(E.state.parent)
    patched = E.root / 'hooks' / 'cxu_hook.py'
    patched.parent.mkdir()
    patched.write_text(src)
    (E.root / 'text').symlink_to(PLUGIN / 'text')
    r = subprocess.run([sys.executable, '-I', str(patched)], capture_output=True, text=True, timeout=20,
                       input=json.dumps({'hook_event_name': 'Stop', 'session_id': E.sid, 'stop_hook_active': False}),
                       env={'PATH': os.environ['PATH'], 'HOME': os.environ['HOME'], 'CODEX_HOME': E.home, 'PLUGIN_DATA': str(E.data)})
    assert r.returncode == 0 and r.stdout == '', (r.stdout, r.stderr)


# ---------------- hooks.json ----------------
def test_hooks_json_is_valid_and_minimal():
    hj = json.loads((PLUGIN / 'hooks' / 'hooks.json').read_text())
    assert set(hj['hooks']) == {'SessionStart', 'UserPromptSubmit', 'PreToolUse', 'SubagentStart', 'Stop'}
    for ev, groups in hj['hooks'].items():
        assert len(groups) == 1 and len(groups[0]['hooks']) == 1
        h = groups[0]['hooks'][0]
        assert h['command'] == 'python3 -I "$PLUGIN_ROOT/hooks/cxu_hook.py"' and h['timeout'] == 10
        assert groups[0].get('matcher') == ('collaborationspawn_agent' if ev == 'PreToolUse' else None)
        assert h.get('additionalContextLimit') == (0 if ev in ('SessionStart', 'UserPromptSubmit') else None)
    rows = hookhash.compute(hj['hooks'], 'codex-ultra@codex-ultra-local:hooks/hooks.json')
    assert len(rows) == 5 and all(d.startswith('sha256:') for _, d in rows)
    man = json.loads((PLUGIN / '.codex-plugin' / 'plugin.json').read_text())
    mkt = json.loads((REPO / 'marketplace' / '.agents' / 'plugins' / 'marketplace.json').read_text())
    assert man['name'] == 'codex-ultra' and mkt['name'] == 'codex-ultra-local'
    assert mkt['plugins'][0]['source'] == {'source': 'local', 'path': './plugins/codex-ultra'}


# ---------------- refine (ADR 0025) ----------------
def test_refine_reply_is_recorded_only_while_a_run_awaits(E):
    answer = E.state / 'threads' / f'{E.sid}.answer.json'
    E.thread('running')
    assert E.prompt('Q1 b') is None and not answer.exists()
    E.thread('awaiting_confirmation', run_id='wf_ref', name='refine')
    assert E.prompt('ultra status') is not None and not answer.exists()  # a command is not a reply
    assert E.prompt('also this', turn=f't{E.n}') is None and not answer.exists()  # nor is a steer
    c = ctx(E.prompt('Q1 b, rest default'))  # recorded, and the model is told what to do with it
    assert json.loads(answer.read_text()) == {'runId': 'wf_ref', 'prompt': 'Q1 b, rest default', 'turn_id': f't{E.n}'}
    assert "text(await cxu.refine({ runId: 'wf_ref' }));" in c and LOADER in c
    assert "cxu.cancel('wf_ref')" in c and 'about something else, do not continue the run' in c
    E.thread('completed', run_id='wf_ref', name='refine')
    answer.unlink()
    assert E.prompt('thanks') is None and not answer.exists()


def test_refine_stop_resumes_and_cancels_like_a_run(E):
    answer = E.state / 'threads' / f'{E.sid}.answer.json'
    E.thread('awaiting_confirmation', run_id='wf_ref', name='refine')
    assert 'wf_ref (refine) in this session is awaiting_confirmation' in ctx(E.hook('SessionStart', source='resume'))
    E.prompt('what does Q1 mean?')  # recorded as the reply, but it was off-topic
    assert answer.exists()
    c = ctx(E.prompt('ultra resume'))
    assert not answer.exists()  # so the resumed run asks again instead of taking it
    assert "text(await cxu.refine({ runId: 'wf_ref' }));" in c and LOADER in c and 'cxu.main' not in c
    c = ctx(E.prompt('ultra cancel'))
    assert "text(await cxu.cancel('wf_ref'));" in c
    E.thread('running', run_id='wf_ref', name='refine')
    r = E.hook('Stop')['reason']
    assert "cxu.refine({ runId: 'wf_ref' })" in r and not set('<>&') & set(r)  # report 19


def test_refine_skill_carries_the_full_rules():
    import re
    skill = (PLUGIN / 'skills' / 'refine' / 'SKILL.md').read_text()
    js = (REPO / 'runtime' / 'cxu.js').read_text()
    loader = next(line for line in FULL.splitlines() if line.startswith('const cxu = '))
    assert re.search(r"^const LOADER = '(.*)';$", js, re.M).group(1).replace("\\'", "'") == loader
    assert '\n' + loader + '\n' in skill
    for rule in ("Do not add an `// @exec:` pragma line to a workflow cell and never call `yield_control()` in it: this "
                 "session's default exec yield is configured so that the cell waits for the whole workflow and returns its "
                 "result in one response.",
                 'wait({cell_id: "<the running cell id>", yield_time_ms: 1800000})',
                 "(If you are a sub-agent whose task came from a workflow script, ignore this whole section and just do your task.)"):
        assert rule in FULL and rule in skill, rule
    assert skill.startswith('---\nname: refine\ndescription: ')
    assert 'allow_implicit_invocation: false' in (PLUGIN / 'skills' / 'refine' / 'agents' / 'openai.yaml').read_text()
