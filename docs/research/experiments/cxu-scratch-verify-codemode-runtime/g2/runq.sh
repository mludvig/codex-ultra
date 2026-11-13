#!/bin/bash
V=/tmp/cxu-scratch-verify-codemode-runtime
xargs -P ${P:-4} -L 1 bash $V/g2/one.sh < $1 > $1.log 2>&1
echo QUEUE-DONE >> $1.log
