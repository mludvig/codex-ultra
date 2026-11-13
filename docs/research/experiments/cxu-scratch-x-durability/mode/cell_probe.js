const cxu = await new (async () => {}).constructor((await tools.exec_command({ cmd: "cat @RUNTIME@", login: false, max_output_tokens: 100000 })).output)();
text(await cxu.main({ name: 'durability-probe', resultFiles: true, concurrency: 4, args: {}, fn: async ({ agent, parallel, phase }) => {
  phase('work');
  const secs = [20, 40, 120, 120];
  return await parallel(secs.map((s, i) => () => agent('Run exactly this shell command and wait until it exits (it takes about ' + s + ' seconds; keep waiting until it prints): sleep ' + s + '; echo TOKEN-' + i + '-$(date +%s)\nYour result is the single line it printed that starts with TOKEN-.', { label: 'w' + i, effort: 'low' })));
}}));
