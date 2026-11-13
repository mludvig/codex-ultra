// @exec: {"yield_time_ms": 1500000, "max_output_tokens": 4000}
const N = __N__, MODE = '__MODE__', CONC = 10, TAG = '__TAG__';
const sleep = ms => new Promise(r => setTimeout(r, ms));
const files = ['tasktrack/auth.py','tasktrack/cli.py','tasktrack/models.py','tasktrack/server.py','tasktrack/storage.py','shopcart/src/money.js','shopcart/src/inventory.js','shopcart/src/cart.js','shopcart/src/store.js','shopcart/src/server.js'];
const aspects = ['correctness bugs', 'error handling', 'security', 'readability and naming', 'test coverage gaps', 'performance'];
const base = '/tmp/cxu-scratch-verify-codemode-runtime/repos/';
const outDir = '/tmp/cxu-scratch-verify-codemode-runtime/g5out/' + TAG;
await tools.exec_command({ cmd: 'mkdir -p ' + outDir, login: false });
const jobs = []; for (let i = 0; i < N; i++) jobs.push({ i, file: files[i % files.length], aspect: aspects[Math.floor(i / files.length) % aspects.length] });
function prompt(j) {
  const p = `${base}${j.file.startsWith('tasktrack') ? 'tasktrack-src/' : ''}${j.file}`;
  const out = `${outDir}/r${j.i}.md`;
  let s = `You are a code reviewer. Read ${p} (use your shell tool) and review it for ${j.aspect}. Write 250-400 words with concrete line references.`;
  if (MODE === 'file') s += ` Write the review to ${out} with your shell tool (for example with a heredoc). Your final message must be exactly one line: RESULT_FILE ${out}`;
  else if (MODE === 'json') s += ` Write the review to ${out} with your shell tool. Your final message must be ONLY a compact JSON object: {"file":"${out}","findings":<number of distinct issues>}`;
  else s += ' Your final message is the full review.';
  return s;
}
const st = {}; let next = 0, running = 0; const t0 = Date.now();
async function spawn(j) { await tools.collaboration__spawn_agent({ task_name: 'r' + j.i, message: prompt(j), model: 'global.openai.gpt-6.1-terra', reasoning_effort: 'low', fork_turns: 'none' }); st['/root/r' + j.i] = { j, done: false }; running++; }
while (next < N && running < CONC) await spawn(jobs[next++]);
while (Object.values(st).filter(x => x.done).length < N) {
  const l = await tools.collaboration__list_agents({});
  for (const a of l.agents) { const x = st[a.agent_name]; if (!x || x.done) continue; const s = a.agent_status;
    if (s && typeof s === 'object' && ('completed' in s || 'errored' in s)) { x.done = true; x.final = s.completed || ''; x.err = s.errored; running--; } }
  while (next < N && running < CONC) await spawn(jobs[next++]);
  if (Date.now() - t0 > 1400000) break;
  await sleep(700);
}
const fins = Object.values(st);
const re = MODE === 'file' ? /^RESULT_FILE \S+$/ : MODE === 'json' ? /^\{.*\}$/ : /./;
const ok = fins.filter(x => re.test((x.final || '').trim())).length;
const lens = fins.map(x => (x.final || '').length).sort((a, b) => a - b);
const fsz = (await tools.exec_command({ cmd: `wc -c ${outDir}/*.md 2>/dev/null | tail -1`, login: false })).output.trim();
await sleep(3000);
text(JSON.stringify({ TAG, N, MODE, done: fins.filter(x => x.done).length, errored: fins.filter(x => x.err).length, format_ok: ok, finalLenMin: lens[0], finalLenMed: lens[Math.floor(lens.length / 2)], finalLenMax: lens[lens.length - 1], finalTotal: lens.reduce((a, b) => a + b, 0), files: fsz, secs: Math.round((Date.now() - t0) / 1000) }));
