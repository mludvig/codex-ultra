export const meta = { name: 'vfy-x3', description: 'Verifier probe X3 concurrency and cache', phases: [{ title: 'Fan' }] }
phase('Fan')
const N = 6
const res = await parallel(Array.from({ length: N }, (_, i) => () =>
  agent(`${i === 3 ? "Reply with exactly the token EDITED3 and nothing else." : `Reply with exactly the token R${i} and nothing else.`} Do not use any tools.`, { label: `r${i}`, phase: 'Fan' })))
return { res }
