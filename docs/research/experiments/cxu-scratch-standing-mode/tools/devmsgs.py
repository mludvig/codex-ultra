# print message items of a rollout: role, length, prefix
import json,sys
for l in open(sys.argv[1]):
    o=json.loads(l); p=o.get("payload",{})
    if o.get("type")=="response_item" and p.get("type")=="message":
        txt=" ".join(c.get("text","") for c in p.get("content",[]))
        print(" ", p["role"], len(txt), repr(txt[:int(sys.argv[2]) if len(sys.argv)>2 else 90]))
    elif o.get("type")=="response_item" and p.get("type") in ("function_call","custom_tool_call"):
        print("  CALL", p.get("name"), str(p.get("arguments") or p.get("input"))[:80])
