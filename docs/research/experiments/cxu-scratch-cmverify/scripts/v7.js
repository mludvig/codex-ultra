// @exec: {"yield_time_ms": 240000}
const t0 = Date.now();
const poll = async (want) => {
  for (let k = 0; k < 90; k++) {
    const l = await tools.collaboration__list_agents({});
    const a = l.agents.find(x => x.agent_name === "/root/f1");
    if (a && a.agent_status && typeof a.agent_status === "object" && "completed" in a.agent_status && String(a.agent_status.completed).includes(want)) return a;
    await new Promise(r => setTimeout(r, 1000));
  }
  return "TIMEOUT";
};
const s = await tools.collaboration__spawn_agent({task_name: "f1", message: "Reply with exactly the text: first-f1 . Do not call any tools.", fork_turns: "none"});
text("SPAWN=" + JSON.stringify(s) + "\n");
text("P1=" + JSON.stringify(await poll("first-f1")) + " t=" + (Date.now() - t0) + "\n");
const f = await tools.collaboration__followup_task({target: "/root/f1", message: "Now reply with exactly the text: second-f1 . Do not call any tools."});
text("FOLLOWUP=" + JSON.stringify(f) + "\n");
text("P2=" + JSON.stringify(await poll("second-f1")) + " t=" + (Date.now() - t0) + "\n");
await new Promise(r => setTimeout(r, 35000));
text("END t=" + (Date.now() - t0) + "\n");
