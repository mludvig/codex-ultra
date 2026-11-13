#!/bin/bash
# usage: batch.sh "arm:task ..."  (runs 4 at a time)
C=/tmp/cxu-scratch-critic2
for x in $1; do echo $x; done | xargs -P ${P:-4} -I{} bash -c 'a=${1%%:*}; t=${1##*:}; ARM=$a TASK=$t BIN=${BIN:-codex} TMO=1500 TAG=${TAG:-} '$C'/bin/run.sh' _ {}
