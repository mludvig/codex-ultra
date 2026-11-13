text('eval=' + eval('1+1') + ' fn=' + (new Function('return 3'))() + ' rnd=' + (typeof Math.random()) + ' sc=' + typeof structuredClone + ' te=' + typeof TextEncoder + ' url=' + typeof URL);
const bad = await tools.exec_command({}).then(v => 'OK ' + JSON.stringify(v), e => 'REJECT ' + String(e));
text(' BADARGS ' + bad);
throw new Error('boom-uncaught');
