// @exec: {"yield_time_ms": 400000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function wave(prefix, N) {
  const names = Array.from({length: N}, (_, i) => prefix + (i + 1));
  const sp = await Promise.allSettled(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: 'Without using any tools, reply with exactly: ' + n + ' ok', fork_turns: 'none', reasoning_effort: 'low'})));
  const bad = sp.map((s, i) => s.status === 'rejected' ? names[i] + ':' + String(s.reason).slice(0, 60) : null).filter(Boolean);
  for (let i = 0; i < 120; i++) { const st = await tools.collaboration__list_agents({}); const m = st.agents.filter(a => names.some(n => a.agent_name.endsWith('/' + n))); if (m.length === N - bad.length && m.every(a => a.agent_status && typeof a.agent_status === 'object' && !('running' in a.agent_status) && !('pending_init' in a.agent_status))) break; await sleep(1000); }
  return prefix + ': ok=' + (N - bad.length) + ' rejected=' + bad.length + (bad.length ? ' first=' + bad[0] : '');
}
const r1 = await wave('a', 8);
const r2 = await wave('b', 8);
const st = await tools.collaboration__list_agents({});
text('WAVES ' + r1 + ' | ' + r2 + ' | listed=' + st.agents.length + ' t=' + (Date.now() - t0));
