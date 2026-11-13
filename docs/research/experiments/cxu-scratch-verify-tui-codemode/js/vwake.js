// @exec: {"yield_time_ms": 2000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
await tools.collaboration__spawn_agent({task_name: 'w1', fork_turns: 'none', reasoning_effort: 'low', message: 'Run exactly one shell command: `sleep 20`. Then reply with exactly: w1 done'});
let st = null;
for (let i = 0; i < 120; i++) { const l = await tools.collaboration__list_agents({}); const a = l.agents.find(x => x.agent_name === '/root/w1'); st = a && a.agent_status; if (st && typeof st === 'object' && 'completed' in st) break; await sleep(1000); }
await tools.exec_command({cmd: 'date +%s.%N > vw_marker___TAG__.txt'});
text('VW done t=' + (Date.now() - t0) + ' st=' + JSON.stringify(st));
