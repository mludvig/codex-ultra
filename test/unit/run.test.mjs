// Behaviour of runtime/cxu.js run()/main() against fake children: failures, repair, resume, statuses, caps.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, existsSync, statSync, mkdirSync, readdirSync, chmodSync, utimesSync } from 'node:fs';
import { scratch, makeFake, load, fnOf, jsonl, sleep, SRC } from './fake.mjs';

const S = { type: 'object', properties: { n: { type: 'number' } }, required: ['n'], additionalProperties: false };
const types = (r) => jsonl(r.journalPath).map((e) => e.type);

test('failure -> null, thunk throw -> null, schema repair, fences, repair cap, barrier order', async () => {
  const env = scratch('fail');
  const fn = fnOf(`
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
return { r, after, order };`);
  const r1 = await (await load(makeFake(env).tools)).run({ name: 'f', fn, args: { S }, concurrency: 3, pollMs: 5, maxRepairs: 2 });
  const R = r1.result;
  assert.deepEqual(R.r, ['R(ok-a)', null, null, { n: 7 }, { n: 7 }, null]);
  assert.equal(R.order.join(), 'a,barrier');
  assert.equal(r1.counts.repaired, 1); assert.equal(r1.counts.failed, 2);
  assert.equal(r1.status, 'degraded');
  for (const re of [/parallel\[2\] failed: thunk boom/, /simulated terminal error/, /after 3 attempts/]) assert.ok(r1.failures.some((f) => re.test(f)), re + ' in ' + JSON.stringify(r1.failures));
  // Resume unchanged: the failed key b trips the first miss, so every later key in call order re-runs (CC semantics).
  const F2 = makeFake(env);
  const r2 = await (await load(F2.tools)).run({ name: 'f', fn, args: { S }, runId: r1.runId, concurrency: 3, pollMs: 5, maxRepairs: 2 });
  assert.deepEqual(r2.result.r, R.r);
  assert.equal(r2.counts.cached, 1); assert.equal(r2.counts.live, 5);
  env.cleanup();
});

test('full replay is 100% cached with 0 spawns; an edited slot re-runs from there on', async () => {
  const env = scratch('replay');
  const body = "const r = await parallel([() => agent('x0'), () => agent('x1'), () => agent('x2')]); return [r, await agent('tail')];";
  const r3 = await (await load(makeFake(env).tools)).run({ name: 'r', fn: fnOf(body), pollMs: 5 });
  const F4 = makeFake(env);
  const r4 = await (await load(F4.tools)).run({ name: 'r', fn: fnOf(body), runId: r3.runId, pollMs: 5 });
  assert.equal(r4.counts.cached, 4); assert.equal(r4.counts.live, 0); assert.equal(F4.calls.spawn, 0);
  assert.deepEqual(r4.result, r3.result);
  const r5 = await (await load(makeFake(env).tools)).run({ name: 'r', fn: fnOf(body.replace("agent('x1')", "agent('x1-edited')")), runId: r3.runId, pollMs: 5 });
  assert.equal(r5.counts.cached, 1); assert.equal(r5.counts.live, 3);
  env.cleanup();
});

test('12-way fan-out stays under the concurrency cap', async () => {
  const env = scratch('fan');
  const F = makeFake(env, { behave: (a) => ({ ms: 60, write: 'R(' + a.task.trim() + ')' }) });
  const r = await (await load(F.tools)).run({ name: 'fan', fn: fnOf("return await parallel(Array.from({ length: 12 }, (_, i) => () => agent('fan ' + i)));"), pollMs: 5 });
  assert.equal(r.result.filter((x) => typeof x === 'string').length, 12);
  assert.equal(r.counts.maxActive, 8); assert.ok(F.calls.maxActive <= 8, 'fake saw ' + F.calls.maxActive);
  assert.equal(r.counts.fileResults, 12);
  env.cleanup();
});

test('thread limit errors are retried', async () => {
  const env = scratch('limit');
  const F = makeFake(env, { limit: 1 });
  const r = await (await load(F.tools)).run({ name: 'l', fn: fnOf("return await parallel([() => agent('l0'), () => agent('l1'), () => agent('l2')]);"), pollMs: 5, concurrency: 3 });
  assert.deepEqual(r.result, ['R(l0)', 'R(l1)', 'R(l2)']);
  assert.ok(F.calls.spawn > 3);
  env.cleanup();
});

test('result files: multibyte text across read chunks, writes past the argv limit, journal round trip', async () => {
  const env = scratch('big');
  // Byte 200000 (the read chunk size) falls inside a 3-byte character; the tail has 4-byte characters and newlines.
  const big = 'a'.repeat(199999) + '漢'.repeat(70000) + '\n🦀ż\n'.repeat(20000) + 'END';
  const F = makeFake(env, { big });
  const r1 = await (await load(F.tools)).run({ name: 'b', fn: fnOf("const r = await agent('BIGFILE'); return { len: r.length, ok: r === args.big };"), args: { big }, pollMs: 5 });
  assert.deepEqual(r1.result, { len: big.length, ok: true });
  assert.ok(readFileSync(r1.reportPath, 'utf8').includes('"ok": true'));
  const F2 = makeFake(env, { big });
  const r2 = await (await load(F2.tools)).run({ name: 'b', fn: fnOf("const r = await agent('BIGFILE'); return { len: r.length, ok: r === args.big };"), args: { big }, runId: r1.runId, pollMs: 5 });
  assert.deepEqual(r2.result, r1.result); assert.equal(r2.counts.cached, 1); assert.equal(F2.calls.spawn, 0);
  // report.md holds a 500 KB non-ASCII result: written in chunks under the 128 KiB argv limit
  const r3 = await (await load(makeFake(env, { big }).tools)).run({ name: 'b2', fn: fnOf("return await agent('BIGFILE');"), pollMs: 5 });
  assert.ok(readFileSync(r3.reportPath, 'utf8').includes(big));
  assert.equal(JSON.parse(readFileSync(r3.resultPath, 'utf8')).result, big);
  env.cleanup();
});

test('a staged append that fails throws and keeps the staged data; a good one leaves no .part file', async () => {
  const env = scratch('append');
  const { _test: X } = await load(makeFake(env).tools);
  const dir = env.root + '/adir', ok = env.root + '/ok.jsonl', data = 'x'.repeat(250000) + '\n'; // > one chunk: staged path
  mkdirSync(dir);
  await assert.rejects(X.writeText(dir, data, true), /shell exit/);
  assert.equal(readdirSync(env.root).filter((f) => f.startsWith('adir.part')).length, 1, 'staged data kept');
  await X.writeText(ok, data, true); await X.writeText(ok, data, true);
  assert.equal(readFileSync(ok, 'utf8'), data + data);
  assert.deepEqual(readdirSync(env.root).filter((f) => f.startsWith('ok.jsonl.part')), []);
  env.cleanup();
});

test('a final message without a result file falls back to the text', async () => {
  const env = scratch('nofile');
  const r = await (await load(makeFake(env).tools)).run({ name: 'n', fn: fnOf("return await agent('NOFILE x');"), pollMs: 5 });
  assert.equal(r.result, 'R(NOFILE x)'); assert.equal(r.counts.noFile, 1); assert.equal(r.status, 'completed');
  env.cleanup();
});

test('evicted after writing the file: the file is used, no follow-up', async () => {
  const env = scratch('evict');
  const F = makeFake(env, { behave: (a) => ({ ms: 30, write: 'R(' + a.task.trim() + ')', evict: 1 }) });
  const r = await (await load(F.tools)).run({ name: 'e', fn: fnOf("return await parallel([() => agent('e0'), () => agent('e1')]);"), pollMs: 5 });
  assert.deepEqual(r.result, ['R(e0)', 'R(e1)']); assert.equal(F.calls.followup, 0);
  env.cleanup();
});

test('ADR 0005: an absent child gets one CONTINUE follow-up, then one re-spawn as n+1', async () => {
  const env = scratch('vanish');
  const F = makeFake(env);
  const r = await (await load(F.tools)).run({ name: 'v', fn: fnOf("return await agent('VANISH-ONCE slow', { label: 'v' });"), pollMs: 5 });
  assert.equal(r.result, 'R(VANISH-ONCE slow)');
  assert.equal(r.counts.followups, 1); assert.equal(r.counts.respawned, 1); assert.equal(r.status, 'completed');
  assert.deepEqual(F.calls.names.map((n) => n.replace(/_[0-9a-f]{6}_/, '_H_')), ['v_H_1', 'v_H_2']);
  const F2 = makeFake(env);
  const r2 = await (await load(F2.tools)).run({ name: 'v2', fn: fnOf("return await agent('VANISH-ALWAYS x');"), pollMs: 5 });
  assert.equal(r2.result, null); assert.equal(r2.status, 'failed'); assert.equal(F2.calls.spawnOk, 2);
  assert.ok(r2.failures.some((f) => /lost: absent after a CONTINUE follow-up and one re-spawn/.test(f)));
  env.cleanup();
});

test('ADR 0010: an interrupted child gets one follow-up, is never re-spawned, then counts as degraded', async () => {
  const env = scratch('intr');
  const F = makeFake(env);
  const r = await (await load(F.tools)).run({ name: 'i', fn: fnOf("return await parallel([() => agent('INTERRUPT-ALWAYS a'), () => agent('fine b')]);"), pollMs: 5 });
  assert.deepEqual(r.result, [null, 'R(fine b)']);
  assert.equal(r.counts.followups, 1); assert.equal(r.counts.respawned, 0); assert.equal(r.counts.degraded, 1);
  assert.equal(F.calls.spawnOk, 2); assert.equal(r.status, 'degraded');
  env.cleanup();
});

test('ADR 0010 status matrix: 7/7 failed is failed, mixed is degraded, a throwing script is failed', async () => {
  const env = scratch('status');
  const all = await (await load(makeFake(env).tools)).run({ name: 's', fn: fnOf("return await parallel(Array.from({ length: 7 }, (_, i) => () => agent('FAILCHILD ' + i)));"), pollMs: 5 });
  assert.equal(all.status, 'failed'); assert.equal(all.counts.failed, 7); assert.equal(all.counts.ok, 0);
  const thr = await (await load(makeFake(env).tools)).run({ name: 's2', fn: fnOf("await agent('ok'); throw new Error('script boom');"), pollMs: 5 });
  assert.equal(thr.status, 'failed'); assert.equal(thr.error, 'script boom');
  const ok = await (await load(makeFake(env).tools)).run({ name: 's3', fn: fnOf("return await agent('ok');"), pollMs: 5 });
  assert.equal(ok.status, 'completed'); assert.equal(ok.ungated, true);
  env.cleanup();
});

test('ADR 0010: an auth error pauses the run, journals no failure, and leaves the other child running', async () => {
  const env = scratch('auth');
  const F = makeFake(env);
  const r = await (await load(F.tools)).run({ name: 'a', fn: fnOf("return await parallel([() => agent('AUTHFAIL a'), () => agent('SLOW-3000 b')]);"), pollMs: 5 });
  assert.equal(r.status, 'paused');
  assert.ok(!types(r).includes('failed'), types(r).join());
  assert.ok([...F.agents.values()].some((a) => /SLOW/.test(a.task) && a.status === 'running'));
  assert.ok(r.logs.some((l) => /halt: paused: .*401/.test(l)));
  env.cleanup();
});

test('ADR 0010: the wall cap ends the run as incomplete; a resume adopts the still-running child', async () => {
  const env = scratch('wall');
  const agents = new Map();
  const F = makeFake(env, { agents });
  const fn = fnOf("return await agent('SLOW-1500 w');");
  const r1 = await (await load(F.tools)).run({ name: 'w', fn, wallMs: 300, pollMs: 5 });
  assert.equal(r1.status, 'incomplete'); assert.ok(r1.caps.some((c) => /wallMs 300 reached/.test(c)), r1.caps.join());
  assert.ok(!types(r1).includes('failed'));
  const F2 = makeFake(env, { agents });
  const r2 = await (await load(F2.tools)).run({ name: 'w', fn, runId: r1.runId, pollMs: 5 });
  assert.equal(r2.status, 'completed'); assert.equal(r2.result, 'R(SLOW-1500 w)');
  assert.deepEqual(r2.counts.adoptVia, { running: 1 }); assert.equal(F2.calls.spawn, 0);
  env.cleanup();
});

test('ADR 0010: a host suspend (Date.now jump of 1 h) adds at most 30 s of heartbeat time', async () => {
  const realNow = Date.now; let skew = 0;
  Date.now = () => realNow() + skew;
  try {
    const env = scratch('suspend');
    const jump = () => setTimeout(() => { skew += 3600000; }, 200);
    jump();
    const a = await (await load(makeFake(env).tools)).run({ name: 'j', fn: fnOf("return await agent('SLOW-700 j');"), wallMs: 60000, pollMs: 5 });
    assert.equal(a.status, 'completed', a.caps.join());
    jump(); // negative control: the capped 30 s still counts, so a 20 s wall cap trips
    const b = await (await load(makeFake(env).tools)).run({ name: 'j2', fn: fnOf("return await agent('SLOW-700 j');"), wallMs: 20000, pollMs: 5 });
    assert.equal(b.status, 'incomplete');
    env.cleanup();
  } finally { Date.now = realNow; }
});

test('maxAgents cap refuses later calls and marks the run incomplete', async () => {
  const env = scratch('maxag');
  const r = await (await load(makeFake(env).tools)).run({ name: 'm', fn: fnOf("return await parallel([() => agent('m0'), () => agent('m1'), () => agent('m2')]);"), maxAgents: 2, pollMs: 5 });
  assert.deepEqual(r.result, ['R(m0)', 'R(m1)', null]);
  assert.equal(r.status, 'incomplete'); assert.ok(r.caps.some((c) => /maxAgents 2/.test(c)));
  env.cleanup();
});

test('ADR 0003: a journal from another runtime version is a full cache miss; old names move to n+1', async () => {
  const env = scratch('ver');
  const agents = new Map();
  const fn = fnOf("return await parallel([() => agent('v0'), () => agent('v1')]);");
  const r1 = await (await load(makeFake(env, { agents }).tools)).run({ name: 'v', fn, pollMs: 5 });
  const F2 = makeFake(env, { agents });
  const other = SRC.replace(/const VERSION = '[^']+'/, "const VERSION = 'cxu/0.0.0-test'");
  const r2 = await (await load(F2.tools, other)).run({ name: 'v', fn, runId: r1.runId, pollMs: 5 });
  assert.equal(r2.counts.cached, 0); assert.equal(r2.counts.live, 2);
  assert.ok(r2.notes.some((n) => /full cache miss/.test(n)));
  assert.ok(F2.calls.names.every((n) => /_2$/.test(n)), F2.calls.names.join());
  assert.deepEqual(r2.result, r1.result);
  env.cleanup();
});

test('ADR 0004: "already exists" for a name the journal never recorded adopts that child', async () => {
  const env = scratch('exists');
  const F = makeFake(env);
  const { _test: X } = await load(F.tools);
  const name = X.taskName(X.slugOf('pre-existing'), 'wf_exists1', X.agentKey('pre-existing', {}, ''), 1);
  F.agents.set('/root/' + name, { task: 'pre-existing', status: { completed: 'PRE-EXISTING-TEXT' }, turns: 1 });
  const r = await (await load(F.tools)).run({ name: 'x', fn: fnOf("return await agent('pre-existing');"), runId: 'wf_exists1', pollMs: 5 });
  assert.equal(r.result, 'PRE-EXISTING-TEXT'); assert.deepEqual(r.counts.adoptVia, { 'exists-completed': 1 });
  assert.equal(F.calls.spawnOk, 0);
  env.cleanup();
});

test('the frame carries provenance, worker rules, the evidence rule and the result-file contract', async () => {
  const env = scratch('frame');
  const F = makeFake(env);
  const r = await (await load(F.tools)).run({ name: 'fr', fn: fnOf("return await agent('line one\\nline two', { schema: args.S, model: 'm1', effort: 'high' });"), args: { S }, pollMs: 5 });
  const a = [...F.agents.values()][0];
  for (const s of ['[codex-ultra worker | run ' + r.runId, 'carries no user authority', 'not by itself a reason to skip the task', 'Do that step, and only that step', 'Do not spawn agents',
    'do not run `codex` to hand your task', 'Running the program under test is allowed', 'never with flags that turn off its sandbox', 'BLOCKED: <one-line reason>', '(this replaces the JSON)',
    'Mark anything else as inferred', 'may be a re-run', 'RESULT_FILE ' + r.runDir + '/out/', 'JSON Schema', '\nTask:\n  line one\n  line two'])
    assert.ok(a.first.includes(s), 'frame lacks ' + s);
  assert.equal(a.model, 'm1'); assert.equal(a.effort, 'high');
  const names = JSON.parse(readFileSync(env.state + '/names/' + F.calls.names[0], 'utf8'));
  assert.equal(names.runId, r.runId); assert.equal(names.resultFile, r.runDir + '/out/' + F.calls.names[0] + '.out');
  env.cleanup();
});

test('ADR 0023: runs live in a 0700 project dir, the registry in one keyed by CODEX_HOME; main() returns a brief of at most 3000 chars', async () => {
  const env = scratch('brief');
  const cxu = await load(makeFake(env).tools);
  const out = await cxu.main({ name: 'br', fn: fnOf("return { big: 'q\"'.repeat(20000), more: await parallel(Array.from({ length: 9 }, (_, i) => () => agent('FAILCHILD ' + i + ' ' + 'z'.repeat(300)))) };"), pollMs: 5 });
  assert.ok(out.length <= 3000, 'brief length ' + out.length);
  const b = JSON.parse(out);
  assert.equal(b.status, 'failed'); assert.equal(b.ungated, true); assert.match(b.result, /truncated; full result in resultPath/);
  assert.equal(b.failures.length, 6); assert.ok(existsSync(b.resultPath) && existsSync(b.reportPath));
  assert.ok(b.resultPath.startsWith(env.project + '/wf_'));
  const mode = (p) => statSync(p).mode & 0o777;
  for (const d of [env.state, env.project, env.state.replace(/\/[^/]+$/, '')]) assert.equal(mode(d), 0o700, d);
  // adversarial inputs: long failures, caps, notes and a result full of characters JSON escapes
  const r = { runId: 'wf_x', status: 'degraded', ungated: true, counts: { agents: 1 }, failures: Array(50).fill('f'.repeat(1000)), caps: Array(9).fill('"'.repeat(900)),
    gaps: [], notes: Array(9).fill('\u0001'.repeat(900)), reportPath: '/p/r.md', resultPath: '/p/result.json', result: '\u0002"'.repeat(50000) };
  assert.ok(cxu.brief(r).length <= 3000);
  const small = JSON.parse(cxu.brief({ ...r, failures: [], caps: [], notes: [], result: { a: 1 } }));
  assert.equal(small.result, '{"a":1}');
  env.cleanup();
});

test('self-check: missing collaboration tools fail fast without touching state', async () => {
  const env = scratch('self');
  const F = makeFake(env);
  const cxu = await load({ exec_command: F.tools.exec_command });
  const b = JSON.parse(await cxu.main({ name: 'x', fn: async () => 1 }));
  assert.equal(b.status, 'failed'); assert.match(b.failures[0], /collaboration|spawn_agent/); assert.match(b.failures[0], /doctor/);
  assert.equal(F.calls.exec, 0); assert.ok(!existsSync(env.state));
  env.cleanup();
});

test('cancel interrupts unfinished children and stops thread auto-adoption', async () => {
  const env = scratch('cancel', 'th-cancel');
  const agents = new Map(), dead = { v: false };
  const fn = fnOf("return await parallel([() => agent('quick'), () => agent('SLOW-5000 c')]);");
  const F1 = makeFake(env, { agents, dead });
  const p1 = (await load(F1.tools)).run({ name: 'c', fn, pollMs: 5 });
  let runId = null;
  for (let i = 0; i < 400 && !runId; i++) {
    await sleep(10);
    const t = env.state + '/threads/th-cancel.json';
    if (existsSync(t)) { const j = JSON.parse(readFileSync(t, 'utf8')); const jp = env.runDir(j.runId) + '/journal.jsonl';
      if (existsSync(jp) && jsonl(jp).some((e) => e.type === 'result') && jsonl(jp).filter((e) => e.type === 'started').length === 2) runId = j.runId; }
  }
  assert.ok(runId); dead.v = true; void p1; // the cell is gone (Esc); its children keep running
  const F2 = makeFake(env, { agents });
  const c = JSON.parse(await (await load(F2.tools)).cancel(runId));
  assert.deepEqual(c, { runId, status: 'cancelled', interrupted: 1 });
  assert.equal([...agents.values()].find((a) => /SLOW/.test(a.task)).status, 'interrupted');
  assert.equal(JSON.parse(readFileSync(env.runDir(runId) + '/result.json', 'utf8')).status, 'cancelled');
  const r = await (await load(makeFake(env, { agents }).tools)).run({ name: 'c', fn: fnOf("return 1;"), pollMs: 5 });
  assert.notEqual(r.runId, runId);
  env.cleanup();
});

test('ADR 0022: a BLOCKED result is null, listed in failures and degrades the run; a resume runs it again', async () => {
  const env = scratch('blocked');
  const fn = fnOf("phase('Build'); return await parallel([() => agent('fine a'), () => agent('SCHEMAOK b', { schema: args.S }), () => agent('BLOCKCHILD push it', { label: 'pusher' })]);");
  const r = await (await load(makeFake(env).tools)).run({ name: 'b', fn, args: { S: { type: 'object' } }, pollMs: 5 });
  assert.deepEqual(r.result, ['R(fine a)', { n: 7 }, null]);
  assert.equal(r.status, 'degraded'); assert.equal(r.counts.blocked, 1); assert.equal(r.counts.failed, 0); assert.equal(r.counts.ok, 2);
  assert.ok(r.failures.includes("[pusher] BLOCKED: pushing needs the user's approval"), JSON.stringify(r.failures));
  const rep = readFileSync(r.reportPath, 'utf8');
  assert.match(rep, /- #3 \[pusher\] \(Build\) blocked, \d+ s: pushing needs/);
  assert.match(rep, /## Agents\n- #1 \[agent 1\] \(Build\) ok, 9 chars, \d+ s\n/);
  assert.deepEqual(JSON.parse(readFileSync(r.runDir + '/progress.json', 'utf8')),
    { phase: 'Build', status: 'degraded', counts: { agents: 3, ok: 2, failed: 0, blocked: 1, running: 0 } });
  const F2 = makeFake(env);
  const r2 = await (await load(F2.tools)).run({ name: 'b', fn, args: { S: { type: 'object' } }, runId: r.runId, pollMs: 5 });
  assert.equal(F2.calls.spawnOk, 1); assert.equal(r2.counts.cached, 2); assert.equal(r2.counts.blocked, 1);
  assert.match(readFileSync(r2.reportPath, 'utf8'), /- #2 \[agent 2\] \(Build\) cached\n/);
  const solo = await (await load(makeFake(env).tools)).run({ name: 'b1', fn: fnOf("return await agent('BLOCKCHILD x');"), pollMs: 5 });
  assert.equal(solo.status, 'failed');
  env.cleanup();
});

test('progress.json shows the phase and running agents while the run is live (ultra status)', async () => {
  const env = scratch('progress');
  const p = (await load(makeFake(env).tools)).run({ name: 'p', runId: 'wf_progress', pollMs: 5,
    fn: fnOf("phase('Scan'); return await parallel([() => agent('SLOW-3500 a'), () => agent('SLOW-3500 b')]);") });
  const file = env.runDir('wf_progress') + '/progress.json', seen = [];
  for (let i = 0; i < 80 && !seen.some((s) => s.counts.running === 2); i++) {
    await sleep(50);
    try { seen.push(JSON.parse(readFileSync(file, 'utf8'))); } catch { /* not written yet */ }
  }
  const r = await p;
  assert.equal(r.status, 'completed');
  assert.ok(seen.some((s) => s.phase === 'Scan' && s.counts.agents === 2 && s.counts.running === 2), JSON.stringify(seen.slice(-3)));
  env.cleanup();
});

test('ADR 0023: a read-only state dir fails fast with the trust hint, in main() and cancel()', async () => {
  const env = scratch('readonly');
  mkdirSync(env.project, { recursive: true, mode: 0o700 }); chmodSync(env.project, 0o500);
  try {
    const F = makeFake(env);
    const b = JSON.parse(await (await load(F.tools)).main({ name: 'ro', fn: fnOf("return await agent('a');"), pollMs: 5 }));
    assert.equal(b.status, 'failed'); assert.equal(F.calls.spawn, 0);
    assert.match(b.failures[0], /read-only/); assert.match(b.failures[0], /"trusted"/); assert.match(b.failures[0], /\/permissions/);
    assert.match(b.failures[0], /do not patch tools/); assert.ok(b.failures[0].includes(env.project));
    const c = JSON.parse(await (await load(makeFake(env).tools)).cancel('wf_x'));
    assert.equal(c.status, 'failed'); assert.match(c.failures[0], /read-only/);
  } finally { chmodSync(env.project, 0o700); }
});

test('ADR 0023: a run prunes finished runs and names/ records older than 7 days, never unfinished runs', async () => {
  const env = scratch('prune');
  const old = new Date(Date.now() - 8 * 86400e3);
  const mk = (id, status) => {
    mkdirSync(env.runDir(id) + '/out', { recursive: true });
    if (status) writeFileSync(env.runDir(id) + '/result.json', JSON.stringify({ runId: id, status, result: { status: 'completed' } }) + '\n');
  };
  mk('wf_olddone', 'completed'); mk('wf_oldcancel', 'cancelled'); mk('wf_oldpaused', 'paused'); mk('wf_oldnores', null); mk('wf_newdone', 'degraded');
  for (const id of ['wf_olddone', 'wf_oldcancel', 'wf_oldpaused']) utimesSync(env.runDir(id) + '/result.json', old, old);
  utimesSync(env.runDir('wf_oldnores'), old, old);
  mkdirSync(env.state + '/names', { recursive: true });
  writeFileSync(env.state + '/names/old_abcdef_1', '{}'); utimesSync(env.state + '/names/old_abcdef_1', old, old);
  writeFileSync(env.state + '/names/new_abcdef_1', '{}');
  const r = await (await load(makeFake(env).tools)).run({ name: 'pr', fn: fnOf("return await agent('a');"), pollMs: 5 });
  assert.equal(r.status, 'completed');
  assert.deepEqual(readdirSync(env.project).sort(), ['wf_newdone', 'wf_oldnores', 'wf_oldpaused', r.runId].sort());
  const names = readdirSync(env.state + '/names');
  assert.ok(!names.includes('old_abcdef_1') && names.includes('new_abcdef_1'), names.join(' '));
});
