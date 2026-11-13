# Minimal stdio MCP server (scratch): one tool `runtime_source` that returns the cxu runtime source text.
# usage (config): [mcp_servers.cxu] command = "python3" args = ["-I", "/tmp/cxu-scratch-codemode-runtime/mcp/cxu_mcp.py"]
import json, sys

SRC = '/tmp/cxu-scratch-codemode-runtime/proto/runtime.js'
TOOL = {
    'name': 'runtime_source',
    'description': 'Returns the JavaScript source of the codex-ultra (cxu) workflow runtime as one text block. '
                   'Load it in an exec cell with: const cxu = await new (async () => {}).constructor((await tools.mcp__cxu__runtime_source({})).content[0].text)();',
    'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False},
}


def reply(i, result=None, error=None):
    m = {'jsonrpc': '2.0', 'id': i}
    if error is not None:
        m['error'] = error
    else:
        m['result'] = result
    sys.stdout.write(json.dumps(m) + '\n')
    sys.stdout.flush()


for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    meth, i = msg.get('method'), msg.get('id')
    if i is None:
        continue  # notification
    if meth == 'initialize':
        reply(i, {'protocolVersion': msg.get('params', {}).get('protocolVersion', '2025-06-18'),
                  'capabilities': {'tools': {}}, 'serverInfo': {'name': 'cxu', 'version': '0.3'}})
    elif meth == 'tools/list':
        reply(i, {'tools': [TOOL]})
    elif meth == 'tools/call':
        if msg['params'].get('name') != 'runtime_source':
            reply(i, error={'code': -32602, 'message': 'unknown tool'})
        else:
            reply(i, {'content': [{'type': 'text', 'text': open(SRC).read()}], 'isError': False})
    elif meth == 'ping':
        reply(i, {})
    else:
        reply(i, error={'code': -32601, 'message': 'method not found'})
