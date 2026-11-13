// Offline checks of runtime.js under node with a fake `tools` object (scratch).
// usage: node unit.mjs
import { readFileSync, rmSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { AsyncLocalStorage } from 'node:async_hooks';

const SRC = readFileSync(new URL('./runtime.js', import.meta.url), 'utf8');
const AF = (async () => {}).constructor;
const rnd = (a, b) => a + Math.floor(Math.random() * (b - a));
let pass = 0, failN = 0;
const ok = (c, m) => { if (c) pass++; else { failN++; console.log('FAIL', m); } };

// ---------- fake Codex tools ----------
function makeTools(opt = {}) {
  const agents = new Map(); const calls = { spawn: 0, followup: 0, list: 0, exec: 0 };
  const respond = (task, turn, wantJson) => {
    if (/FAILCHILD/.test(task)) return { errored: 'simulated terminal error' };
    if (/BADJSON-ALWAYS/.test(task)) return { completed: 'not json, sorry' };
    if (/BADJSON-ONCE/.test(task) && turn === 0) return { completed: 'Here you go: {"n": "seven"}' };
    if (/FENCED/.test(task) && turn === 0) return { completed: '```json\n{"n": 7}\n```' };
    if (/Repeat your previous final message/.test(task)) return null; // handled below
    if (wantJson || /JSON Schema/.test(task)) return { completed: JSON.stringify({ n: 7 }) };
    return { completed: 'R(' + task.trim() + ')' };
  };
  const taskOf = (m) => { const i = m.indexOf('\nTask:\n'); return i < 0 ? m : m.slice(i + 7).split('\n').map((l) => l.replace(/^  /, '')).join('\n'); };
  function startTurn(a, text, wantJson) {
    a.status = 'running';
    setTimeout(() => {
      let r = /BADJSON-ALWAYS/.test(a.first) ? { completed: 'still not json' } : respond(text, a.turns, wantJson);
      if (r === null) r = a.last;
      a.turns++; a.status = r; a.last = r;
      if (opt.evictOnComplete && a.turns === 1 && Math.random() < opt.evictOnComplete) a.evicted = true;
    }, rnd(opt.minMs ?? 5, opt.maxMs ?? 60));
  }
  const tools = {
    async exec_command({ cmd }) { calls.exec++; const r = spawnSync('bash', ['-c', cmd], { encoding: 'utf8', maxBuffer: 1 << 26 }); return { exit_code: r.status, output: (r.stderr || '') + (r.stdout || '') }; },
    async collaboration__spawn_agent(a) {
      calls.spawn++;
      const path = '/root/' + a.task_name;
      if (agents.has(path)) throw new Error('agent with that name already exists');
      const running = [...agents.values()].filter((x) => x.status === 'running' || x.status === 'pending_init').length;
      if (opt.limit && running >= opt.limit) throw new Error('collab spawn failed: agent thread limit reached');
      const ag = { status: 'pending_init', turns: 0, model: a.model, effort: a.reasoning_effort, first: a.message };
      agents.set(path, ag);
      setTimeout(() => startTurn(ag, taskOf(a.message), /JSON Schema:/.test(a.message)), 1);
      return { task_name: path };
    },
    async collaboration__followup_task({ target, message }) {
      calls.followup++;
      const a = agents.get(target); if (!a) throw new Error('live agent path `' + target + '` not found');
      a.evicted = false; startTurn(a, message); return '';
    },
    async collaboration__list_agents() { calls.list++; return { agents: [{ agent_name: '/root', agent_status: 'running' }, ...[...agents].filter(([, a]) => !a.evicted).map(([n, a]) => ({ agent_name: n, agent_status: a.status }))] }; },
    async collaboration__interrupt_agent({ target }) { const a = agents.get(target); if (a) a.status = 'interrupted'; return ''; },
  };
  return { tools, agents, calls };
}
async function load(t) { globalThis.tools = t; return await new AF(SRC)(); }

// ---------- reference: Claude Code lane/key semantics with AsyncLocalStorage (engine.js Tt/nn/Yr) ----------
const H = (...parts) => { const h = createHash('sha256'); parts.forEach((p, i) => { if (i) h.update('\0'); h.update(p); }); return h.digest('hex'); };
function ciRef(e) { if (!e) return '{}'; const n = {}; for (const k of ['schema', 'model', 'effort', 'isolation', 'agentType', 'disallowedTools', 'bashCommandClamp']) { const h = e[k]; if (h === undefined || typeof h === 'function') continue; n[k] = h; } const s = (k) => { if (typeof k === 'function') return; if (Array.isArray(k)) { const h = []; for (let E = 0; E < k.length; E++) h[E] = s(k[E]); return h; } if (k && typeof k === 'object') { const h = {}; for (const T of Object.keys(k).sort()) { if (T === '__proto__') continue; h[T] = s(k[T]); } return h; } return k; }; return JSON.stringify(s(n)); }
const YrRef = (e, n, r) => 'v2:' + createHash('sha256').update(r).update('\0').update(e).update('\0').update(ciRef(n)).digest('hex');
function nnRef(e, n, r) { const s = createHash('sha256').update(e).update('\0').update(n).update('\0'); if (typeof r === 'number') s.update(`slot:${r}`); else if (r === 'fork') s.update('fork'); else { s.update('join'); for (const k of r) s.update('\0').update(k); } return s.digest('hex'); }
function refEngine() {
  const als = new AsyncLocalStorage(); const Fe = { prev: '' }; const keys = [];
  const Tt = (R) => { const W = als.getStore(); const D = W ?? Fe; const Ae = D.prev; D.prev = nnRef(Ae, R, 'fork'); const xe = []; return { inSlot: (we, fe) => { const et = { prev: nnRef(Ae, R, we) }; xe[we] = et; return als.run(et, fe); }, join: () => { D.prev = nnRef(D.prev, R, Array.from(xe, (w) => w?.prev ?? '')); } }; };
  const agent = async (p, o) => { const be = als.getStore() ?? Fe; const me = YrRef(String(p), o, be.prev); be.prev = me; keys.push([String(p), me]); await new Promise((r) => setTimeout(r, rnd(1, 30))); return o && o.schema ? { n: 7 } : 'R(' + String(p).trim() + ')'; };
  const parallel = async (R) => { const W = Tt('parallel'); await 0; const rs = await Promise.allSettled(R.map((t, i) => W.inSlot(i, async () => t()))); W.join(); return rs.map((r) => (r.status === 'fulfilled' ? r.value : null)); };
  const pipeline = async (R, ...st) => { const D = Tt('pipeline'); await 0; const we = await Promise.allSettled(R.map((We, he) => D.inSlot(he, async () => { let v = await We; for (const ct of st) { if (v === null) break; v = await ct(v, We, he); } return v; }))); D.join(); return we.map((r) => (r.status === 'fulfilled' ? r.value : null)); };
  return { keys, agent, parallel, pipeline, phase() {}, log() {} };
}
const SCRIPT = `export const meta = { name: 'lanes', description: 'lane test' };
phase('Research');
const a = await agent('root-1');
const [p, q2, r2] = await parallel([
  async () => { const x = await agent('p0-a'); const y = await agent('p0-b ' + x); return y; },
  async () => { const r = await parallel([() => agent('p1-n0'), () => agent('p1-n1', { schema: { type: 'object', properties: { n: { type: 'number' } }, required: ['n'] } })]); return agent('p1-after ' + JSON.stringify(r)); },
  () => agent('p2-only', { model: 'm-x', effort: 'low', label: 'ignored-in-key' }),
]);
phase('Pipe');
const pl = await pipeline(['i0', 'i1', 'i2'], (it) => agent('s1 ' + it), (prev, it, i) => agent('s2 ' + i + ' ' + prev.length));
const z = await agent('root-last');
return { a, p, q2, r2, pl, z };`;


const SCRIPTS = {
  plain: `const r = await parallel([async () => { const x = await agent('a0'); return agent('a1 ' + x); }, async () => agent('b0')]); return [r, await agent('tail')];`,
  sleepInSlot: `const r = await parallel([async () => { await new Promise((ok) => setTimeout(ok, 5)); return agent('a1'); }, async () => { const y = await agent('b0'); return agent('b1 ' + y); }]); return [r, await agent('tail')];`,
  toolInSlot: `const r = await parallel([async () => { await tools.exec_command({ cmd: 'true' }); return agent('a1'); }, async () => agent('b0')]); return [r, await agent('tail')];`,
};
for (const [name, script] of Object.entries(SCRIPTS)) {
  const ref = refEngine();
  const fn = new AF('agent', 'parallel', 'pipeline', 'phase', 'log', 'args', 'tools', script);
  const F0 = makeTools(); await fn(ref.agent, ref.parallel, ref.pipeline, ref.phase, ref.log, {}, F0.tools);
  const refMap = new Map(ref.keys);
  let mism = 0, n = 0; const sets = new Set();
  for (let t = 0; t < 10; t++) {
    const F = makeTools({ minMs: 1, maxMs: 40 }); const cxu = await load(F.tools);
    const dir = '/tmp/cxu-scratch-codemode-runtime/proto/tmp-lanecheck'; rmSync(dir, { recursive: true, force: true });
    const r = await cxu.run({ script, dir, pollMs: 2, concurrency: 3 });
    const lines = readFileSync(r.journalPath, 'utf8').trim().split('\n').map((l) => JSON.parse(l));
    const byPath = new Map([...F.agents].map(([p, a]) => [p, a.first.slice(a.first.indexOf('\nTask:\n') + 7).replace(/^  /gm, '')]));
    const ks = []; for (const s of lines.filter((e) => e.type === 'started')) { n++; ks.push(byPath.get(s.agentId) + '=' + s.key.slice(3, 11)); if (refMap.get(byPath.get(s.agentId)) !== s.key) mism++; } sets.add(ks.sort().join(','));
  }
  console.log(name, 'keys', n, 'mismatches vs ALS reference', mism, 'distinct key sets across 10 runs', sets.size);
}
