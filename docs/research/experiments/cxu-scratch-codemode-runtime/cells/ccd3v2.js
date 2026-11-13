// @exec: {"yield_time_ms": 1800000, "max_output_tokens": 8000}
const cxu = await new (async () => {}).constructor((await tools.exec_command({ cmd: "cat /tmp/cxu-scratch-codemode-runtime/proto/runtime.js", login: false, max_output_tokens: 100000 })).output)();
text(await cxu.main({ runId: 'wf_ccdiff02', scriptPath: '.cxu/tests/lanes-cc-edit.js', dir: '.cxu/runs', concurrency: 4, pollMs: 400, model: 'global.openai.gpt-6.1-terra', effort: 'low' }));
