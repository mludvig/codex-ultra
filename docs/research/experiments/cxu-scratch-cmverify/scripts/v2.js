// @exec: {"yield_time_ms": 240000}
const t0 = Date.now();
const names = ALL_TOOLS.map(t => t.name);
text("TOOLS=" + JSON.stringify(names) + "\n");
const ids = ["q1","q2","q3","q4"];
const spawns = [];
for await (const r of as_settled(ids.map(n => tools.collaboration__spawn_agent({task_name: n, message: "Reply with exactly the text: pong-" + n + " . Do not call any tools.", fork_turns: "none"})))) {
  spawns.push({i: r.index, s: r.status, v: r.status === "fulfilled" ? r.value : String(r.reason), t: Date.now() - t0});
}
text("SPAWNS=" + JSON.stringify(spawns) + "\n");
let final;
for (let k = 0; k < 60; k++) {
  const l = await tools.collaboration__list_agents({});
  const kids = l.agents.filter(a => a.agent_name !== "/root");
  if (kids.length && kids.every(a => a.agent_status && typeof a.agent_status === "object" && ("completed" in a.agent_status || "errored" in a.agent_status))) { final = l; break; }
  await new Promise(r => setTimeout(r, 1000));
}
text("LIST=" + JSON.stringify(final) + " t=" + (Date.now() - t0) + "\n");
