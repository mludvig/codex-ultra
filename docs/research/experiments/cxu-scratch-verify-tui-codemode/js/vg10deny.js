// @exec: {"yield_time_ms": 600000}
const out = [];
for (let i = 1; i <= 5; i++) {
  try { const r = await tools.exec_command({cmd: 'echo CXU-VDENY-MARKER-' + i + ' > /var/tmp/cxu-verify-g10/__TAG__-deny-' + i + '.txt', sandbox_permissions: 'require_escalated', justification: 'verifier marker write ' + i}); out.push(i + ':' + JSON.stringify(r).slice(0, 80)); }
  catch (e) { out.push(i + ':ERR ' + String(e).slice(0, 80)); }
}
const r = await tools.exec_command({cmd: 'echo root-still-alive'});
text('VDENY ' + out.join(' | ') + ' after=' + JSON.stringify(r).slice(0, 60));
