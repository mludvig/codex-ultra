// @exec: {"yield_time_ms": 60000}
const r = {};
r.typeof_eval = typeof eval; r.typeof_Function = typeof Function;
try { r.eval_1p1 = eval('1+1'); } catch (e) { r.eval_err = String(e); }
try { r.indirect_eval = (0, eval)('typeof tools'); } catch (e) { r.indirect_eval_err = String(e); }
try { r.fn = new Function('a', 'b', 'return a*b')(6, 7); } catch (e) { r.fn_err = String(e); }
try { const AF = (async () => {}).constructor; r.af = await new AF('await new Promise(r=>setTimeout(r,10)); return typeof tools.exec_command')(); } catch (e) { r.af_err = String(e); }
r.globals = { require: typeof require, crypto: typeof crypto, TextEncoder: typeof TextEncoder, AsyncLocalStorage: typeof AsyncLocalStorage, setTimeout: typeof setTimeout, process: typeof process };
try {
  const out = await tools.exec_command({ cmd: "cat /tmp/cxu-scratch-verify-codemode-runtime/proto/runtime.js", login: false, max_output_tokens: 100000 });
  r.cat_keys = Object.keys(out); r.cat_len = (out.output || '').length;
  const cxu = await new (async () => {}).constructor(out.output)();
  r.loaded = { VERSION: cxu.VERSION, keys: Object.keys(cxu) };
} catch (e) { r.load_err = String(e && e.stack || e); }
text(JSON.stringify(r));
