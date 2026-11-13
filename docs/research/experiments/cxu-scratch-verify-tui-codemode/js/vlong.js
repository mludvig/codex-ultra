const t0 = Date.now();
text('VL-begin ');
await new Promise(r => setTimeout(r, __SLEEP__));
const r = await tools.exec_command({cmd: 'date +%s.%N > vl_marker___TAG__.txt; echo VL-shell'});
text('VL-end elapsed=' + (Date.now() - t0) + ' out=' + JSON.stringify(String(r.output || '').trim()));
