import asyncio, sys, time
from openai_codex import AsyncCodex, CodexConfig, Sandbox, ApprovalMode, ExternalMessage

BIN = sys.argv[1]
REPO = "/tmp/cxu-scratch-progctl/repo"
SCHEMA = {"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"], "additionalProperties": False}

def types(items):
    out = []
    for it in items:
        r = getattr(it, "root", it)
        out.append(getattr(r, "type", type(r).__name__))
    return out

async def main():
    cfg = CodexConfig(codex_bin=BIN, env={"CODEX_HOME": "/tmp/cxu-scratch-progctl/codexhome"}, cwd=REPO)
    async with AsyncCodex(cfg) as cx:
        print("server user_agent:", cx.metadata.user_agent if hasattr(cx.metadata, "user_agent") else cx.metadata)
        a = await cx.thread_start(model="global.openai.gpt-6.1-sol", sandbox=Sandbox.read_only, cwd=REPO, approval_mode=ApprovalMode.deny_all)
        b = await cx.thread_start(model="global.openai.gpt-6-luna", sandbox=Sandbox.read_only, cwd=REPO, approval_mode=ApprovalMode.deny_all)
        t0 = time.time()
        ra, rb = await asyncio.gather(
            a.run("Run `sleep 3`, then give the word ALPHA.", effort="low", output_schema=SCHEMA),
            b.run("Run `sleep 3`, then give the word BRAVO.", effort="medium", output_schema=SCHEMA),
        )
        print(f"parallel elapsed {time.time()-t0:.1f}s")
        print("A", a.id, ra.status, ra.final_response, types(ra.items), ra.duration_ms)
        print("B", b.id, rb.status, rb.final_response, types(rb.items), rb.duration_ms)
        r = await a.run(ExternalMessage(tool_name="ultra_workflow", content="Workflow wf-1 finished: 3 files changed, tests pass. Tell the user in one line starting with 'WF-1:'."))
        print("EXTERNAL", r.status, repr(r.final_response), types(r.items))
        h = await a.turn("Reply with exactly STREAM-OK")
        methods = []
        async for n in h.stream():
            methods.append(n.method)
        print("STREAM methods:", " ".join(dict.fromkeys(methods)))

asyncio.run(main())
