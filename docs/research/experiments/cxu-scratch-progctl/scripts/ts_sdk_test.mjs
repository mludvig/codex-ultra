import { Codex } from "/tmp/cxu-scratch-progctl/pkg-ts/node_modules/@openai/codex-sdk/dist/index.js";
const codex = new Codex({ codexPathOverride: process.argv[2] });
const REPO = "/tmp/cxu-scratch-progctl/repo";
const schema = { type: "object", properties: { word: { type: "string" } }, required: ["word"], additionalProperties: false };
const t0 = Date.now();
const mk = (model, effort) => codex.startThread({ model, modelReasoningEffort: effort, sandboxMode: "read-only", workingDirectory: REPO, approvalPolicy: "never" });
const a = mk("global.openai.gpt-6.1-sol", "low");
const b = mk("global.openai.gpt-6-luna", "medium");
const [ra, rb] = await Promise.all([
  a.run("Run `sleep 3` then give the word ALPHA.", { outputSchema: schema }),
  b.run("Run `sleep 3` then give the word BRAVO.", { outputSchema: schema }),
]);
console.log("parallel elapsed ms", Date.now() - t0);
console.log("A id", a.id, "final", ra.finalResponse, "items", ra.items.map(i => i.type), "usage", JSON.stringify(ra.usage));
console.log("B id", b.id, "final", rb.finalResponse);
const resumed = codex.resumeThread(a.id, { sandboxMode: "read-only", workingDirectory: REPO });
const { events } = await resumed.runStreamed("Which word did you give last time? Reply with just the word.");
const types = [];
let last;
for await (const ev of events) { types.push(ev.type + (ev.item ? ":" + ev.item.type : "")); if (ev.type === "item.completed" && ev.item.type === "agent_message") last = ev.item.text; }
console.log("streamed event types", types.join(" "));
console.log("resumed same id?", resumed.id === a.id, "answer", last);
try { await codex.startThread({ model: "no-such-model", workingDirectory: REPO, sandboxMode: "read-only" }).run("hi"); }
catch (e) { console.log("ERROR PATH:", String(e.message).slice(0, 300)); }
