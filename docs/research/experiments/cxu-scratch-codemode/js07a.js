// @exec: {"yield_time_ms": 2000}
store('k', {a: 1});
text('A1 before sleep');
notify('NOTIFY-from-A');
await new Promise(r => setTimeout(r, 6000));
text('A2 after 6s sleep');
const r = await tools.exec_command({cmd: 'echo hi-from-shell; pwd; touch /tmp/cxu-scratch-codemode/ro-test-file; echo touch_exit=$?'});
text('SHELL ' + JSON.stringify(r));
