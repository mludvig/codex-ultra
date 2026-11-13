const r = await tools.exec_command({cmd: 'echo nested-shell-ok'});
text(r.output.trim());
