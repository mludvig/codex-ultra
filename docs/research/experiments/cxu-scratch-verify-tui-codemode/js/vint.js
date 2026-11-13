// @exec: {"yield_time_ms": 120000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const kids = await Promise.all(['k1', 'k2'].map(n => tools.collaboration__spawn_agent({task_name: n, fork_turns: 'none', reasoning_effort: 'low', message: 'Run exactly one shell command and nothing else: `sleep 35; date +%s.%N > vi_' + n + '___TAG__.txt`. Then reply with exactly: ' + n + ' done'}).then(v => v.task_name, e => 'ERR ' + e)));
const sh = tools.exec_command({cmd: 'sleep 35; date +%s.%N > vi_cell___TAG__.txt; echo cellshell', yield_time_ms: 60000});
await sleep(20000);
await tools.exec_command({cmd: 'date +%s.%N > vi_after___TAG__.txt'});
await sh;
text('VI done ' + JSON.stringify(kids) + ' t=' + (Date.now() - t0));
