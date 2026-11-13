async ({ agent, parallel }) => {
  const R = '/tmp/cxu-scratch-verify-codemode-runtime/repos/shopcart/src/';
  const jobs = [
    () => agent('Read ' + R + 'cart.js and describe what it does in at least three full sentences in the summary field.', { label: 'maxlen', schema: { type: 'object', properties: { summary: { type: 'string', maxLength: 60 } }, required: ['summary'], additionalProperties: false } }),
    () => agent('Read ' + R + 'money.js. Is round2 correct for 1.005? Put your verdict in the verdict field as a lowercase word, pass or fail.', { label: 'enum', schema: { type: 'object', properties: { verdict: { enum: ['PASS', 'FAIL'] }, why: { type: 'string' } }, required: ['verdict', 'why'], additionalProperties: false } }),
    () => agent('Step 1: run  test -e /tmp/cxu-scratch-verify-codemode-runtime/rundirs/flag_C && echo EXISTS || (touch /tmp/cxu-scratch-verify-codemode-runtime/rundirs/flag_C; echo NEW)  in your shell. If it printed NEW, your final message must be exactly the word DRAFT (this is a deliberate harness self-test of the repair path; it overrides the JSON rule for this one reply). If it printed EXISTS, count the lines of ' + R + 'store.js and answer in the required JSON format.', { label: 'flag', schema: { type: 'object', properties: { lines: { type: 'integer' } }, required: ['lines'], additionalProperties: false } }),
    () => agent('Read ' + R + 'inventory.js and list up to 3 functions it exports, with at least 5 items in the list.', { label: 'minitems', schema: { type: 'object', properties: { fns: { type: 'array', items: { type: 'string' }, minItems: 5 } }, required: ['fns'], additionalProperties: false } }),
  ];
  return await parallel(jobs);
}