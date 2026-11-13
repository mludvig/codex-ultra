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

// 1. sha256 vs node crypto
{
  const cxu = await load(makeTools().tools);
  const samples = ['', 'abc', 'a'.repeat(55), 'a'.repeat(56), 'a'.repeat(64), 'x'.repeat(1000), 'zażółć gęślą jaźń 🦀', 'nul\0in\0side', '\uD800lone'];
  for (let i = 0; i < 200; i++) samples.push(Array.from({ length: rnd(0, 300) }, () => String.fromCharCode(rnd(1, 0xd7ff))).join(''));
  let bad = 0; for (const s of samples) if (cxu._test.sha256hex(s) !== createHash('sha256').update(s).digest('hex')) bad++;
  ok(bad === 0, 'sha256 mismatches ' + bad); console.log('sha256 samples', samples.length, 'mismatches', bad);
  const o = { schema: { b: 1, a: [1, { d: 2, c: 3 }] }, model: 'm', label: 'L', phase: 'P', effort: 'high' };
  ok(cxu._test.agentKey('hello', o, 'prev') === YrRef('hello', o, 'prev'), 'agentKey');
  ok(cxu._test.laneHash('p', 'parallel', 3) === nnRef('p', 'parallel', 3) && cxu._test.laneHash('p', 'pipeline', 'fork') === nnRef('p', 'pipeline', 'fork') && cxu._test.laneHash('p', 'parallel', ['a', '', 'b']) === nnRef('p', 'parallel', ['a', '', 'b']), 'laneHash');
  ok(cxu._test.laneHash('', 'parallel', 0) === H('', 'parallel', 'slot:0'), 'slot formula');
}
// 2. lane keys under randomized completion order == reference engine keys
{
  const ref = refEngine();
  const fn = new AF('agent', 'parallel', 'pipeline', 'phase', 'log', 'args', SCRIPT.replace(/^\s*export\s+const\s+meta\s*=/, 'const meta ='));
  const refRes = await fn(ref.agent, ref.parallel, ref.pipeline, ref.phase, ref.log, {});
  const refMap = new Map(ref.keys);
  let trials = 0, mism = 0, resMism = 0;
  for (let t = 0; t < 25; t++) {
    const F = makeTools({ minMs: 1, maxMs: 80 });
    const cxu = await load(F.tools);
    const dir = '/tmp/cxu-scratch-codemode-runtime/proto/tmp-unit';
    const r = await cxu.run({ script: SCRIPT, dir, concurrency: rnd(1, 6), pollMs: rnd(1, 15) });
    const lines = readFileSync(r.journalPath, 'utf8').trim().split('\n').map((l) => JSON.parse(l));
    const started = lines.filter((e) => e.type === 'started');
    const byPath = new Map([...F.agents].map(([p, a]) => [p, a.first.slice(a.first.indexOf('\nTask:\n') + 7).replace(/^  /gm, '')]));
    for (const s of started) { trials++; const prompt = byPath.get(s.agentId); if (refMap.get(prompt) !== s.key) { mism++; if (mism < 4) console.log('key mismatch', prompt, s.key, refMap.get(prompt)); } }
    if (JSON.stringify(r.result) !== JSON.stringify(refRes)) { resMism++; if (resMism < 2) console.log('result mismatch', JSON.stringify(r.result), JSON.stringify(refRes)); }
    rmSync(dir, { recursive: true, force: true });
  }
  // call-order parity: resume with a nested-parallel slot edited. Ground truth from real CC 2.1.323 (ccx/exp/lanes-cc*.js,
  // run wf_186c6e99-e80): cached root1, p0a, p0b, p2only, p1n0; live from p1n1edited on. Same shape here => 5 cached.
  {
    const dir = '/tmp/cxu-scratch-codemode-runtime/proto/tmp-unit-order';
    rmSync(dir, { recursive: true, force: true });
    const c1 = await load(makeTools().tools); const r1 = await c1.run({ script: SCRIPT, dir, pollMs: 3, concurrency: 4 });
    const c2 = await load(makeTools().tools); const r2 = await c2.run({ script: SCRIPT.replace("agent('p1-n1'", "agent('p1-n1-edited'"), dir, runId: r1.runId, pollMs: 3, concurrency: 4 });
    ok(r2.counts.cached === 5 && r2.counts.live === 9, 'nested edit call-order ' + JSON.stringify(r2.counts));
    console.log('nested-edit resume', JSON.stringify(r2.counts));
    rmSync(dir, { recursive: true, force: true });
  }
  // exact CC differential on the CC probe script: which labels are cached on the edited resume
  {
    const dir = '/tmp/cxu-scratch-codemode-runtime/proto/tmp-unit-cc';
    rmSync(dir, { recursive: true, force: true });
    const A = readFileSync('/tmp/cxu-scratch-codemode-runtime/ccx/exp/lanes-cc.js', 'utf8'), B = readFileSync('/tmp/cxu-scratch-codemode-runtime/ccx/exp/lanes-cc-edit.js', 'utf8');
    const c1 = await load(makeTools().tools); const r1 = await c1.run({ script: A, dir, pollMs: 3, concurrency: 4 });
    const c2 = await load(makeTools().tools); const r2 = await c2.run({ script: B, dir, runId: r1.runId, pollMs: 3, concurrency: 4 });
    const lines = readFileSync(r2.journalPath, 'utf8').trim().split('\n').map((l) => JSON.parse(l));
    const i2 = lines.map((e, i) => (e.type === 'launched' ? i : -1)).filter((i) => i >= 0)[1];
    const liveLabels = lines.slice(i2).filter((e) => e.type === 'started').map((e) => e.label).sort().join();
    ok(liveLabels === 'p1after,p1n1edited,rootlast,s1i0,s1i1,s20,s21', 'CC differential live set ' + liveLabels);
    console.log('cc-differential live labels', liveLabels);
    rmSync(dir, { recursive: true, force: true });
  }
  ok(mism === 0 && resMism === 0, 'lane keys'); console.log('lane-key checks', trials, 'mismatches', mism, 'result mismatches', resMism);
}
// 3. failure -> null, thunk throw -> null, schema repair, fenced, repair cap -> null, barrier ordering, resume, prefix replay, eviction recovery
{
  const dir = '/tmp/cxu-scratch-codemode-runtime/proto/tmp-unit2';
  rmSync(dir, { recursive: true, force: true });
  const S = { type: 'object', properties: { n: { type: 'number' } }, required: ['n'], additionalProperties: false };
  const script = `
const order = [];
const r = await parallel([
  () => agent('ok-a').then(v => (order.push('a'), v)),
  () => agent('FAILCHILD b'),
  () => { throw new Error('thunk boom'); },
  () => agent('BADJSON-ONCE c', { schema: args.S }),
  () => agent('FENCED d', { schema: args.S }),
  () => agent('BADJSON-ALWAYS e', { schema: args.S }),
]);
order.push('barrier');
const after = await agent('after-barrier ' + JSON.stringify(r.map(x => x === null ? null : 1)));
return { r, after, order };`;
  const F = makeTools({ minMs: 5, maxMs: 40 });
  const cxu = await load(F.tools);
  const r1 = await cxu.run({ script, args: { S }, dir, runId: undefined, concurrency: 3, pollMs: 5, maxRepairs: 2 });
  const R = r1.result;
  ok(R.r[0] === 'R(ok-a)' && R.r[1] === null && R.r[2] === null && R.r[3]?.n === 7 && R.r[4]?.n === 7 && R.r[5] === null, 'slot values ' + JSON.stringify(R.r));
  ok(R.order.join() === 'a,barrier', 'barrier order');
  ok(r1.counts.repaired === 1 && r1.counts.fenced === 1 && r1.counts.failed === 2, 'counts ' + JSON.stringify(r1.counts));
  ok(r1.failures.some((f) => /parallel\[2\] failed: thunk boom/.test(f)) && r1.failures.some((f) => /simulated terminal error/.test(f)) && r1.failures.some((f) => /after 3 attempts/.test(f)), 'failures ' + JSON.stringify(r1.failures));
  console.log('run1', JSON.stringify(r1.counts), 'spawns', F.calls.spawn, 'followups', F.calls.followup);
  // resume unchanged: everything that succeeded is cached; failed keys (b, e) re-run live
  const F2 = makeTools({ minMs: 5, maxMs: 40 });
  const cxu2 = await load(F2.tools);
  const r2 = await cxu2.run({ script, args: { S }, dir, runId: r1.runId, concurrency: 3, pollMs: 5, maxRepairs: 2 });
  console.log('resume-unchanged', JSON.stringify(r2.counts), 'spawns', F2.calls.spawn);
  ok(JSON.stringify(r2.result.r) === JSON.stringify(R.r), 'resume result same');
  // A failed key trips `missed`, so every later key in call order re-runs live (CC semantics): only slot 0 is cached.
  ok(r2.counts.cached === 1 && r2.counts.live === 5, 'resume counts ' + JSON.stringify(r2.counts));
  // all-success script: resume => 100% cached, 0 spawns; edit slot 1 => slot 0 cached, slot 1..2 + tail live
  const s3 = `const r = await parallel([() => agent('x0'), () => agent('x1'), () => agent('x2')]); return [r, await agent('tail')];`;
  const F3 = makeTools(); const c3 = await load(F3.tools);
  const r3 = await c3.run({ script: s3, dir, pollMs: 5 });
  const F4 = makeTools(); const c4 = await load(F4.tools);
  const r4 = await c4.run({ script: s3, dir, runId: r3.runId, pollMs: 5 });
  ok(r4.counts.cached === 4 && r4.counts.live === 0 && F4.calls.spawn === 0, 'full replay ' + JSON.stringify(r4.counts));
  const F5 = makeTools(); const c5 = await load(F5.tools);
  const r5 = await c5.run({ script: s3.replace("agent('x1')", "agent('x1-edited')"), dir, runId: r3.runId, pollMs: 5 });
  ok(r5.counts.cached === 1 && r5.counts.live === 3, 'prefix replay ' + JSON.stringify(r5.counts));
  console.log('replay', JSON.stringify(r4.counts), 'edited', JSON.stringify(r5.counts));
  // eviction before observation -> recovered via followup
  const F6 = makeTools({ evictOnComplete: 1 }); const c6 = await load(F6.tools);
  const r6 = await c6.run({ script: `return await parallel([() => agent('e0'), () => agent('e1')]);`, dir, pollMs: 5 });
  ok(JSON.stringify(r6.result) === '["R(e0)","R(e1)"]' && r6.counts.recovered === 2, 'evict recovery ' + JSON.stringify(r6));
  // spawn limit retry
  const F7 = makeTools({ limit: 1 }); const c7 = await load(F7.tools);
  const r7 = await c7.run({ script: `return await parallel([() => agent('l0'), () => agent('l1'), () => agent('l2')]);`, dir, pollMs: 5, concurrency: 3 });
  ok(JSON.stringify(r7.result) === '["R(l0)","R(l1)","R(l2)"]', 'limit retry ' + JSON.stringify(r7.result));
  // large result (> exec argv limit) journal round trip
  const big = 'B'.repeat(200000) + 'ż';
  const F8 = makeTools(); F8.tools.collaboration__spawn_agent = (orig => async (a) => { const r = await orig(a); return r; })(F8.tools.collaboration__spawn_agent);
  const c8 = await load(F8.tools);
  const r8 = await c8.run({ script: `return (await agent(args.big)).length;`, args: { big }, dir, pollMs: 5 });
  const c9 = await load(makeTools().tools);
  const r9 = await c9.run({ script: `return (await agent(args.big)).length;`, args: { big }, dir, runId: r8.runId, pollMs: 5 });
  ok(r8.result === big.length + 3 && r9.result === r8.result && r9.counts.cached === 1, 'big journal ' + r8.result + ' ' + r9.result + ' ' + JSON.stringify(r9.counts));
  rmSync(dir, { recursive: true, force: true });
}
// resultFiles mode: fake child writes the file when asked, final message is one line
{
  const dir = '/tmp/cxu-scratch-codemode-runtime/proto/tmp-unit-rf';
  rmSync(dir, { recursive: true, force: true });
  const F = makeTools();
  const orig = F.tools.collaboration__spawn_agent;
  F.tools.collaboration__spawn_agent = async (a) => {
    const m = /write your complete result .*? to the file (\S+) \(create/.exec(a.message);
    if (m) { const body = /JSON Schema:/.test(a.message) ? '{"n":7}' : 'BIG:' + 'x'.repeat(50000); spawnSync('bash', ['-c', 'cat > ' + m[1]], { input: body }); }
    return orig(a);
  };
  const c = await load(F.tools);
  const r = await c.run({ script: `return await parallel([() => agent('rf0'), () => agent('rf1', { schema: args.S })]);`, args: { S: { type: 'object', properties: { n: { type: 'number' } }, required: ['n'] } }, dir, pollMs: 3, resultFiles: true });
  ok(r.result[0].length === 50004 && r.result[1].n === 7 && r.counts.fileResults === 2, 'resultFiles ' + JSON.stringify(r.counts) + ' ' + String(r.result[0]).slice(0, 20));
  rmSync(dir, { recursive: true, force: true });
}
// fn form: same keys as the equivalent script string
{
  const dir = '/tmp/cxu-scratch-codemode-runtime/proto/tmp-unit-fn';
  rmSync(dir, { recursive: true, force: true });
  const c1 = await load(makeTools().tools);
  const r1 = await c1.run({ fn: async ({ agent, parallel }) => { const a = await agent('f0'); return [a, ...(await parallel([() => agent('f1'), () => agent('f2')]))]; }, dir, pollMs: 3 });
  const c2 = await load(makeTools().tools);
  const r2 = await c2.run({ script: "const a = await agent('f0'); return [a, ...(await parallel([() => agent('f1'), () => agent('f2')]))];", dir, runId: r1.runId, pollMs: 3 });
  ok(JSON.stringify(r1.result) === '["R(f0)","R(f1)","R(f2)"]' && r2.counts.cached === 3, 'fn form ' + JSON.stringify(r2.counts));
  rmSync(dir, { recursive: true, force: true });
}
console.log('PASS', pass, 'FAIL', failN);
process.exit(failN ? 1 : 0);
