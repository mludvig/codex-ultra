// @exec: {"yield_time_ms": 120000}
const sleep = ms => new Promise(r => setTimeout(r, ms));
await sleep(3000);
await tools.exec_command({cmd: 'touch early.txt'});
await sleep(30000);
await tools.exec_command({cmd: 'touch late.txt'});
text('finished');
