export const meta = { name: 'vfy-x1', description: 'Verifier probe X1 no agents', phases: [{ title: 'P1' }] }
phase('P1')
const out = {}
out.globals = Object.getOwnPropertyNames(globalThis).sort()
try { out.dateNowLiteral = String(Date.now()) } catch (e) { out.dateNowLiteral = 'threw: ' + e.message }
try { out.randomLiteral = String(Math.random()) } catch (e) { out.randomLiteral = 'threw: ' + e.message }
try { out.evalStr = String(eval('1+1')) } catch (e) { out.evalStr = 'threw: ' + e.message }
try { out.fnCtor = String(new Function('return 2')()) } catch (e) { out.fnCtor = 'threw: ' + e.message }
try { await parallel(() => 1) ; out.parNonFn='ok' } catch (e) { out.parNonFn = 'threw: ' + e.message }
try { await parallel([Promise.resolve(1)]); out.parPromise='ok' } catch (e) { out.parPromise = 'threw: ' + e.message }
try { const big = []; for (let i = 0; i < 4097; i++) big.push(() => i); const r = await parallel(big); out.par4097 = 'ok len ' + r.length } catch (e) { out.par4097 = 'threw: ' + e.message }
try { const ok = []; for (let i = 0; i < 4096; i++) ok.push(() => i); const r = await parallel(ok); out.par4096 = 'ok len ' + r.length + ' last ' + r[4095] } catch (e) { out.par4096 = 'threw: ' + e.message }
const stagesSeen = []
out.pipe = await pipeline([1, 2, 3],
  (x, item, i) => { stagesSeen.push('s1:' + x + ':' + i); return x === 2 ? null : x * 10 },
  (x, item, i) => { stagesSeen.push('s2:' + x + ':' + item + ':' + i); if (x === 30) throw new Error('stage2boom'); return x + 1 })
out.stagesSeen = stagesSeen
console.warn('warn-line')
console.error('err-line')
log('log-line')
out.budget = { total: budget.total, spent: budget.spent(), remaining: String(budget.remaining()) }
out.args = args
out.big = 'Z'.repeat(9000)
return out
