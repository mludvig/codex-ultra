// @exec: {"yield_time_ms": 240000}
const t0 = Date.now();
const specs = [
  {task_name: "luna1", model: "global.openai.gpt-6-luna", reasoning_effort: "low", message: "Reply with exactly the text: LUNA-OK-4417 . Do not call any tools.", fork_turns: "none"},
  {task_name: "same1", message: "Reply with exactly the text: SAME-OK-9902 . Do not call any tools.", fork_turns: "none"}
];
const spawns = [];
for (const s of specs) {
  try { spawns.push(await tools.collaboration__spawn_agent(s)); } catch (e) { spawns.push("ERR " + String(e)); }
}
text("SPAWNS=" + JSON.stringify(spawns) + "\n");
let final;
for (let k = 0; k < 120; k++) {
  const l = await tools.collaboration__list_agents({});
  const kids = l.agents.filter(a => a.agent_name !== "/root");
  final = l;
  if (kids.length && kids.every(a => a.agent_status && typeof a.agent_status === "object" && ("completed" in a.agent_status || "errored" in a.agent_status))) break;
  await new Promise(r => setTimeout(r, 1000));
}
text("LIST=" + JSON.stringify(final) + " t=" + (Date.now() - t0) + "\n");
