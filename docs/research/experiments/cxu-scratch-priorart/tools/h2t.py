import sys, html.parser, re
class P(html.parser.HTMLParser):
    def __init__(s):
        super().__init__(convert_charrefs=True); s.out=[]; s.skip=0; s.inmain=0
    def handle_starttag(s,t,a):
        if t in ('script','style','noscript','svg'): s.skip+=1
        if t in ('p','div','li','h1','h2','h3','h4','h5','tr','pre','br','section','article','table','dt','dd'): s.out.append('\n')
        if t in ('h1','h2','h3','h4'): s.out.append('#'*int(t[1])+' ')
        if t=='li': s.out.append('- ')
        if t=='code': s.out.append('`')
    def handle_endtag(s,t):
        if t in ('script','style','noscript','svg'): s.skip=max(0,s.skip-1)
        if t=='code': s.out.append('`')
        if t in ('td','th'): s.out.append(' | ')
    def handle_data(s,d):
        if not s.skip: s.out.append(d)
p=P(); p.feed(open(sys.argv[1],encoding='utf-8',errors='replace').read())
t=''.join(p.out); t=re.sub(r'[ \t]+',' ',t); t=re.sub(r'\n\s*\n+','\n\n',t)
sys.stdout.write(t)
