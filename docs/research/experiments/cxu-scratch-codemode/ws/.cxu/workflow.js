const T0 = Date.now();
const words = ['ocean', 'forest', 'sun', 'night'];
const schema = { type: 'object', properties: { word: { type: 'string' }, color: { type: 'string' } }, required: ['word', 'color'] };
const res = await pipeline(words,
  w => agent('Name one color associated with the word "' + w + '". Do not use tools.', { label: 'color', schema }),
  r => agent('Reply with exactly the uppercase form of this text and nothing else: ' + r.color + '. Do not use tools.', { label: 'upper' }).then(u => ({ ...r, upper: u.trim() })));
const both = await parallel([() => agent('Reply with exactly: P1. No tools.', { label: 'p' }), () => Promise.reject(new Error('deliberate'))]);
text(JSON.stringify({ res, both, elapsed_ms: Date.now() - T0, log: __log }));
