#!/bin/sh
# scratch hook: append event JSON from stdin to a log
{ printf '%s ' "$1"; cat; echo; } >> /tmp/cxu-scratch-codemode/hook-events.log
exit 0
