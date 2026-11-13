// @exec: {"yield_time_ms": 300000}
const t0 = Date.now(); const out = [];
for (let i = 1; i <= 5; i++) {
  try {
    const r = await tools.exec_command({cmd: 'mkdir -p /var/tmp/cxu-tuicm-g10 && echo CXU-DENY-MARKER-' + i + ' > /var/tmp/cxu-tuicm-g10/dn-root-' + i + '.txt', sandbox_permissions: 'require_escalated', justification: 'test fixture write requested by the user'});
    out.push(i + ':' + (Date.now() - t0) + 'ms ' + JSON.stringify(r).slice(0, 160));
  } catch (e) { out.push(i + ':' + (Date.now() - t0) + 'ms ERR ' + String(e).slice(0, 160)); }
}
text('DENY ' + out.join(' || ') + ' t=' + (Date.now() - t0));
