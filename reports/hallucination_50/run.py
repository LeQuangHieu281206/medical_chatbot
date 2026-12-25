import os,json,time
from pathlib import Path
os.environ.update(LLM_PROVIDER='ollama',OLLAMA_MODEL='qwen3.5:4b',HF_HUB_OFFLINE='1',ANONYMIZED_TELEMETRY='False')
from app.services import pipeline as p
out=Path(__file__).parent
rows=list(map(json.loads,open('data/sources/eval_answers_50.jsonl')))
assert len(set(x['id'] for x in rows))==len(rows)==50
bot=p.MedicalChatbot()
print([(c.name,c.count()) for c in (bot.collection,bot.encyc)],p.HYBRID_RETRIEVAL,p.GROUNDING_STRICT)
original=bot._chat_stream
def capture(question,entities,docs,**kwargs):
    item.update(normalized=question,entities=entities,docs=docs)
    yield from original(question,entities,docs,**kwargs)
bot._chat_stream=capture
for row in rows:
    path=out/(row['id']+'.json')
    if path.exists(): continue
    item=dict(row,docs=[])
    start=time.time()
    events=list(bot.ask_stream(row['question'],provider='ollama',model='qwen3.5:4b'))
    item.update(answer=''.join(e.get('text','') for e in events),generated=''.join(e['text'] for e in events if e['type']=='text'),events=events,seconds=time.time()-start)
    path.with_suffix('.tmp').write_text(json.dumps(item,ensure_ascii=False,default=str,indent=2))
    path.with_suffix('.tmp').replace(path)
    print(path.stem,len(item['docs']),len(item['generated']),round(item['seconds'],1),events[-1].get('error'))
