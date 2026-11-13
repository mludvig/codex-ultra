export const meta = { name: 'cxu-probe', description: 'Probe workflow runtime semantics', phases: [{ title: 'Probe' }] }
phase('Probe')
const probes = {}
const D = Date
try { D['now'](); probes.dateNow = 'ok' } catch (e) { probes.dateNow = 'threw: ' + e.message }
try { Math['random'](); probes.random = 'ok' } catch (e) { probes.random = 'threw: ' + e.message }
try { new D(); probes.newDateNoArgs = 'ok' } catch (e) { probes.newDateNoArgs = 'threw: ' + e.message }
try { D(); probes.bareDateCall = 'ok' } catch (e) { probes.bareDateCall = 'threw: ' + e.message }
try { probes.dateFixed = new D(0).toISOString() } catch (e) { probes.dateFixed = 'threw: ' + e.message }
try { Object.prototype.cxu = 1; probes.protoMutate = 'ok' } catch (e) { probes.protoMutate = 'threw: ' + e.message }
probes.types = { process: typeof process, require: typeof require, fetch: typeof fetch, WeakRef: typeof WeakRef, setTimeout: typeof setTimeout, queueMicrotask: typeof queueMicrotask, structuredClone: typeof structuredClone }
probes.budget = { total: budget.total, remaining: String(budget.remaining()) }
probes.args = args
const [a, b, c] = await parallel([
  () => agent('Reply with exactly the word PING and nothing else.', { label: 'text-agent' }),
  () => agent('Return answer=42 via the structured output tool. Do not use any other tool.', { label: 'schema-agent', schema: { type: 'object', properties: { answer: { type: 'number' } }, required: ['answer'] } }),
  () => { throw new Error('boom') },
])
probes.text = a
probes.schema = b
probes.thrownSlot = c
log('probe done')
return probes
