import sys, json
tag = sys.argv[1]
data = sys.stdin.read()
with open('/tmp/cxu-scratch-critic/hook-events-e3.log', 'a') as f:
    f.write(tag + ' ' + data.replace('\n', ' ') + '\n')
if tag in ('SESSIONSTART', 'UPS', 'SUBSTART'):
    ev = {'SESSIONSTART': 'SessionStart', 'UPS': 'UserPromptSubmit', 'SUBSTART': 'SubagentStart'}[tag]
    print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": "HOOKCTX-" + tag}}))
sys.exit(0)
