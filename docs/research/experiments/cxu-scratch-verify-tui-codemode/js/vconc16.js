// @exec: {"yield_time_ms": 600000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const N = 16;
const names = Array.from({length: N}, (_, i) => 'v' + (i + 1));
const ts = Date.now();
const r = await Promise.allSettled(names.map((n, i) => tools.collaboration__spawn_agent({task_name: n, fork_turns: 'none', reasoning_effort: 'low', message: 'Do not use any tools. Reply with exactly one line: the three smallest prime numbers greater than ' + ((i + 1) * 37) + ', comma separated.'})));
const spawn_ms = Date.now() - ts;
const ok = r.filter(x => x.status === 'fulfilled').length;
const rej = r.map((x, i) => x.status === 'rejected' ? names[i] + ':' + String(x.reason).slice(0, 80) : null).filter(Boolean);
const term = s => s && (typeof s === 'object' ? !('running' in s || 'pending_init' in s) : !['running', 'pending_init'].includes(s));
let kids = [];
for (let i = 0; i < 150; i++) { kids = (await tools.collaboration__list_agents({})).agents.filter(a => a.agent_name !== '/root'); if (kids.length >= ok && kids.every(a => term(a.agent_status))) break; await sleep(1000); }
const done = kids.filter(a => a.agent_status && typeof a.agent_status === 'object' && 'completed' in a.agent_status).length;
text('VC N=' + N + ' ok=' + ok + ' done=' + done + ' spawn_ms=' + spawn_ms + ' t=' + (Date.now() - t0) + ' rej=' + JSON.stringify(rej));
