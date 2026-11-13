// @exec: {"yield_time_ms": 600000}
const t0 = Date.now();
await new Promise(r => setTimeout(r, 150000));
const r = await tools.exec_command({cmd: 'echo after-150s'});
text(r.output.trim() + ' elapsed=' + (Date.now() - t0) + 'ms');
