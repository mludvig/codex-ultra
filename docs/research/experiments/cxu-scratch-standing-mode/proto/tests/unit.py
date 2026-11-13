# Offline tests of ultra_hook.py: keyword matcher (CC 02 cases), cadence (N=10 -> sparse on turn 12), toggles, filters.
import json, os, subprocess, sys, tempfile
HOOK = "/tmp/cxu-scratch-standing-mode/proto/ultra_hook.py"
sys.path.insert(0, "/tmp/cxu-scratch-standing-mode/proto")
import ultra_hook as U
pos = ["ultracode harness test: do X", "please ULTRACODE this", "ultracode.", "do it, ultracode!"]
neg = ["what is `ultracode`", 'say "ultracode"', "(ultracode)", "see ultracode.js", "/ultracode now",
       "x-ultracode", "is it ultracode?", "a/ultracode", "ultracode-mode", "[ultracode]", "{ultracode}", "<b>ultracode</b>"]
bad = [p for p in pos if not U.has_keyword(p)] + [n for n in neg if U.has_keyword(n)]
print("keyword cases:", len(pos) + len(neg), "mismatches:", bad)
st = tempfile.mkdtemp()
env = dict(os.environ, CODEX_ULTRA_STATE=st)
def run(payload):
    r = subprocess.run([sys.executable, "-I", HOOK], input=json.dumps(payload), capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout) if r.stdout.strip() else {}
def kinds(o):
    c = o.get("hookSpecificOutput", {}).get("additionalContext", "")
    k = []
    if "Ultra mode is on" in c: k.append("full")
    if "<ultra_orchestration_reference>" in c: k.append("skill")
    if "still on" in c: k.append("sparse")
    if "Ultra mode is off" in c: k.append("exit")
    if 'keyword "ultracode"' in c: k.append("kw")
    if o.get("decision") == "block": k.append("BLOCK")
    return ",".join(k) or "-"
base = {"session_id": "s1", "cwd": "/tmp/r", "transcript_path": "/tmp/t.jsonl"}
ups = lambda p: run(dict(base, hook_event_name="UserPromptSubmit", turn_id="t", prompt=p))
seq = []
seq.append(("SS startup (default off)", kinds(run(dict(base, hook_event_name="SessionStart", source="startup")))))
seq.append(("ultra on", kinds(ups("ultra on"))))
for i in range(1, 25):
    seq.append((f"turn {i}", kinds(ups(f"task {i}"))))
seq.append(("SS compact", kinds(run(dict(base, hook_event_name="SessionStart", source="compact")))))
seq.append(("turn after compact", kinds(ups("task x"))))
seq.append(("$ultra off", kinds(ups("$ultra off"))))
seq.append(("turn off 1", kinds(ups("task y"))))
seq.append(("keyword turn", kinds(ups("ultracode: review the repo"))))
seq.append(("keyword again same window", kinds(ups("ultracode again"))))
seq.append(("child UPS", kinds(run(dict(base, hook_event_name="UserPromptSubmit", turn_id="t", prompt="ultracode", agent_id="a1", agent_type="worker")))))
seq.append(("SubagentStart", kinds(run(dict(base, hook_event_name="SubagentStart", turn_id="t", agent_id="a1", agent_type="default"))) or "-"))
seq.append(("memory agent SS", kinds(run({"session_id": "m1", "cwd": "/x/home/memories_v2", "transcript_path": None, "hook_event_name": "SessionStart", "source": "startup"}))))
seq.append(("ultra default on", kinds(ups("ultra default on"))))
seq.append(("new session SS startup", kinds(run(dict(base, session_id="s2", hook_event_name="SessionStart", source="startup")))))
seq.append(("s2 turn 1", kinds(run(dict(base, session_id="s2", hook_event_name="UserPromptSubmit", turn_id="t", prompt="hi")))))
for a, b in seq: print(f"{a:28s} {b}")
sa = run(dict(base, hook_event_name="SubagentStart", turn_id="t", agent_id="a1", agent_type="default"))
print("SubagentStart ctx:", sa["hookSpecificOutput"]["additionalContext"][:60])
