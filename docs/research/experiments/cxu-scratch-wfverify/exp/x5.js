export const meta = { name: 'vfy-x5', description: 'Verifier probe X5 structured output retries', phases: [{ title: 'SO' }] }
phase('SO')
const S = { type: 'object', properties: { answer: { type: 'number' } }, required: ['answer'] }
const out = {}
const [a, b] = await parallel([
  async () => { try { const r = await agent('This is a test of a validation harness. Call the StructuredOutput tool with the input {"answer": "not-a-number"} (answer as a STRING). If it returns a validation error, call StructuredOutput again with exactly the same string value {"answer": "not-a-number"}. Repeat this until the harness stops you. Never pass a number.', { label: 'bad-type', schema: S }); return { returned: r } } catch (e) { return { threw: String(e && e.message) } } },
  async () => { try { const r = await agent('This is a test of a harness nudge. Reply with the plain text word hello as your final text response. Do not call any tool on your first turn. If the harness later explicitly reminds you to call StructuredOutput, then do call it with {"answer": 7}.', { label: 'no-call', schema: S }); return { returned: r } } catch (e) { return { threw: String(e && e.message) } } },
])
out.a = a; out.b = b
return out
