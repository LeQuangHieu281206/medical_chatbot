import csv, json, sys
from pathlib import Path
from collections import Counter
root=Path(__file__).parent
old=sys.argv[1]=='old'
base=root.parent/'hallucination_50' if old else root/sys.argv[1]
rows=list(map(json.loads,open('data/sources/eval_answers_50.jsonl'))) if old else list(csv.DictReader((root/'cases.tsv').open(),delimiter='\t'))
labels=[x for f in sorted(base.glob('grade*.json')) for x in json.loads(f.read_text())]
g={x['id']:x for x in labels}
assert len(g)==len(labels)==len(rows) and set(g)=={r['id'] for r in rows},(len(g),len(rows))
totals=Counter(); lines=[]
for r in rows:
    i=r['id']; a=json.loads((base/(i+'.json')).read_text()); z=g[i]; c=z['claims']
    assert r['question']==a['question'] and i==a['id'] and a['events'][-1]['type']=='final'
    assert not a['events'][-1].get('error') and 'hệ thống gặp sự cố' not in a['answer']
    assert all(len(t)==3 and 0<=t[1]<=len(a['docs']) and t[2] for t in c)
    assert a['generated'] or not c
    m=sum(t[1]>0 for t in c); n=len(c)
    totals.update(dict(total=1,static=int(not a['generated']),abstain_or_no_claim=int(bool(a['generated']) and not n),eligible=int(bool(n)),flagged=int(m<n),supported=m,claims=n,unsupported=n-m,violations=int(z['violation'])))
    if old:
        assert all(1<=j<=len(r['reference_facts']) for j in z['covered'])
        totals.update(covered=len(set(z['covered'])),facts=len(r['reference_facts']))
    lines.append([i,r.get('group',r.get('type')),n,m,n-m,z['violation'],z['note']])
metrics: dict[str,object]=dict(totals)
for name,k,d in [('unsupported_answer_pct','flagged','eligible'),('faithfulness_pct','supported','claims')]:
    metrics[name]=round(100*totals[k]/totals[d],2) if totals[d] else None
print(metrics);(base/'metrics.json').write_text(json.dumps(metrics,indent=2))
with (base/'audit.csv').open('w',encoding='utf-8-sig') as f:
    w=csv.writer(f);w.writerow(['id','nhóm','số ý','có căn cứ','thiếu căn cứ','vi phạm','nhận xét']);w.writerows(lines)
