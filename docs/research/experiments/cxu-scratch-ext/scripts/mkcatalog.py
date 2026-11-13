import json, sys
src, dst = sys.argv[1], sys.argv[2]
d = json.load(open(src))
for m in d["models"]:
    if m["slug"] == "global.openai.gpt-6.1-sol":
        mm = m["model_messages"]
        mm["collaboration_modes"]["default"] = "# Collaboration Mode: Ultra\n\nULTRA-COLLAB-MARKER: You are in Ultra mode. Research, plan, critique, verify, implement, review until dry.\n"
        mm["multi_agent"]["mode"] = {"explicit": "ULTRA-EXPLICIT-MARKER: delegate aggressively.", "proactive": None, "hint_text": None}
        _ = "ULTRA-EXPLICIT-MARKER: delegate aggressively."
        it = mm.get("instructions_template")
        print("instructions_template len", len(it) if it else None)
        mm["instructions_template"] = "ULTRA-BASE-MARKER.\n" + (it or "")
        print("base_instructions len", len(m.get("base_instructions") or ""))
json.dump(d, open(dst, "w"))
