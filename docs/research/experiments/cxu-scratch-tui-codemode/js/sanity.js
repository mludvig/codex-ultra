// @exec: {"yield_time_ms": 60000}
const names = ALL_TOOLS.map(t => t.name).sort();
text('ALL_TOOLS=' + JSON.stringify(names));
