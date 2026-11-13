// @exec: {"yield_time_ms": 2000}
const t0 = Date.now(); const hb = []; let stop = false;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const tick = () => { hb.push(Date.now() - t0); if (!stop) setTimeout(tick, 1000); }; tick();
await sleep(12000);
const a0 = Date.now() - t0;
await tools.exec_command({cmd: 'date +%s.%N > vb_m1___TAG__.txt; echo m1'});
const a1 = Date.now() - t0;
await sleep(10000);
const b0 = Date.now() - t0;
await tools.exec_command({cmd: 'date +%s.%N > vb_m2___TAG__.txt; echo m2'});
const b1 = Date.now() - t0;
stop = true;
let maxgap = 0; for (let i = 1; i < hb.length; i++) maxgap = Math.max(maxgap, hb[i] - hb[i - 1]);
text('VB call1 issued=' + a0 + ' returned=' + a1 + ' call2 issued=' + b0 + ' returned=' + b1 + ' heartbeats=' + hb.length + ' maxgap=' + maxgap + ' total=' + (Date.now() - t0));
