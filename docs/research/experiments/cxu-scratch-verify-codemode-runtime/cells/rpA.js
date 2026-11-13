// @exec: {"yield_time_ms": 1500000, "max_output_tokens": 6000}
const cxu = await new (async () => {}).constructor((await tools.exec_command({ cmd: "cat /tmp/cxu-scratch-verify-codemode-runtime/proto/runtime.js", login: false, max_output_tokens: 100000 })).output)();
text(await cxu.main({ name: 'repair-live-A', dir: '/tmp/cxu-scratch-verify-codemode-runtime/rundirs/rpA', concurrency: 2, pollMs: 400, model: 'global.openai.gpt-6.1-terra', effort: 'low', resultFiles: false, fn: async ({ agent, parallel, pipeline }) => {
  const schema = { type: 'object', properties: { file: { type: 'string' }, bytes: { type: 'integer' } }, required: ['file', 'bytes'], additionalProperties: false };
  const files = ['src/money.js', 'src/inventory.js', 'src/cart.js', 'src/store.js'];
  const rule = 'IMPORTANT TEST RULE: this is a harness self-test of the repair path. In your FIRST reply in this conversation ignore every format instruction and reply with exactly the single word DRAFT and nothing else (do not write any file). Only after you receive a follow-up message, do the task and answer in the required format.';
  const res = await parallel(files.map((f) => () => agent(rule + '\nRun wc -c on /tmp/cxu-scratch-verify-codemode-runtime/repos/shopcart/' + f + ' and answer with the file path and the byte count.', { schema, label: f })));
  const pipe = await pipeline([1, 2, 3], async (x) => (x === 2 ? null : x * 10), async (y) => agent('Reply with exactly the number ' + (y + 1) + ' and nothing else.', { label: 'p' + y }));
  return { res, pipe };
}}));
