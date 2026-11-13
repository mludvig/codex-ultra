const names = ['c1','c2'];
const sleep = ms => new Promise(r => setTimeout(r, ms));
await Promise.all(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: 'Call the exec tool once with exactly this JavaScript: text("child ' + n + ' sees " + ALL_TOOLS.length + " tools; load=" + JSON.stringify(load("parentkey")))  -- then reply with exactly its output.', fork_turns: 'none'})));
store('parentkey', 'P');
let st;
for (let i = 0; i < 60; i++) {
  st = await tools.collaboration__list_agents({});
  const mine = st.agents.filter(a => names.some(n => a.agent_name === '/root/' + n));
  if (mine.length === names.length && mine.every(a => a.agent_status && typeof a.agent_status === 'object' && 'completed' in a.agent_status)) break;
  await sleep(2000);
}
text(JSON.stringify(st));
