// @exec: {"yield_time_ms": 600000}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const term = s => s && (typeof s === 'object' ? !('running' in s || 'pending_init' in s) : !['running', 'pending_init'].includes(s));
const out = [];
for (const w of ['a', 'b', 'c']) {
  const names = [1, 2, 3, 4].map(i => w + i);
  const r = await Promise.allSettled(names.map(n => tools.collaboration__spawn_agent({task_name: n, fork_turns: 'none', reasoning_effort: 'low', message: 'Do not use any tools. Reply with exactly: ' + n + ' ok'})));
  const ok = r.filter(x => x.status === 'fulfilled').length;
  const rej = r.filter(x => x.status === 'rejected').map(x => String(x.reason).slice(0, 60));
  for (let i = 0; i < 120; i++) { const k = (await tools.collaboration__list_agents({})).agents.filter(a => names.some(n => a.agent_name === '/root/' + n)); if (k.length === ok && k.every(a => term(a.agent_status))) break; await sleep(1000); }
  out.push(w + ': ok=' + ok + ' rej=' + JSON.stringify(rej));
}
const listed = (await tools.collaboration__list_agents({})).agents.length;
text('VWAVE ' + out.join(' | ') + ' listed=' + listed);
