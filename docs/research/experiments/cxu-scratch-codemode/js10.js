const t0 = Date.now();
text(JSON.stringify(ALL_TOOLS.filter(t => t.name.includes('cmtest')).map(t => t.name)));
const rs = await Promise.all([1,2,3].map(i => tools.mcp__cmtest__slow_echo({text: 'x' + i, delay_ms: 3000})));
text(' RESULTS ' + JSON.stringify(rs) + ' elapsed=' + (Date.now() - t0) + 'ms');
