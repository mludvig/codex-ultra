#!/bin/sh
# inner worker launched from inside an outer Codex shell
cd /tmp/cxu-scratch-verify-prior-art-deepread/repo
/home/mludvig/.codex/packages/standalone/releases/0.167.1-x86_64-unknown-linux-musl/bin/codex exec --json --ephemeral --skip-git-repo-check --sandbox read-only -m global.openai.gpt-6.1-sol -c model_reasoning_effort='"low"'  "Use your shell tool to run: head -1 README.md . Reply with the first line of the file, or FAILED if you could not read it." </dev/null > /tmp/cxu-scratch-verify-prior-art-deepread/tests/K-o2i1.jsonl 2>/dev/null
python3 -I /tmp/cxu-scratch-verify-prior-art-deepread/scripts/summ.py /tmp/cxu-scratch-verify-prior-art-deepread/tests/K-o2i1.jsonl K-o2i1 $? 0
