// @exec: {"yield_time_ms": 240000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const spawn = n => tools.collaboration__spawn_agent({task_name: n, message: 'Reply with exactly: ok ' + n + ' (no tools).', fork_turns: 'none'}).then(v => ({n, ok: v}), e => ({n, err: String(e)}));
const done = async names => { for (let i = 0; i < 90; i++) { const st = await tools.collaboration__list_agents({}); const m = st.agents.filter(a => names.includes(a.agent_name.split('/').pop())); if (m.length === names.length && m.every(a => typeof a.agent_status === 'object' && a.agent_status && 'completed' in a.agent_status)) return m; await sleep(1500); } return 'TIMEOUT'; };
const w1 = await Promise.all(['b1','b2','b3','b4','b5'].map(spawn));
text('WAVE1 ' + JSON.stringify(w1));
const okNames = w1.filter(x => x.ok).map(x => x.n);
text(' WAVE1_DONE ' + JSON.stringify(await done(okNames)) + ' t=' + (Date.now()-t0));
const w2 = await Promise.all(['d1','d2','d3'].map(spawn));
text(' WAVE2 ' + JSON.stringify(w2));
const ok2 = w2.filter(x => x.ok).map(x => x.n);
if (ok2.length) text(' WAVE2_DONE ' + JSON.stringify(await done(ok2)) + ' t=' + (Date.now()-t0));
text(' LIST ' + JSON.stringify(await tools.collaboration__list_agents({})));
