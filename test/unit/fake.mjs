// Test doubles for runtime/cxu.js under node: a fake Codex `tools` object whose children are timers.
// exec_command runs real bash (so the 128 KiB argv limit and the state-dir shell code are exercised), with a
// scratch CODEX_HOME and work dir per test: the runtime's registry /tmp/codex-ultra-$UID/.<hash>/ and its project dir
// /tmp/codex-ultra-$UID/<repoKey>/ are then private to the test (ADR 0023). Every scratch env is removed after the file.
import { readFileSync, writeFileSync, renameSync, mkdirSync, rmSync, rmdirSync, realpathSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { after } from 'node:test';

export const SRC = readFileSync(new URL('../../runtime/cxu.js', import.meta.url), 'utf8');
export const AF = (async () => {}).constructor;
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const rnd = (a, b) => a + Math.floor(Math.random() * (b - a));
export const sha = (s) => createHash('sha256').update(s).digest('hex');
export const jsonl = (p) => readFileSync(p, 'utf8').trim().split('\n').map((l) => JSON.parse(l));

let homeN = 0;
const envs = [];
after(() => { for (const e of envs) e.cleanup(); try { rmdirSync('/tmp/codex-ultra/unit'); } catch { /* another test file still runs */ } });
export function scratch(tag, thread = '') {
  const root = `/tmp/codex-ultra/unit/${process.pid}-${tag}-${++homeN}`;
  rmSync(root, { recursive: true, force: true });
  mkdirSync(root + '/home', { recursive: true }); mkdirSync(root + '/w', { recursive: true });
  const home = realpathSync(root + '/home'), work = realpathSync(root + '/w');
  const uidDir = `/tmp/codex-ultra-${process.getuid()}`;
  const state = uidDir + '/.' + sha(home).slice(0, 12);
  const repoKey = 'w_' + sha(work).slice(0, 8), project = uidDir + '/' + repoKey;
  const env = { root, home, work, state, repoKey, project, thread, runDir: (id) => `${project}/${id}`,
    cleanup() { for (const d of [state, project, root]) rmSync(d, { recursive: true, force: true }); } };
  envs.push(env);
  return env;
}

export const taskOf = (m) => { const i = m.indexOf('\nTask:\n'); return i < 0 ? m : m.slice(i + 7).replace(/^ {2}/gm, ''); };
const fileOf = (m) => (/RESULT_FILE (\S+)/.exec(m) || [])[1];

// Default child behaviour, chosen by markers in the task text. Returns what the turn does when its timer fires:
// { ms, write: <file content>, text: <final message>, status: <terminal status>, evict }.
export function defaultBehave(a, msg) {
  const t = a.task, first = a.turns === 1;
  const ms = +(/SLOW-(\d+)/.exec(t) || [])[1] || rnd(5, 40);
  if (/FAILCHILD/.test(t)) return { ms, status: { errored: 'simulated terminal error' } };
  if (/AUTHFAIL/.test(t)) return { ms, status: { errored: 'unexpected status 401 Unauthorized: the security token included in the request is expired' } };
  if (/INTERRUPT-ALWAYS/.test(t)) return { ms, status: 'interrupted' };
  if (/VANISH-ALWAYS/.test(t) || (/VANISH-ONCE/.test(t) && a.instance === 1)) return { ms, vanish: true };
  if (/BADJSON-ALWAYS/.test(t)) return { ms, write: 'not json, sorry' };
  if (/BADJSON-ONCE/.test(t) && first) return { ms, write: 'Here you go: {"n": "seven"}' };
  if (/FENCED/.test(t) && first) return { ms, write: '```json\n{"n": 7}\n```' };
  if (/BLOCKCHILD/.test(t)) return { ms, write: '  BLOCKED: pushing needs the user\'s approval\nNothing was changed.' };
  if (/SCHEMAOK/.test(t)) return { ms, write: JSON.stringify({ n: 7 }) };
  if (/NOFILE/.test(t)) return { ms, text: 'R(' + t.trim() + ')' };
  if (/BIGFILE/.test(t)) return { ms, write: a.big };
  return { ms, write: a.schema ? JSON.stringify({ n: 7 }) : 'R(' + t.trim() + ')' };
}

// opt: { behave, limit (thread cap), agents (share children across runtime loads = same session), dead: {v},
//        gate: {p} (while p is a promise every tool call waits for it: a cell whose turn ended, report 19) }
export function makeFake(env, opt = {}) {
  const agents = opt.agents || new Map();
  const dead = opt.dead || { v: false };
  const calls = { spawn: 0, spawnOk: 0, followup: 0, list: 0, exec: 0, interrupt: 0, names: [], maxActive: 0 };
  const behave = opt.behave || defaultBehave;
  const hang = () => new Promise(() => {});
  const isBusy = (s) => s === 'running' || s === 'pending_init';
  const activeN = () => [...agents.values()].filter((x) => !x.gone && isBusy(x.status)).length;
  const instances = opt.instances || new Map();
  function turn(a, message) {
    a.turns++; a.status = 'running';
    calls.maxActive = Math.max(calls.maxActive, activeN());
    const file = fileOf(message) || a.file; a.file = file;
    const r = behave(a, message);
    const myTurn = a.turns;
    setTimeout(() => {
      if (a.turns !== myTurn || a.status !== 'running') return; // interrupted or superseded mid-turn
      // A child may outlive its test (paused / incomplete / cancelled runs); its run dir may be gone by then.
      if (r.write != null && file) { try { writeFileSync(file + '.tmp', r.write); renameSync(file + '.tmp', file); } catch { return; } }
      if (r.vanish) { a.gone = true; return; }
      a.status = r.status ?? { completed: r.text ?? 'RESULT_FILE ' + file };
      if (r.evict) setTimeout(() => { a.evicted = true; }, r.evict);
    }, r.ms);
  }
  const tools = {
    async exec_command({ cmd }) {
      if (dead.v) return hang();
      calls.exec++;
      // Codex escalates a forced rm for approval (report 18); the runtime must never need one.
      if (/\brm\s+-[A-Za-z]*f/.test(cmd)) throw new Error('exec_command failed: CreateProcess { message: "Rejected(approval required): ' + cmd.slice(0, 200) + '" }');
      // Codex runs commands with SIGPIPE ignored (SigIgn 0x1000, report 18): a writer whose reader exits early
      // prints EPIPE errors into the merged output instead of dying quietly.
      const r = spawnSync('bash', ['-c', "trap '' PIPE\n" + cmd], { cwd: env.work, encoding: 'utf8', maxBuffer: 1 << 26,
        env: { ...process.env, CODEX_HOME: env.home, CODEX_THREAD_ID: env.thread || '' } });
      if (r.error) return { exit_code: 126, output: String(r.error) };
      return { exit_code: r.status, output: (r.stderr || '') + (r.stdout || '') };
    },
    async collaboration__spawn_agent(a) {
      if (dead.v) return hang();
      calls.spawn++;
      const path = '/root/' + a.task_name;
      if (agents.has(path)) throw new Error('agent with that name already exists: ' + a.task_name);
      if (opt.limit && activeN() >= opt.limit) throw new Error('collab spawn failed: agent thread limit reached');
      const task = taskOf(a.message);
      const instance = (instances.get(task) || 0) + 1; instances.set(task, instance);
      const ag = { task, instance, status: 'pending_init', turns: 0, model: a.model, effort: a.reasoning_effort, first: a.message,
        schema: /JSON Schema/.test(a.message), big: opt.big, evicted: false, gone: false };
      agents.set(path, ag); calls.spawnOk++; calls.names.push(a.task_name);
      setTimeout(() => turn(ag, a.message), 1);
      return { task_name: path };
    },
    async collaboration__followup_task({ target, message }) {
      if (dead.v) return hang();
      calls.followup++;
      const a = agents.get(target);
      if (!a || a.gone) throw new Error('live agent path `' + target + '` not found');
      a.evicted = false; turn(a, message); return '';
    },
    async collaboration__list_agents() {
      if (dead.v) return hang();
      calls.list++;
      return { agents: [{ agent_name: '/root', agent_status: 'running' },
        ...[...agents].filter(([, a]) => !a.evicted && !a.gone).map(([n, a]) => ({ agent_name: n, agent_status: a.status }))] };
    },
    async collaboration__interrupt_agent({ target }) {
      if (dead.v) return hang();
      calls.interrupt++;
      const a = agents.get(target); const prev = a ? a.status : 'not_found';
      if (a && isBusy(a.status)) a.status = 'interrupted';
      return { previous_status: prev };
    },
  };
  if (opt.gate) for (const [k, f] of Object.entries(tools)) tools[k] = async (...a) => { while (opt.gate.p) await opt.gate.p; return f(...a); };
  return { tools, agents, calls, dead, instances };
}

export async function load(tools, src = SRC) { globalThis.tools = tools; return await new AF(src)(); }
// A workflow body as a string -> the fn form main()/run() take.
export const fnOf = (body) => new AF('ctx', 'const { agent, parallel, pipeline, phase, log, args } = ctx;\n' + body);
