export const meta = { name: 'vfy-x2b', description: 'Verifier probe X2b async-yielding long loop' }
let n = 0
for (let i = 0; i < 40000000000; i++) { n++; if (i % 10000000 === 0) await null }
return { n }
