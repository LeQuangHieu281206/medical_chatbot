import csv,json,os,sys
from pathlib import Path
os.environ.update(LLM_PROVIDER='ollama',OLLAMA_MODEL='qwen3.5:4b',HF_HUB_OFFLINE='1',CUDA_VISIBLE_DEVICES='',ANONYMIZED_TELEMETRY='False')
from app.services import pipeline as p

class Probe(p.MedicalChatbot):
    def _chat_stream(self,question,entities,docs,provider=None,model=None):
        self.record.update(normalized=question,docs=docs,entities=entities)
        yield from super()._chat_stream(question,entities,docs,provider,model)

root=Path(__file__).parent
rows=list(csv.DictReader((root/'cases.tsv').open(),delimiter='\t'))
old={x['question'] for x in map(json.loads,open('data/sources/eval_answers_50.jsonl'))}
assert len({r['id'] for r in rows})==len({r['question'] for r in rows}-old)==len(rows)==16
out=root/sys.argv[1]
out.mkdir(exist_ok=False)
bot=Probe()
assert bot.encyc is not None
print([(c.name,c.count()) for c in (bot.collection,bot.encyc)])
for row in rows:
    bot.record=dict(row,docs=[],model='qwen3.5:4b',hybrid=p.HYBRID_RETRIEVAL,strict=p.GROUNDING_STRICT)
    events=list(bot.ask_stream(row['question'],provider='ollama',model='qwen3.5:4b'))
    bot.record.update(events=events,answer=''.join(e.get('text','') for e in events),generated=''.join(e['text'] for e in events if e['type']=='text'))
    path=out/(row['id']+'.json')
    path.with_suffix('.tmp').write_text(json.dumps(bot.record,ensure_ascii=False,indent=2,default=str))
    path.with_suffix('.tmp').replace(path)
    print(path.stem,len(bot.record['docs']),events[-1].get('error'))
