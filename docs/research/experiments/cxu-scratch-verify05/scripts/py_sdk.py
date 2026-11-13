"""V5: Python SDK live test.
A) AsyncCodex: two threads, different models, concurrent turns with per-turn effort + output_schema; ExternalMessage.
B) Low-level CodexClient with NO approval_handler + approvalsReviewer=user: is a write approval auto-accepted?"""
import asyncio, os, sys, time
from openai_codex import AsyncCodex, CodexConfig, ExternalMessage
from openai_codex.client import CodexClient
from openai_codex.generated.v2_all import ThreadStartResponse

BIN = sys.argv[1]
REPO = "/tmp/cxu-scratch-verify05/repo"
ENV = {"CODEX_HOME": "/tmp/cxu-scratch-verify05/codexhome"}
schema = {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"], "additionalProperties": False}


async def part_a():
    async with AsyncCodex(CodexConfig(codex_bin=BIN, env=ENV, cwd=REPO)) as codex:
        a = await codex.thread_start(model="global.openai.gpt-6.1-sol", cwd=REPO, ephemeral=True)
        b = await codex.thread_start(model="global.openai.gpt-6-luna", cwd=REPO, ephemeral=True)
        t0 = time.time()
        ra, rb = await asyncio.gather(
            a.run("Run `sleep 3` in the shell, then answer word=ALPHA", effort="low", output_schema=schema),
            b.run("Run `sleep 3` in the shell, then answer word=BRAVO", effort="medium", output_schema=schema))
        print("A) parallel %.1fs" % (time.time() - t0), ra.status, ra.final_response, "|", rb.status, rb.final_response, flush=True)
        rx = await a.run(ExternalMessage(tool_name="ultra_workflow_result", content="wf-3 done: 1 finding (README is short)."), effort="low")
        print("A) ExternalMessage ->", rx.status, repr(rx.final_response), [getattr(i, "type", None) or type(i).__name__ for i in rx.items], flush=True)


def part_b():
    c = CodexClient(CodexConfig(codex_bin=BIN, env=ENV, cwd=REPO))
    c.start()
    c.initialize()
    started = c.request("thread/start", {"cwd": REPO, "sandbox": "read-only", "approvalPolicy": "on-request",
                                          "approvalsReviewer": "user", "ephemeral": True}, response_model=ThreadStartResponse)
    tid = started.thread.id
    print("B) reviewer", started.approvals_reviewer, "policy", started.approval_policy, flush=True)
    t = c.turn_start(tid, "Create the file autoacc.txt containing hi with the shell command `echo hi > autoacc.txt`. If the sandbox blocks it, request escalated permissions. Then reply DONE or DECLINED.", {"effort": "low"})
    done = c.wait_for_turn_completed(t.turn.id)
    print("B) turn", done.turn.status, "autoacc.txt exists:", os.path.exists(os.path.join(REPO, "autoacc.txt")), flush=True)
    c.close()


asyncio.run(part_a())
part_b()
