import sys, json
tag = sys.argv[1]
data = sys.stdin.read()
with open('/tmp/cxu-scratch-cmverify/hook-events.log', 'a') as f:
    f.write(tag + ' ' + data.replace('\n', ' ') + '\n')
if tag == 'PRE':
    try:
        j = json.loads(data)
        if 'BLOCKME' in json.dumps(j.get('tool_input')):
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "cxu-test hook denied BLOCKME"}}))
    except Exception as e:
        pass
sys.exit(0)
