#!/bin/bash
# usage: nest.sh TAG BIN OUTER(none|sb|sbnonet) INNER_SANDBOX PROMPTKEY [extra inner args...]
V=/tmp/cxu-scratch-verify-prior-art-deepread
TAG=$1; BIN=$2; OUTER=$3; ISB=$4; PK=$5; shift 5
export CODEX_HOME=$V/home
cd $V/repo
case $PK in
  read)  PROMPT="Use your shell tool to run: head -1 README.md . Reply with the first line of the file, or FAILED if you could not read it.";;
  write) PROMPT="Create a file named v-$TAG.txt in the current directory containing the word hi (use a shell command). Reply DONE if the file exists afterwards, else FAILED.";;
  rmw)   PROMPT="Use a shell command to append the line 'edited-$TAG' to README.md, then show the last line of README.md. Reply DONE or FAILED.";;
esac
INNER=( $BIN exec --json ${EPH---ephemeral} --skip-git-repo-check --sandbox $ISB -m global.openai.gpt-6.1-sol -c model_reasoning_effort='"low"' "$@" "$PROMPT" )
OUT=$V/tests/$TAG.jsonl
start=$(date +%s.%N)
case $OUTER in
  none)    timeout 240 "${INNER[@]}" </dev/null >$OUT 2>$V/tests/$TAG.err;;
  sb)      timeout 240 $BIN sandbox -c sandbox_mode='"workspace-write"' -- "${INNER[@]}" </dev/null >$OUT 2>$V/tests/$TAG.err;;
  sbnonet) timeout 240 $BIN sandbox -c sandbox_mode='"workspace-write"' -c sandbox_workspace_write.network_access=false -- "${INNER[@]}" </dev/null >$OUT 2>$V/tests/$TAG.err;;
esac
rc=$?
end=$(date +%s.%N)
python3 -I $V/scripts/summ.py $OUT "$TAG" $rc $(echo "$end - $start" | bc)
