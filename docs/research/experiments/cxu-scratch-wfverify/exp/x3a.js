export const meta = { name: 'vfy-x3', description: 'Verifier probe X3 concurrency and cache', phases: [{ title: 'Fan' }] }
phase('Fan')
const N = 6
const res = await parallel(Array.from({ length: N }, (_, i) => () =>
  agent(`Reply with exactly the token R${i} and nothing else. Do not use any tools.`, { label: `relabelled-${i}`, phase: 'Fan' })))
return { res }
