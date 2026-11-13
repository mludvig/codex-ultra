// @exec: {"yield_time_ms": 240000}
const names = ['a1','a2','a3'];
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const spawned = await Promise.all(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: 'Reply with exactly the text: hello from ' + n + ' -- do not call any tools.', fork_turns: 'none'})));
text('SPAWNED ' + JSON.stringify(spawned) + ' at ' + (Date.now()-t0) + 'ms');
const w = await tools.collaboration__wait_agent({timeout_ms: 10000});
text('WAIT_AGENT ' + JSON.stringify(w) + ' at ' + (Date.now()-t0) + 'ms');
let st;
for (let i = 0; i < 90; i++) {
  st = await tools.collaboration__list_agents({});
  const mine = st.agents.filter(a => names.some(n => a.agent_name.endsWith('/' + n) || a.agent_name === n));
  if (mine.length === names.length && mine.every(a => a.agent_status && typeof a.agent_status === 'object' && 'completed' in a.agent_status)) break;
  await sleep(2000);
}
text('FINAL ' + JSON.stringify(st) + ' at ' + (Date.now()-t0) + 'ms');
