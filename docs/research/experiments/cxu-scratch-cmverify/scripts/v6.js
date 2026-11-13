// @exec: {"yield_time_ms": 200000}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const T = () => Date.now();
// A: exclusive apply_patch vs in-flight parallel-safe exec_command
let t0 = T();
const [shA, patchLat] = await Promise.all([
  tools.exec_command({cmd: "sleep 6; echo SLEPT"}),
  (async () => { await sleep(500); const t = T(); await tools.apply_patch("*** Begin Patch\n*** Add File: lock_test.txt\n+x\n*** End Patch\n"); return T() - t; })(),
]);
text("A: patch latency while 6s shell in flight = " + patchLat + "ms; total=" + (T() - t0) + "ms\n");
// B: exclusive wait_agent vs exec_command
const sp = await tools.collaboration__spawn_agent({task_name: "slow1", message: "Run the shell command `sleep 25` and then reply with exactly: slow-done", fork_turns: "none"});
await sleep(1500);
t0 = T();
const [w, shLat, spLat] = await Promise.all([
  tools.collaboration__wait_agent({timeout_ms: 10000}),
  (async () => { await sleep(300); const t = T(); await tools.exec_command({cmd: "echo quick"}); return T() - t; })(),
  (async () => { await sleep(400); const t = T(); const r = await tools.collaboration__list_agents({}); return T() - t; })(),
]);
text("B: wait_agent=" + JSON.stringify(w) + " exec_command latency during wait_agent=" + shLat + "ms list_agents latency=" + spLat + "ms total=" + (T() - t0) + "ms\n");
await tools.collaboration__interrupt_agent({target: sp.task_name});
