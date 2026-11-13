// usage: node refkeys.mjs script.js  -> prints JSON {prompt: key} computed with Claude Code's formula (AsyncLocalStorage lanes)
import { readFileSync } from 'node:fs'; import { createHash } from 'node:crypto'; import { AsyncLocalStorage } from 'node:async_hooks';
const AF = (async () => {}).constructor;
function ci(e) { if (!e) return '{}'; const n = {}; for (const k of ['schema', 'model', 'effort', 'isolation', 'agentType', 'disallowedTools', 'bashCommandClamp']) { const h = e[k]; if (h === undefined || typeof h === 'function') continue; n[k] = h; } const s = (k) => { if (typeof k === 'function') return; if (Array.isArray(k)) return k.map(s); if (k && typeof k === 'object') { const h = {}; for (const T of Object.keys(k).sort()) { if (T !== '__proto__') h[T] = s(k[T]); } return h; } return k; }; return JSON.stringify(s(n)); }
const Yr = (e, n, r) => 'v2:' + createHash('sha256').update(r).update('\0').update(e).update('\0').update(ci(n)).digest('hex');
function nn(e, n, r) { const s = createHash('sha256').update(e).update('\0').update(n).update('\0'); if (typeof r === 'number') s.update(`slot:${r}`); else if (r === 'fork') s.update('fork'); else { s.update('join'); for (const k of r) s.update('\0').update(k); } return s.digest('hex'); }
const als = new AsyncLocalStorage(); const Fe = { prev: '' }; const keys = {};
const Tt = (R) => { const D = als.getStore() ?? Fe; const Ae = D.prev; D.prev = nn(Ae, R, 'fork'); const xe = []; return { inSlot: (we, fe) => { const et = { prev: nn(Ae, R, we) }; xe[we] = et; return als.run(et, fe); }, join: () => { D.prev = nn(D.prev, R, Array.from(xe, (w) => w?.prev ?? '')); } }; };
const agent = async (p, o) => { const be = als.getStore() ?? Fe; const me = Yr(String(p), o, be.prev); be.prev = me; keys[String(p)] = me; await new Promise((r) => setTimeout(r, Math.random() * 20)); return 'OK'; };
const parallel = async (R) => { const W = Tt('parallel'); await 0; const rs = await Promise.allSettled(R.map((t, i) => W.inSlot(i, async () => t()))); W.join(); return rs.map((r) => (r.status === 'fulfilled' ? r.value : null)); };
const pipeline = async (R, ...st) => { const D = Tt('pipeline'); await 0; const we = await Promise.allSettled(R.map((We, he) => D.inSlot(he, async () => { let v = await We; for (const ct of st) { if (v === null) break; v = await ct(v, We, he); } return v; }))); D.join(); return we.map((r) => (r.status === 'fulfilled' ? r.value : null)); };
const src = readFileSync(process.argv[2], 'utf8').replace(/^\s*export\s+const\s+meta\s*=/, 'const meta =');
await new AF('agent', 'parallel', 'pipeline', 'phase', 'log', 'args', 'budget', src)(agent, parallel, pipeline, () => {}, () => {}, {}, {});
console.log(JSON.stringify(keys));
