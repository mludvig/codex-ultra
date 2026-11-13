const t0 = Date.now();
const rs = await Promise.all([1,2,3].map(i => tools.exec_command({cmd: 'sleep 3; echo done' + i + ' $(date +%S.%N)', yield_time_ms: 10000})));
text(JSON.stringify(rs.map(r => r.output.trim())) + ' elapsed=' + (Date.now() - t0) + 'ms');
