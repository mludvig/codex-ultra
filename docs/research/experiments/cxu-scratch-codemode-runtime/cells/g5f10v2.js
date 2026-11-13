// @exec: {"yield_time_ms": 1800000, "max_output_tokens": 8000}
const cxu = await new (async () => {}).constructor((await tools.exec_command({ cmd: "cat /tmp/cxu-scratch-codemode-runtime/proto/runtime.js", login: false, max_output_tokens: 100000 })).output)();
text(await cxu.main({ scriptPath: '.cxu/tests/g5.js', args: { n: 10 }, dir: '.cxu/runs', concurrency: 10, pollMs: 500, resultFiles: true }));
