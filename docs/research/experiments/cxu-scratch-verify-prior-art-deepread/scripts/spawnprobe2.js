// own probe: different calls than investigator's
const cp = require('child_process');
const out = [];
function t(name, f) { try { const r = f(); out.push(`${name}=OK:${String(r).trim().slice(0,30)}`); } catch (e) { out.push(`${name}=ERR:${e.code||e.message.slice(0,40)}`); } }
t('execSync-echo', () => cp.execSync('echo hi'));
t('spawnSync-ls-pipe', () => { const r = cp.spawnSync('ls', ['/'], {stdio:'pipe'}); if (r.error) throw r.error; return r.status; });
t('spawnSync-ls-ignore', () => { const r = cp.spawnSync('ls', ['/'], {stdio:'ignore'}); if (r.error) throw r.error; return r.status; });
t('execFileSync-ps', () => cp.execFileSync('ps', ['-o','pid=','-p', String(process.pid)]));
const p = cp.spawn('sh', ['-c','echo async'], {stdio:'pipe'});
let d=''; p.stdout.on('data', x=>d+=x); p.on('error', e=>{out.push('spawn-async=ERR:'+e.code); console.log(out.join(' | '));});
p.on('close', c => { out.push(`spawn-async=OK:${d.trim()}:${c}`); console.log(out.join(' | ')); });
