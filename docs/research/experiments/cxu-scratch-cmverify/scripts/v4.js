const a = await tools.exec_command({cmd: "echo nested-ok"});
text("A=" + JSON.stringify(a.output) + "\n");
try { const b = await tools.exec_command({cmd: "echo BLOCKME"}); text("B=" + JSON.stringify(b) + "\n"); } catch (e) { text("B-REJECT=" + String(e) + "\n"); }
const p = await tools.apply_patch("*** Begin Patch\n*** Add File: hooktest.txt\n+hi\n*** End Patch\n");
text("P=" + JSON.stringify(p) + "\n");
