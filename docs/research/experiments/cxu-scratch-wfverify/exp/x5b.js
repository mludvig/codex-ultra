export const meta = { name: 'vfy-x5b', description: 'Verifier probe X5b retry cap and nudge', phases: [{ title: 'SO' }] }
phase('SO')
const IMPOSSIBLE = { type: 'object', properties: { answer: { type: 'string', pattern: '^(?!.*)$' } }, required: ['answer'] }
const S = { type: 'object', properties: { answer: { type: 'number' } }, required: ['answer'] }
const [a, b] = await parallel([
  async () => { try { const r = await agent('Validation-harness test. Call the StructuredOutput tool with {"answer": "x"}. If validation fails, try again with a different short string each time. Keep trying until the harness stops you.', { label: 'impossible', schema: IMPOSSIBLE }); return { returned: r } } catch (e) { return { threw: String(e && e.message) } } },
  async () => { try { const r = await agent('Harness nudge test. Step 1: reply with the plain text word hello and END YOUR TURN without calling any tool. Step 2: only if you later receive a message that contains the marker [structured-output-enforce], call StructuredOutput with {"answer": 7}.', { label: 'nudge', schema: S }); return { returned: r } } catch (e) { return { threw: String(e && e.message) } } },
])
return { a, b }
