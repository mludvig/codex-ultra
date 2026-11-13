const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
await tools.collaboration__spawn_agent({task_name: 'r1', fork_turns: 'none', reasoning_effort: 'low', message: 'Run exactly one shell command: `printf hi > tui_r1.txt`. Then reply with exactly: r1 done'});
const a = await tools.exec_command({cmd: 'echo vtui_nested_one && date +%s > vt_a.txt'});
await sleep(40000);
const b = await tools.exec_command({cmd: 'echo vtui_nested_two && date +%s > vt_b.txt'});
const l = await tools.collaboration__list_agents({});
text('VTUI done t=' + (Date.now() - t0) + ' agents=' + JSON.stringify(l.agents.map(x => [x.agent_name, x.agent_status])));
