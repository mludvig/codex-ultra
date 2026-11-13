const t0 = Date.now();
text('T1-start ');
await new Promise(r => setTimeout(r, 45000));
const r = await tools.exec_command({cmd: 'date +%T.%N > t1_marker.txt; echo T1-shell-ok'});
text('T1-end elapsed=' + (Date.now() - t0) + ' shell=' + JSON.stringify(r.output));
