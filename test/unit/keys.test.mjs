// Cache keys and lanes: runtime/cxu.js against a reference of Claude Code's semantics (AsyncLocalStorage lanes).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { AsyncLocalStorage } from 'node:async_hooks';
import { scratch, makeFake, load, fnOf, rnd, jsonl, taskOf } from './fake.mjs';

const H = (...parts) => { const h = createHash('sha256'); parts.forEach((p, i) => { if (i) h.update('\0'); h.update(p); }); return h.digest('hex'); };
function ciRef(e) {
  if (!e) return '{}';
  const n = {};
  for (const k of ['schema', 'model', 'effort', 'isolation', 'agentType', 'disallowedTools', 'bashCommandClamp']) { const h = e[k]; if (h === undefined || typeof h === 'function') continue; n[k] = h; }
  const s = (k) => { if (typeof k === 'function') return; if (Array.isArray(k)) return k.map(s); if (k && typeof k === 'object') { const h = {}; for (const T of Object.keys(k).sort()) { if (T === '__proto__') continue; h[T] = s(k[T]); } return h; } return k; };
  return JSON.stringify(s(n));
}
const YrRef = (e, n, r) => 'v2:' + createHash('sha256').update(r).update('\0').update(e).update('\0').update(ciRef(n)).digest('hex');
function nnRef(e, n, r) { const s = createHash('sha256').update(e).update('\0').update(n).update('\0'); if (typeof r === 'number') s.update(`slot:${r}`); else if (r === 'fork') s.update('fork'); else { s.update('join'); for (const k of r) s.update('\0').update(k); } return s.digest('hex'); }
function refEngine() {
  const als = new AsyncLocalStorage(); const Fe = { prev: '' }; const keys = [];
  const Tt = (R) => { const D = als.getStore() ?? Fe; const Ae = D.prev; D.prev = nnRef(Ae, R, 'fork'); const xe = []; return { inSlot: (we, fe) => { const et = { prev: nnRef(Ae, R, we) }; xe[we] = et; return als.run(et, fe); }, join: () => { D.prev = nnRef(D.prev, R, Array.from(xe, (w) => w?.prev ?? '')); } }; };
  const agent = async (p, o) => { const be = als.getStore() ?? Fe; const me = YrRef(String(p), o, be.prev); be.prev = me; keys.push([String(p), me]); await new Promise((r) => setTimeout(r, rnd(1, 30))); return o && o.schema ? { n: 7 } : 'R(' + String(p).trim() + ')'; };
  const parallel = async (R) => { const W = Tt('parallel'); await 0; const rs = await Promise.allSettled(R.map((t, i) => W.inSlot(i, async () => t()))); W.join(); return rs.map((r) => (r.status === 'fulfilled' ? r.value : null)); };
  const pipeline = async (R, ...st) => { const D = Tt('pipeline'); await 0; const we = await Promise.allSettled(R.map((We, he) => D.inSlot(he, async () => { let v = await We; for (const ct of st) { if (v === null) break; v = await ct(v, We, he); } return v; }))); D.join(); return we.map((r) => (r.status === 'fulfilled' ? r.value : null)); };
  return { keys, agent, parallel, pipeline, phase() {}, log() {} };
}
const SCRIPT = `phase('Research');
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

test('sha256 matches node crypto, keys match the CC formulas', async () => {
  const env = scratch('sha');
  const cxu = await load(makeFake(env).tools);
  const samples = ['', 'abc', 'a'.repeat(55), 'a'.repeat(56), 'a'.repeat(64), 'x'.repeat(1000), 'zażółć gęślą jaźń 🦀', 'nul\0in\0side', '\uD800lone'];
  for (let i = 0; i < 200; i++) samples.push(Array.from({ length: rnd(0, 300) }, () => String.fromCharCode(rnd(1, 0xd7ff))).join(''));
  const bad = samples.filter((s) => cxu._test.sha256hex(s) !== createHash('sha256').update(s).digest('hex'));
  assert.equal(bad.length, 0);
  const o = { schema: { b: 1, a: [1, { d: 2, c: 3 }] }, model: 'm', label: 'L', phase: 'P', effort: 'high' };
  assert.equal(cxu._test.agentKey('hello', o, 'prev'), YrRef('hello', o, 'prev'));
  assert.equal(cxu._test.laneHash('p', 'parallel', 3), nnRef('p', 'parallel', 3));
  assert.equal(cxu._test.laneHash('p', 'pipeline', 'fork'), nnRef('p', 'pipeline', 'fork'));
  assert.equal(cxu._test.laneHash('p', 'parallel', ['a', '', 'b']), nnRef('p', 'parallel', ['a', '', 'b']));
  assert.equal(cxu._test.laneHash('', 'parallel', 0), H('', 'parallel', 'slot:0'));
  env.cleanup();
});

test('lane keys under random completion order equal the reference engine (25 trials)', async () => {
  const ref = refEngine();
  const refRes = await fnOf(SCRIPT)(ref);
  const refMap = new Map(ref.keys);
  let checked = 0;
  for (let t = 0; t < 25; t++) {
    const env = scratch('lanes');
    const F = makeFake(env, { behave: (a) => ({ ms: rnd(1, 80), write: a.schema ? '{"n":7}' : 'R(' + a.task.trim() + ')' }) });
    const cxu = await load(F.tools);
    const r = await cxu.run({ name: 'lanes', fn: fnOf(SCRIPT), concurrency: rnd(1, 6), pollMs: rnd(1, 15) });
    assert.equal(r.status, 'completed', JSON.stringify(r.failures));
    const byPath = new Map([...F.agents].map(([p, a]) => [p, taskOf(a.first)]));
    for (const s of jsonl(r.journalPath).filter((e) => e.type === 'started')) { checked++; assert.equal(s.key, refMap.get(byPath.get(s.agentId)), byPath.get(s.agentId)); }
    assert.deepEqual(r.result, refRes);
    env.cleanup();
  }
  assert.equal(checked, 25 * 14);
});

// Ground truth from real CC 2.1.323 (report 10): editing the nested slot p1-n1 on resume keeps root-1, p0-a, p0-b,
// p2-only and p1-n0 cached (5) and re-runs everything from p1-n1 on in call order (9 live).
test('nested-edit resume follows CC call order: 5 cached, 9 live', async () => {
  const env = scratch('nested');
  const r1 = await (await load(makeFake(env).tools)).run({ name: 'lanes', fn: fnOf(SCRIPT), pollMs: 3, concurrency: 4 });
  const edited = fnOf(SCRIPT.replace("agent('p1-n1'", "agent('p1-n1-edited'"));
  const r2 = await (await load(makeFake(env).tools)).run({ name: 'lanes', fn: edited, runId: r1.runId, pollMs: 3, concurrency: 4 });
  assert.equal(r2.counts.cached, 5); assert.equal(r2.counts.live, 9);
  env.cleanup();
});

test('task names are deterministic, Codex-legal and distinct per attempt', async () => {
  const env = scratch('names');
  const { _test: X } = await load(makeFake(env).tools);
  assert.equal(X.slugOf('Hello, World! 123'), 'hello_world_123');
  assert.equal(X.slugOf('!!!'), 'agent');
  assert.equal(X.slugOf('Review the authentication module please'), 'review_the_authentic');
  assert.equal(X.slugOf('abcdefghijklmnopqrs_tuv'), 'abcdefghijklmnopqrs');
  const a = X.taskName('rev', 'wf_1', 'v2:k', 1);
  assert.match(a, /^rev_[0-9a-f]{6}_1$/);
  assert.equal(a, X.taskName('rev', 'wf_1', 'v2:k', 1));
  assert.notEqual(a, X.taskName('rev', 'wf_2', 'v2:k', 1));
  assert.notEqual(a, X.taskName('rev', 'wf_1', 'v2:k', 2));
  for (const s of ['Ünïcode label', 'x'.repeat(99), '__a__', 'A-B C']) assert.match(X.taskName(X.slugOf(s), 'wf_1', 'k', 3), /^[a-z0-9_]{1,40}$/);
  env.cleanup();
});

test('ADR 0010: AUTH_RE matches the auth errors Codex reported live and not ordinary failures (report 18)', async () => {
  const env = scratch('authre');
  const { _test: X } = await load(makeFake(env).tools);
  for (const s of [ // final turn errors observed on 0.167.1, 0.167.2 and 0.168.0
    'unexpected status 401 Unauthorized: Incorrect API key provided: cxu-mock, url: http://127.0.0.1:45791/v1/responses',
    'stream disconnected before completion: failed to load AWS credentials: the credential provider was not enabled',
    'stream disconnected before completion: failed to load AWS credentials: an error occurred while loading credentials', // expired SSO
    'unexpected status 401 Unauthorized: The security token included in the request is invalid., url: https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1/responses, request id: 5f29c076-f90d-4d96-96d4-820f42375df2',
    'unexpected status 401 Unauthorized: The security token included in the request is invalid, url: https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1/responses, request id: 4c8aed7e-437e-4943-833a-ba4bd98e29ea',
  ]) assert.match(s, X.AUTH_RE);
  for (const s of ['simulated terminal error', 'unexpected status 429 Too Many Requests: rate limited', 'unexpected status 500 Internal Server Error',
    'stream disconnected before completion: error decoding response body', 'context window exceeded'])
    assert.doesNotMatch(s, X.AUTH_RE);
  env.cleanup();
});
