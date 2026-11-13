export const meta = { name: 'vfy-x9', description: 'Verifier probe X9 nested workflow' }
const r = await workflow('vfy-saved', { a: 1 })
log('parent-log')
return { r }
