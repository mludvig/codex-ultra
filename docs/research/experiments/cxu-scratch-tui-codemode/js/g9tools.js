// @exec: {"yield_time_ms": 200000}
const sleep = ms => new Promise(r => setTimeout(r, ms));
await tools.collaboration__spawn_agent({task_name: 'q1', message: 'Call your `exec` tool once with this JavaScript: text(JSON.stringify(ALL_TOOLS.map(t => t.name))); then reply with exactly the output text.', fork_turns: 'none', reasoning_effort: 'low'});
let m;
for (let i = 0; i < 90; i++) { const st = await tools.collaboration__list_agents({}); m = st.agents.filter(a => a.agent_name === '/root/q1'); if (m.length && m[0].agent_status && typeof m[0].agent_status === 'object' && 'completed' in m[0].agent_status) break; await sleep(2000); }
text('ROOT_ALL_TOOLS=' + JSON.stringify(ALL_TOOLS.map(t => t.name)) + ' CHILD=' + JSON.stringify(m[0].agent_status));
