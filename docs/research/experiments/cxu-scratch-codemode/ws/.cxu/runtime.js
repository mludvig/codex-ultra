// Prototype: Claude-style workflow primitives on Codex code mode (scratch test only).
const __sleep = ms => new Promise(r => setTimeout(r, ms));
let __seq = 0, __active = 0;
const __MAX = 3; // default v2 limit is 4 threads incl. root
const __log = [];
function log(m) { __log.push(String(m)); }
async function agent(prompt, opts = {}) {
  while (__active >= __MAX) await __sleep(250);
  __active++;
  const name = String(opts.label || 'agent').replace(/[^a-z0-9_]/g, '_') + '_' + (++__seq);
  try {
    let msg = prompt;
    if (opts.schema) msg += '\n\nReply with ONLY a JSON object matching this JSON Schema (no prose, no code fences):\n' + JSON.stringify(opts.schema);
    const t0 = Date.now();
    await tools.collaboration__spawn_agent({ task_name: name, message: msg, fork_turns: 'none' });
    for (;;) {
      const st = await tools.collaboration__list_agents({ path_prefix: name });
      const a = st.agents.find(x => x.agent_name.endsWith('/' + name));
      const s = a && a.agent_status;
      if (s && typeof s === 'object' && 'completed' in s) {
        log(name + ' done ' + (Date.now() - t0) + 'ms');
        if (!opts.schema) return s.completed;
        const v = JSON.parse(s.completed);
        for (const k of (opts.schema.required || [])) if (!(k in v)) throw new Error(name + ' missing ' + k);
        return v;
      }
      if (s && typeof s === 'object' && 'errored' in s) throw new Error(name + ' errored: ' + s.errored);
      if (s === 'interrupted' || s === 'shutdown' || s === 'not_found') throw new Error(name + ' ' + s);
      await __sleep(500);
    }
  } finally { __active--; }
}
const parallel = thunks => Promise.all(thunks.map((t, i) => t().catch(e => { log('parallel[' + i + '] failed: ' + e); return null; })));
const pipeline = (items, ...stages) => Promise.all(items.map(async (it, i) => {
  let v = it;
  for (const s of stages) { if (v == null) return null; try { v = await s(v); } catch (e) { log('pipeline[' + i + '] failed: ' + e); return null; } }
  return v;
}));
