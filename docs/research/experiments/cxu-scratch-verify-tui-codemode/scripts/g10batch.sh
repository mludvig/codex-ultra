#!/bin/bash
V=/tmp/cxu-scratch-verify-tui-codemode; cd $V
B2=$HOME/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex
g() { echo "=== $*"; timeout 560 python3 -I scripts/g10as.py "$@"; }
g $B2 $V/homes/g10ar vg10ar-n6-v2-r1 js/vg10-6.js
g $B2 $V/homes/g10ar vg10ar-n6-v2-r2 js/vg10-6.js
g codex $V/homes/g10ar vg10ar-n6-v1-r1 js/vg10-6.js
g $B2 $V/homes/g10ar vg10nv-n6-v2-r1 js/vg10-6.js never
g codex $V/homes/g10ar vg10nv-n6-v1-r1 js/vg10-6.js never
g $B2 $V/homes/g10dn vg10dn-root-v2-r1 js/vg10deny.js
g codex $V/homes/g10dn vg10dn-root-v1-r1 js/vg10deny.js
g $B2 $V/homes/g10dn vg10dn-child-v2-r1 js/vg10denyc.js
echo G10-DONE
