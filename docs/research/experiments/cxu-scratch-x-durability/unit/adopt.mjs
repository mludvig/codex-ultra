// Offline check of the P2 reconciliation logic (runtime-adopt.js adoptState) under node with fake tools (scratch).
// usage: RTJS=/path/runtime[-adopt].js node adopt.mjs
// Run 1 is "Esc'd": after all 5 children are journaled as started, every tool call of run 1 hangs forever
// (cell killed, nothing more is journaled) while the fake children keep evolving. Run 2 resumes the same runId.
// Child fates at resume time: A completed (still listed), B still running, C completed then LRU-evicted
// (absent), D interrupted, E wrote its result file but never finished its turn.
import { readFileSync, rmSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
const SRC = readFileSync(process.env.RTJS, 'utf8');
const AF = (async () => {}).constructor;
let pass = 0, failN = 0;
const ok = (c, m) => { if (c) pass++; else { failN++; console.log('FAIL', m); } };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const agents = new Map(); const calls = { spawn: [0, 0], followup: [0, 0] };
const taskOf = (m) => { const i = m.indexOf('\nTask:\n'); return i < 0 ? m : m.slice(i + 7).replace(/^  /gm, ''); };
function makeTools(gen, dead) {
  const hang = () => new Promise(() => {});
  const T = {
    async exec_command({ cmd }) { if (dead.v) return hang(); const r = spawnSync('bash', ['-c', cmd], { encoding: 'utf8', maxBuffer: 1 << 26 }); return { exit_code: r.status, output: (r.stderr || '') + (r.stdout || '') }; },
    async collaboration__spawn_agent(a) {
      if (dead.v) return hang();
      calls.spawn[gen]++; const path = '/root/' + a.task_name; const task = taskOf(a.message).trim();
      if (agents.has(path)) throw new Error('agent with that name already exists');
      const ag = { task, status: 'pending_init', evicted: false, last: null }; agents.set(path, ag);
      const fm = /to the file (\S+) \(create/.exec(a.message);
      setTimeout(() => {
        ag.status = 'running';
        if (task === 'E-file' && fm) spawnSync('bash', ['-c', 'cat > ' + fm[1]], { input: 'FILE(E)' });
        const fin = { 'A-completed': 50, 'B-running': 900, 'C-evicted': 50, 'E-file': 600 }[task];
        if (fin) setTimeout(() => { ag.status = ag.last = { completed: 'R(' + task + ')' }; if (task === 'C-evicted') setTimeout(() => { ag.evicted = true; }, 10); }, fin);
        if (task === 'D-interrupted') setTimeout(() => { ag.status = 'interrupted'; }, 50);
        if (/^N-/.test(task)) setTimeout(() => { ag.status = ag.last = { completed: 'R(' + task + ')' }; }, 30);
      }, 1);
      return { task_name: path };
    },
    async collaboration__followup_task({ target, message }) {
      if (dead.v) return hang();
      calls.followup[gen]++; const a = agents.get(target); if (!a) throw new Error('live agent path `' + target + '` not found');
      a.evicted = false; a.status = 'running';
      setTimeout(() => { a.status = a.last && /repeat your previous final message verbatim/.test(message) ? a.last : { completed: 'R(' + a.task + ')' }; a.last = a.status; }, 40);
      return '';
    },
    async collaboration__list_agents() { if (dead.v) return hang(); return { agents: [{ agent_name: '/root', agent_status: 'running' }, ...[...agents].filter(([, a]) => !a.evicted).map(([n, a]) => ({ agent_name: n, agent_status: a.status }))] }; },
    async collaboration__interrupt_agent({ target }) { if (dead.v) return hang(); const a = agents.get(target); if (a) a.status = 'interrupted'; return ''; },
  };
  return T;
}
async function load(t) { globalThis.tools = t; return await new AF(SRC)(); }
const dir = '/tmp/cxu-scratch-x-durability/proto/tmp-adopt'; rmSync(dir, { recursive: true, force: true });
const script = "const r = await parallel(['A-completed', 'B-running', 'C-evicted', 'D-interrupted', 'E-file'].map((t) => () => agent(t))); return [...r, await agent('N-after')];";
const dead1 = { v: false };
const c1 = await load(makeTools(0, dead1));
let runId = null;
c1.run({ script, dir, pollMs: 5, concurrency: 6, resultFiles: true, runId: 'wf_unitadopt' });
for (let i = 0; i < 400; i++) {
  await sleep(5);
  try { const j = readFileSync(dir + '/wf_unitadopt/journal.jsonl', 'utf8').trim().split('\n').map((l) => JSON.parse(l)); if (j.filter((e) => e.type === 'started').length === 5) { runId = 'wf_unitadopt'; break; } } catch {}
}
// note: runId passed to run 1 makes it "resumed" with an empty journal; harmless (no prior lines).
dead1.v = true; ok(runId != null, 'run1 started 5');
await sleep(150); // A done, C done+evicted, D interrupted, E file written, B still running
const c2 = await load(makeTools(1, { v: false }));
const r2 = await c2.run({ script, dir, runId, pollMs: 5, concurrency: 6, resultFiles: true });
console.log('resume counts', JSON.stringify(r2.counts));
console.log('resume result', JSON.stringify(r2.result), 'spawns run1', calls.spawn[0], 'run2', calls.spawn[1], 'followups run2', calls.followup[1]);
const adopt = /adopt/.test(process.env.RTJS);
if (adopt) {
  ok(JSON.stringify(r2.counts.adoptVia) === JSON.stringify({ file: 1, completed: 1, running: 1, 'followup-absent': 1, 'followup-interrupted': 1 }) ||
     ['file', 'completed', 'running', 'followup-absent', 'followup-interrupted'].every((k) => r2.counts.adoptVia[k] === 1), 'adoptVia ' + JSON.stringify(r2.counts.adoptVia));
  ok(calls.spawn[1] === 1, 'run2 spawns only the never-started N-after: ' + calls.spawn[1]);
  ok(JSON.stringify(r2.result) === JSON.stringify(['R(A-completed)', 'R(B-running)', 'R(C-evicted)', 'R(D-interrupted)', 'FILE(E)', 'R(N-after)']), 'result ' + JSON.stringify(r2.result));
  const j = readFileSync(dir + '/' + runId + '/journal.jsonl', 'utf8').trim().split('\n').map((l) => JSON.parse(l));
  ok(j.filter((e) => e.type === 'adopted').length === 5 && j.filter((e) => e.type === 'result').length === 6, 'journal adopted/result');
} else {
  ok(calls.spawn[1] === 6, 'vanilla re-spawns all 5 unfinished + N-after: ' + calls.spawn[1]);
}
rmSync(dir, { recursive: true, force: true });
console.log('PASS', pass, 'FAIL', failN);
process.exit(failN ? 1 : 0);
