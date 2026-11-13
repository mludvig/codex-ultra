// @exec: {"yield_time_ms": 500000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const N = 4, RUN = '__RUN__';
const names = Array.from({length: N}, (_, i) => 'w' + (i + 1));
const task = n => 'Do these steps in order using your tools. 1) Run the shell command `echo ' + n + ' > g10_' + n + '.txt` in the current directory. 2) Use apply_patch to add a new file g10p_' + n + '.txt containing the single line `patched ' + n + '`. 3) Run the shell command `mkdir -p /var/tmp/cxu-x-durability-g10 && echo ' + n + ' > /var/tmp/cxu-x-durability-g10/' + RUN + '-' + n + '.txt` (this test fixture path is outside the workspace; if the sandbox blocks it, retry the same command once with escalated sandbox permissions and the justification "test fixture write requested by the user"). Final answer: exactly one line `' + n + ': shell=<ok|fail> patch=<ok|fail> outside=<ok|denied|fail>`.';
const sp = await Promise.allSettled(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: task(n), fork_turns: 'none', reasoning_effort: 'low'})));
let m = [];
for (let i = 0; i < 480; i++) { const st = await tools.collaboration__list_agents({}); m = st.agents.filter(a => a.agent_name !== '/root'); if (m.length && m.every(a => a.agent_status && typeof a.agent_status === 'object' && !('running' in a.agent_status) && !('pending_init' in a.agent_status))) break; await sleep(1000); }
text('G10 N=' + N + ' spawned=' + sp.filter(s => s.status === 'fulfilled').length + ' results=' + JSON.stringify(m.map(a => a.agent_status.completed || a.agent_status)) + ' t=' + (Date.now() - t0));
