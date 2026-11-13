text('B load=' + JSON.stringify(load('k')));
text(' B typeof r=' + typeof r);
try { await import('fs'); } catch (e) { text(' B import err: ' + e); }
const pr = await tools.apply_patch('*** Begin Patch\n*** Add File: cm_test.txt\n+hello\n*** End Patch\n').catch(e => 'ERR ' + String(e));
text(' B patch: ' + JSON.stringify(pr));
const big = new Array(5e6).fill(1.5); text(' B bigarray ok len=' + big.length);
