// @exec: {"yield_time_ms": 1200000, "max_output_tokens": 30000}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const t0 = Date.now(); const out = [];
const L = (k, v) => out.push([((Date.now() - t0) / 1000).toFixed(1), k, v]);
const R = Math.random().toString(36).slice(2, 7).toUpperCase();
const M = { model: 'global.openai.gpt-6.1-terra', reasoning_effort: 'low', fork_turns: 'none' };
async function lst() { const r = await tools.collaboration__list_agents({}); return r.agents.map(a => [a.agent_name, a.agent_status]); }
async function stat(name) { const a = (await lst()).find(x => x[0] === '/root/' + name); return a ? a[1] : 'ABSENT'; }
async function until(name, pred, maxMs = 240000) {
  const s0 = Date.now(); const seen = [];
  for (;;) { const s = await stat(name); const k = JSON.stringify(s); if (seen[seen.length - 1] !== k) seen.push(k);
    if (pred(s)) return { s, seen, ms: Date.now() - s0 }; if (Date.now() - s0 > maxMs) return { s, seen, timeout: true }; await sleep(400); }
}
const fin = prev => s => s && typeof s === 'object' && ('completed' in s || 'errored' in s) && JSON.stringify(s) !== prev;
async function call(k, f) { try { const r = await f(); L(k, r); return r; } catch (e) { L(k + ':ERR', String(e && e.message || e)); return null; } }
const SECRET = 'KIWI-' + R; const FILE = '/tmp/cxu-scratch-verify-codemode-runtime/repos/shopcart/src/money.js';
// 1. child a does real tool work, then idles
await call('spawn_a', () => tools.collaboration__spawn_agent({ ...M, task_name: 'a', message: `Secret token for later: ${SECRET}. Use your shell tool to run: wc -c ${FILE} . Then reply with exactly: ACK-A <the byte count>` }));
let w = await until('a', fin(null)); L('a_done', w);
const aFirst = JSON.stringify(w.s);
// 2. spawn b -> forces eviction of idle a (1 child slot)
await call('spawn_b', () => tools.collaboration__spawn_agent({ ...M, task_name: 'b', message: 'Do not use tools. Reply with exactly: OK-B' }));
L('list_after_spawn_b', await lst());
w = await until('b', fin(null)); L('b_done', w);
L('list_b_done', await lst());
// 3. send_message to evicted a: should only queue
await call('send_msg_a_evicted', () => tools.collaboration__send_message({ target: 'a', message: 'NOTE-' + R + ': the meeting moved to Thursday.' }));
await sleep(15000); L('list_15s_after_send', await lst());
// 4. followup to evicted a: should reload with history
await call('followup_a_evicted', () => tools.collaboration__followup_task({ target: '/root/a', message: 'Reply with ONLY a JSON object: {"token": <the secret token from your first task>, "bytes": <the byte count you measured>, "notes": <every message you received after your first task, verbatim, as an array of strings>}' }));
L('list_after_followup', await lst());
w = await until('a', fin(aFirst)); L('a_reloaded_answer', w);
// 5. live repair on an evicted child: bad first answer, then repaired
await call('spawn_c', () => tools.collaboration__spawn_agent({ ...M, task_name: 'c', message: 'Answer with ONLY a JSON object {"n": <integer between 1 and 9>}. Special rule for this conversation: your FIRST reply must be the plain word DRAFT and nothing else (no JSON). From your second reply on, follow the JSON rule exactly.' }));
w = await until('c', fin(null)); L('c_first', w);
const cFirst = JSON.stringify(w.s); let parsed = null, perr = null;
try { parsed = JSON.parse(w.s.completed); } catch (e) { perr = String(e.message); } L('c_first_parse', { parsed, perr });
await call('spawn_d', () => tools.collaboration__spawn_agent({ ...M, task_name: 'd', message: 'Do not use tools. Reply with exactly: OK-D' }));
w = await until('d', fin(null)); L('d_done', w); L('list_d_done', await lst());
await call('followup_c_repair', () => tools.collaboration__followup_task({ target: '/root/c', message: `Your previous answer was rejected: it is not valid JSON (${perr}). Reply again with ONLY the JSON value required by your task.` }));
w = await until('c', fin(cFirst)); L('c_repaired', w);
try { L('c_repaired_parse', JSON.parse(w.s.completed)); } catch (e) { L('c_repaired_parse:ERR', String(e.message)); }
// 6. "repeat verbatim" fidelity after eviction, 2 children
for (const nm of ['e1', 'e2']) {
  const tok = 'Q7-' + nm + '-' + R;
  await call('spawn_' + nm, () => tools.collaboration__spawn_agent({ ...M, task_name: nm, message: `Do not use tools. Write a detailed paragraph of about 1200 characters explaining how a hash table handles collisions; include the exact token ${tok} somewhere in the middle. Your final message must be exactly that paragraph.` }));
  w = await until(nm, fin(null)); const orig = w.s.completed || '';
  await call('evictor_' + nm, () => tools.collaboration__spawn_agent({ ...M, task_name: 'x' + nm, message: 'Do not use tools. Reply with exactly: OK' }));
  await until('x' + nm, fin(null)); L('list_' + nm + '_evicted', (await lst()).map(x => x[0]));
  await call('followup_repeat_' + nm, () => tools.collaboration__followup_task({ target: '/root/' + nm, message: 'Repeat your previous final message verbatim, with nothing added.' }));
  w = await until(nm, s => s && typeof s === 'object' && 'completed' in s && s.completed !== orig);
  const rep = (w.s && w.s.completed) || '';
  L('repeat_' + nm, { origLen: orig.length, repLen: rep.length, identical: rep === orig, timeout: !!w.timeout, origHead: orig.slice(0, 80), repHead: rep.slice(0, 80) });
}
// 7. capacity: busy child holds the only slot
await call('spawn_g', () => tools.collaboration__spawn_agent({ ...M, task_name: 'g', message: 'Use your shell tool to run `sleep 20`, then reply with exactly: OK-G' }));
await sleep(5000); L('list_g_busy', await lst());
await call('followup_a_while_g_busy', () => tools.collaboration__followup_task({ target: '/root/a', message: 'Reply with exactly: OK-A9' }));
await call('spawn_h_while_g_busy', () => tools.collaboration__spawn_agent({ ...M, task_name: 'h', message: 'Reply with exactly: OK-H' }));
await call('send_msg_a_while_g_busy', () => tools.collaboration__send_message({ target: '/root/a', message: 'ping' }));
w = await until('g', fin(null)); L('g_done', w);
text(JSON.stringify({ R, SECRET, out }, null, 1));
