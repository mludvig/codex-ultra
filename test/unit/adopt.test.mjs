// ADR 0004 reconciliation: a cell that dies (Esc, restart) leaves children running; the next cell adopts them.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { scratch, makeFake, load, fnOf, jsonl, sleep } from './fake.mjs';

// Child fates at resume time: A completed with a final message only (still listed), B still running, C completed
// without a file and was then evicted (absent), D interrupted, E wrote its result file but is still in its turn.
function fates(a) {
  const t = a.task.trim(), file = a.turns === 1;
  if (!file) return { ms: 40, write: 'R(' + t + ')' }; // any follow-up: finish and write the file
  if (t === 'A-completed') return { ms: 200, text: 'R(A-completed)' };
  if (t === 'B-running') return { ms: 1500, write: 'R(B-running)' };
  if (t === 'C-evicted') return { ms: 200, text: 'R(C-evicted)', evict: 10 };
  if (t === 'D-interrupted') return { ms: 200, status: 'interrupted' };
  if (t === 'E-file') return { ms: 100, write: 'FILE(E)', status: 'running' };
  return { ms: 30, write: 'R(' + t + ')' };
}
const BODY = "const r = await parallel(['A-completed', 'B-running', 'C-evicted', 'D-interrupted', 'E-file'].map((t) => () => agent(t))); return [...r, await agent('N-after')];";

async function startDying(env, agents, runId) {
  const dead = { v: false };
  const F = makeFake(env, { agents, dead, behave: fates });
  const cxu = await load(F.tools);
  const p = cxu.run({ name: 'adopt', fn: fnOf(BODY), pollMs: 5, concurrency: 6, runId });
  void p; // never settles once the tools hang
  for (let i = 0; i < 600; i++) {
    await sleep(5);
    const t = env.thread && env.state + '/threads/' + env.thread + '.json';
    const id = runId || (t && existsSync(t) && JSON.parse(readFileSync(t, 'utf8')).runId);
    const jp = id && env.runDir(id) + '/journal.jsonl';
    if (jp && existsSync(jp) && jsonl(jp).filter((e) => e.type === 'started').length === 5) { dead.v = true; return { id, F }; }
  }
  throw new Error('run 1 never started 5 children');
}

test('ADR 0004: resume adopts each child by file, running, completed and follow-up; spawns only new work', async () => {
  const env = scratch('adopt5');
  const agents = new Map();
  const { id, F: F1 } = await startDying(env, agents, 'wf_unitadopt');
  await sleep(350); // A done, C done + evicted, D interrupted, E file written, B still running
  const F2 = makeFake(env, { agents, behave: fates });
  const r2 = await (await load(F2.tools)).run({ name: 'adopt', fn: fnOf(BODY), runId: id, pollMs: 5, concurrency: 6 });
  assert.deepEqual(r2.result, ['R(A-completed)', 'R(B-running)', 'R(C-evicted)', 'R(D-interrupted)', 'FILE(E)', 'R(N-after)']);
  assert.deepEqual(r2.counts.adoptVia, { completed: 1, running: 1, 'followup-absent': 1, 'followup-interrupted': 1, file: 1 });
  assert.equal(F1.calls.spawnOk, 5); assert.equal(F2.calls.spawnOk, 1, 'run 2 spawns only N-after');
  assert.equal(F2.calls.followup, 2);
  const j = jsonl(r2.journalPath);
  assert.equal(j.filter((e) => e.type === 'adopted').length, 5); assert.equal(j.filter((e) => e.type === 'result').length, 6);
  assert.equal(r2.status, 'completed');
  env.cleanup();
});

test('ADR 0004: main() without runId adopts this thread\'s unfinished run of the same workflow', async () => {
  const env = scratch('thread', 'th-adopt-1');
  const agents = new Map();
  const { id } = await startDying(env, agents, undefined);
  await sleep(350);
  const F2 = makeFake(env, { agents, behave: fates });
  const r2 = await (await load(F2.tools)).run({ name: 'adopt', fn: fnOf(BODY), pollMs: 5, concurrency: 6 });
  assert.equal(r2.runId, id); assert.ok(r2.notes.some((n) => /adopted this thread's unfinished run/.test(n)));
  assert.equal(F2.calls.spawnOk, 1);
  assert.equal(JSON.parse(readFileSync(env.state + '/threads/th-adopt-1.json', 'utf8')).status, 'completed');
  // finished now: the next main() starts a new run; a different workflow name never adopts
  const r3 = await (await load(makeFake(env, { agents }).tools)).run({ name: 'adopt', fn: fnOf("return 1;"), pollMs: 5 });
  assert.notEqual(r3.runId, id);
  env.cleanup();
});

test('ADR 0004: another workflow name in the same thread does not adopt', async () => {
  const env = scratch('thread2', 'th-adopt-2');
  const agents = new Map();
  const { id } = await startDying(env, agents, undefined);
  const r = await (await load(makeFake(env, { agents }).tools)).run({ name: 'other', fn: fnOf("return 1;"), pollMs: 5 });
  assert.notEqual(r.runId, id); assert.equal(r.result, 1);
  env.cleanup();
});

// Report 19: a cell whose turn ended without it (a blocked steer, a model that did not re-wait) is not killed; it
// runs again whenever a later turn is active. The gate stands in for that stall.
test('ADR 0018: a stalled cell that resumes after a newer cell took over its run writes nothing and ends superseded', async () => {
  const env = scratch('orphan', 'th-orphan-1');
  const agents = new Map();
  const behave = (a) => ({ ms: 150, write: 'R(' + a.task.trim() + ')' });
  const body = "const r = await parallel(['a', 'b', 'c'].map((t) => () => agent(t))); return [...r, await agent('after')];";
  const gate = { p: null }; let release;
  const F1 = makeFake(env, { agents, gate, behave });
  const p1 = (await load(F1.tools)).run({ name: 'orphan', fn: fnOf(body), pollMs: 5 });
  const tf = env.state + '/threads/th-orphan-1.json';
  let id = null;
  for (let i = 0; i < 400 && !id; i++) {
    await sleep(5);
    const t = existsSync(tf) && JSON.parse(readFileSync(tf, 'utf8'));
    const jp = t && env.runDir(t.runId) + '/journal.jsonl';
    if (jp && existsSync(jp) && jsonl(jp).filter((e) => e.type === 'started').length === 3) id = t.runId;
  }
  assert.ok(id, 'cell 1 started 3 children');
  gate.p = new Promise((r) => { release = r; }); // cell 1's turn ends; its next tool call waits
  const F2 = makeFake(env, { agents, behave });
  const r2 = await (await load(F2.tools)).run({ name: 'orphan', fn: fnOf(body), pollMs: 5 });
  assert.equal(r2.runId, id); assert.equal(r2.status, 'completed');
  assert.deepEqual(r2.result, ['R(a)', 'R(b)', 'R(c)', 'R(after)']);
  const files = ['/journal.jsonl', '/result.json', '/report.md'].map((f) => readFileSync(env.runDir(id) + f, 'utf8'));
  gate.p = null; release(); // a later turn: cell 1 runs again
  const r1 = await p1;
  assert.equal(r1.status, 'superseded');
  assert.deepEqual(['/journal.jsonl', '/result.json', '/report.md'].map((f) => readFileSync(env.runDir(id) + f, 'utf8')), files);
  assert.equal(JSON.parse(readFileSync(tf, 'utf8')).status, 'completed');
  assert.equal(F1.calls.spawnOk, 3, 'cell 1 spawned nothing after it resumed');
  env.cleanup();
});
