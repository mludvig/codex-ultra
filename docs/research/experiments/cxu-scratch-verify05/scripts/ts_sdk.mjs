// V4: TS SDK live test: parallel threads w/ outputSchema + per-thread model/effort, resume, and approvalPolicy "untrusted".
import { Codex } from "/tmp/cxu-scratch-verify05/pkg-ts/node_modules/@openai/codex-sdk/dist/index.js";
const bin = process.argv[2];
const codex = new Codex({ codexPathOverride: bin });
const schema = { type: "object", properties: { word: { type: "string" } }, required: ["word"], additionalProperties: false };
const opts = (m, e) => ({ model: m, modelReasoningEffort: e, sandboxMode: "read-only", workingDirectory: "/tmp/cxu-scratch-verify05/repo" });
const t0 = Date.now();
const a = codex.startThread(opts("global.openai.gpt-6.1-sol", "low"));
const b = codex.startThread(opts("global.openai.gpt-6-luna", "medium"));
const [ra, rb] = await Promise.all([
  a.run("Run `sleep 3` in the shell, then answer with word=ALPHA", { outputSchema: schema }),
  b.run("Run `sleep 3` in the shell, then answer with word=BRAVO", { outputSchema: schema }),
]);
console.log("parallel ms", Date.now() - t0);
console.log("A", a.id, ra.finalResponse, ra.items.map((i) => i.type));
console.log("B", b.id, rb.finalResponse, rb.items.map((i) => i.type));
const a2 = codex.resumeThread(a.id, opts("global.openai.gpt-6.1-sol", "low"));
const r2 = await a2.run("What word did you answer last time? Reply with just the word.");
console.log("resume same id?", a2.id === a.id, "answer", r2.finalResponse);
try {
  const u = codex.startThread({ ...opts("global.openai.gpt-6.1-sol", "low"), approvalPolicy: "untrusted" });
  await u.run("Reply OK");
  console.log("untrusted: no error");
} catch (e) {
  console.log("untrusted ERROR:", String(e.message).split("\n").filter((l) => !/PATH aliases|Reading additional/.test(l)).join(" | ").slice(0, 300));
}
