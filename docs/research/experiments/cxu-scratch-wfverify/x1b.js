export const meta = { name: 'vfy-x1b', description: 'Verifier probe X1b clocks', phases: [{ title: 'P1' }] }
const out = {}
try { out.temporalNow = String(Temporal.Now.instant()) } catch (e) { out.temporalNow = 'threw: ' + e.message }
try { out.intlNow = new Intl.DateTimeFormat('en-US', { timeStyle: 'medium', dateStyle: 'short', timeZone: 'UTC' }).format() } catch (e) { out.intlNow = 'threw: ' + e.message }
try { out.frozenAgent = Object.isFrozen(agent) } catch (e) { out.frozenAgent = 'threw: ' + e.message }
try { globalThis.agent = 1; out.reassignAgent = typeof agent } catch (e) { out.reassignAgent = 'threw: ' + e.message }
return out
