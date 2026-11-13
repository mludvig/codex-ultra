// @exec: {"yield_time_ms": 300000}
const r = await tools.exec_command({cmd: 'cat .cxu/runtime.js .cxu/workflow.js', max_output_tokens: 20000});
const AsyncFunction = (async () => {}).constructor;
await new AsyncFunction(r.output)();
