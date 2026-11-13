import json, sys, glob, os

# usage: dump.py <trace_root> [mode]
# modes: tools (default), tooljson, dev, calls, all
root = sys.argv[1]
mode = sys.argv[2] if len(sys.argv) > 2 else "tools"


def payloads(d):
    fs = glob.glob(os.path.join(d, "payloads", "*.json"))
    return sorted(fs, key=lambda p: int(os.path.basename(p)[:-5]))


def text_of(content):
    if isinstance(content, str):
        return content
    out = []
    for c in content or []:
        if isinstance(c, dict):
            if "text" in c:
                out.append(c["text"])
            elif "encrypted_content" in c:
                out.append("[encrypted_content %s...]" % str(c["encrypted_content"])[:12])
            else:
                out.append(json.dumps(c)[:200])
    return "\n".join(out)


for d in sorted(glob.glob(os.path.join(root, "trace-*"))):
    meta = None
    for f in payloads(d):
        j = json.load(open(f))
        if "agent_path" in j and meta is None:
            meta = j
            print("=" * 80)
            print("THREAD", d.split("/")[-1][:40], "agent_path=", j.get("agent_path"), "task=", j.get("task_name"), "role=", j.get("agent_role"), "model=", j.get("model"))
        if "tools" in j and "input" in j:
            print("--- request", os.path.basename(f), "model=", j.get("model"), "reasoning=", j.get("reasoning"), "text=", j.get("text"))
            if mode in ("tools", "all"):
                for t in j["tools"]:
                    if t.get("type") == "namespace":
                        for s in t.get("tools", []):
                            p = s.get("parameters", {})
                            print("  ", t["name"] + "." + s["name"], sorted(p.get("properties", {}).keys()), "req=", p.get("required"))
                    else:
                        p = t.get("parameters", {}) or {}
                        print("  ", t.get("name", t.get("type")), sorted((p.get("properties") or {}).keys()), "req=", p.get("required"))
            if mode == "tooljson":
                print(json.dumps(j["tools"], indent=1))
            if mode in ("dev", "all"):
                for it in j["input"]:
                    if it.get("role") in ("developer", "system"):
                        print("  DEV:", text_of(it.get("content"))[:4000].replace("\n", "\\n"))
            if mode in ("calls", "all"):
                for it in j["input"]:
                    t = it.get("type")
                    if t == "function_call":
                        print("  CALL", it.get("namespace", ""), it.get("name"), str(it.get("arguments"))[:400])
                    elif t == "function_call_output":
                        print("  OUT ", str(it.get("output"))[:600])
                    elif t == "agent_message":
                        print("  AGENT_MSG", it.get("author"), "->", it.get("recipient"), text_of(it.get("content"))[:600].replace("\n", "\\n"))
                    elif it.get("role") == "user":
                        print("  USER:", text_of(it.get("content"))[:600].replace("\n", "\\n"))
                    elif it.get("role") == "assistant":
                        print("  ASSISTANT:", text_of(it.get("content"))[:400].replace("\n", "\\n"))
        if "output_items" in j and mode in ("calls", "all"):
            for it in j["output_items"]:
                t = it.get("type")
                if t == "function_call":
                    print("  >>RESP CALL", it.get("namespace", ""), it.get("name"), str(it.get("arguments"))[:400])
                elif t == "message":
                    print("  >>RESP MSG", text_of(it.get("content"))[:400].replace("\n", "\\n"))
