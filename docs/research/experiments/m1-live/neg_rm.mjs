import { scratch, makeFake, load, fnOf, SRC } from '../../../../test/unit/fake.mjs';
const old = SRC.replace("const rmCmd = (path) => '{ [ ! -e ' + q(path) + ' ] || rm -- ' + q(path) + '; }';", "const rmCmd = (path) => 'rm -f ' + q(path);");
if (old === SRC) throw new Error('patch did not apply');
const env = scratch('negrm'); const big = 'x'.repeat(300000);
const r = await (await load(makeFake(env, { big }).tools, old)).run({ name: 'n', fn: fnOf("return (await agent('BIGFILE')).length;"), pollMs: 5 });
console.log(r.status, JSON.stringify(r.failures || r.error).slice(0, 300));
env.cleanup();
