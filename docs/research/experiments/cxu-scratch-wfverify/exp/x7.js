export const meta = { name: 'vfy-x7', description: 'Verifier probe X7 worktree isolation', phases: [{ title: 'WT' }] }
phase('WT')
const [a, b] = await parallel([
  () => agent('Run `pwd` and `git rev-parse --abbrev-ref HEAD` with Bash and reply with both outputs on one line. Do not modify any files.', { label: 'wt-nochange', phase: 'WT', isolation: 'worktree' }),
  () => agent('Use Bash to run: echo hello > wt-probe.txt && pwd && git rev-parse --abbrev-ref HEAD . Reply with the pwd and branch outputs on one line.', { label: 'wt-change', phase: 'WT', isolation: 'worktree' }),
])
return { a, b }
