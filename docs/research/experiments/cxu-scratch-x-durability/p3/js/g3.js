// G3 re-check on 0.168.0: followup_task to an LRU-evicted child (home p3g3: max_concurrent_threads_per_session = 2 -> one child slot)
const sleep = ms => new Promise(r => setTimeout(r, ms));
const t0 = Date.now(); const out = [];
const L = (k, v) => out.push([((Date.now() - t0) / 1000).toFixed(1), k, v]);
const R = Math.random().toString(36).slice(2, 7).toUpperCase();
const M = { reasoning_effort: 'low', fork_turns: 'none' };
async function lst() { const r = await tools.collaboration__list_agents({}); return r.agents.map(a => [a.agent_name, a.agent_status]); }
async function stat(name) { const a = (await lst()).find(x => x[0] === '/root/' + name); return a ? a[1] : 'ABSENT'; }
const term = s => s && (typeof s === 'string' ? !['running', 'pending_init', 'ABSENT'].includes(s) : ('completed' in s || 'errored' in s));
async function until(name, prev, maxMs = 240000) {
  const s0 = Date.now(); const seen = [];
  for (;;) { const s = await stat(name); const k = JSON.stringify(s); if (seen[seen.length - 1] !== k) seen.push(k);
    if (term(s) && k !== prev) return { s, seen, ms: Date.now() - s0 }; if (Date.now() - s0 > maxMs) return { s, seen, timeout: true }; await sleep(500); }
}
async function call(k, f) { try { const r = await f(); L(k, r); return r; } catch (e) { L(k + ':ERR', String(e && e.message || e)); return null; } }
const SECRET = 'KIWI-' + R;
await call('spawn_a', () => tools.collaboration__spawn_agent({ ...M, task_name: 'a', message: `Secret token for later: ${SECRET}. Use your shell tool to run: printf hello-g3 | wc -c . Then reply with exactly: ACK-A <the number it printed>` }));
let w = await until('a', null); L('a_done', w); const aFirst = JSON.stringify(w.s);
await call('spawn_b', () => tools.collaboration__spawn_agent({ ...M, task_name: 'b', message: 'Do not use tools. Reply with exactly: OK-B' }));
L('list_after_spawn_b', await lst());
w = await until('b', null); L('b_done', w); L('list_b_done', await lst());
await call('followup_a_evicted', () => tools.collaboration__followup_task({ target: '/root/a', message: 'Reply with ONLY a JSON object: {"token": <the secret token from your first task>, "n": <the number you measured>}' }));
L('list_after_followup', await lst());
w = await until('a', aFirst); L('a_reloaded_answer', w);
await call('spawn_c_while_a_busy_or_idle', () => tools.collaboration__spawn_agent({ ...M, task_name: 'c', message: 'Do not use tools. Reply with exactly: OK-C' }));
w = await until('c', null); L('c_done', w);
const ok = JSON.stringify(out).includes(SECRET + '\\"') || JSON.stringify(out).includes('"token\\":\\"' + SECRET);
text('G3 secret=' + SECRET + ' recalled=' + JSON.stringify(out.find(x => x[1] === 'a_reloaded_answer')) + '\n' + out.map(x => x.join(' ')).join('\n').slice(0, 6000));
