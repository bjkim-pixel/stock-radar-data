import os,sys,json,importlib,psycopg2
sys.argv=[sys.argv[0]]
M=importlib.import_module("113_ai_brief")
conn=psycopg2.connect(os.environ["SUPABASE_DB_URL"])
D=M.build_digest(conn)
o=["# digest test\n","keys: "+", ".join(D.keys()),"size: %d"%len(json.dumps(D,ensure_ascii=False))]
o.append("prompt chars: %d"%len(M.prompt_of(D)))
for k in ("오늘의종목","주도주후보","업종신뢰도","반도체_외국인수급","일본","미국_반도체·대형기술"):
    o.append("\n## "+k+"\n```json\n"+json.dumps(D.get(k),ensure_ascii=False,indent=1)[:3500]+"\n```")
o.append("\n후보종목 앞 6: "+json.dumps([(c['name'],c.get('주도주'),c.get('오늘의종목_등장')) for c in D['후보종목'][:6]],ensure_ascii=False))
o.append("\n".join(M.lines))
open("358_brief_digest_test.md","w").write("\n".join(o))
print("\n".join(o)[:3000])
