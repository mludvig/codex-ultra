// @exec: {"yield_time_ms": 120000}
await tools.exec_command({cmd: "sleep 3; touch early.txt"});
text("early\n");
await tools.exec_command({cmd: "sleep 25; touch late.txt"});
text("late\n");
