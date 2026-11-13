# usage: python3 -I mkcatalog.py OUT.json [exec_description_file]
import sys, json
c = json.load(open('/tmp/cxu-scratch-codemode-runtime/catalog_orig.json'))
n = 0
for m in c['models']:
    if m['slug'] == 'global.openai.gpt-6.1-sol':
        m['tool_mode'] = 'code_mode'
        if len(sys.argv) > 2:
            mm = m.setdefault('model_messages', {}) or {}
            m['model_messages'] = mm
            tools = mm.setdefault('tools', {}) or {}
            mm['tools'] = tools
            cm = tools.setdefault('code_mode', {}) or {}
            tools['code_mode'] = cm
            ex = cm.setdefault('exec', {}) or {}
            cm['exec'] = ex
            ex['description'] = open(sys.argv[2]).read()
        n += 1
assert n == 1
json.dump(c, open(sys.argv[1], 'w'))
print('ok', sys.argv[1])
