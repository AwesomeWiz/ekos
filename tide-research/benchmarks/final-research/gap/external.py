"""Only the public release hashes below are admitted. Never send gold to a model."""
from base import *
from local import generate,verify_model
import random
from collections import Counter
CACHE=Path(os.getenv('FR_CACHE',HERE.parents[4]/'.pytest_cache'))
FILES=CACHE/'fr-gap-inputs'
pins={'timequestions.json':'d074316aeeb629ead6f7cb7ebed36ab7aff95a081de567e6ede4db3a56892d34',
      'hotpot.json':'9d86c147ed20fa940d54556323cb38a976541535fbad48aa081f58ec0817d078',
      'tatqa_metric.py':'2aeeac479f89f8c76300af1cc0e8d098eb86af84bc386b38b6ab4af484a6dea8',
      'tatqa_utils.py':'a84bb2f960737cf0a53733637a674cc4b20ef030a2be6a4b21dc2c4356f415ec',
      'fr-tatqa-dev.json':'8da095a819af6db3c14877c6df2d4d29960e41d1a63dd1fa853507bd2a616af5'}
def fetch(name):
    f=(CACHE if name.startswith('fr-') else FILES)/name
    raw=f.read_bytes()
    if sha(raw)!=pins[name]:raise ValueError(name)
    return json.loads(raw) if name.endswith('json') else f

def selected():
    scopes=load('external')['parents']
    items={x['table']['uid']:x for x in fetch('fr-tatqa-dev.json')}
    for uid in scopes:
        for c in items[uid]['questions']:
            yield uid,items[uid]['table']['table'],c

def predict():
    model=verify_model()
    schema=dict(type='object',properties=dict(answer=dict(type='array',items=dict(type='string')),
        scale=dict(type='string',enum=['','thousand','million','billion','percent'])),required=['answer','scale'])
    results=[]
    for uid,table,c in selected():
        if c['answer_from']!='table':continue
        prompt=('Answer the question only from this table. Compute requested operations. Return JSON with answer as an array of short strings (one for arithmetic or count) and scale. Keep the table units unless the question says otherwise. Omit currency symbols. Use an empty array if unknown.\nTable: '+
                json.dumps(table,ensure_ascii=False)+'\nQuestion: '+c['question'])
        record=dict(case=c['uid'],parent=uid,input_sha256=sha(prompt.encode()))
        if len(prompt.encode())>3900:record['skip']='input cap'
        else:
            record.update(generate(model,prompt,schema,4096))
        results.append(record)
    store('tat-predictions',results)

def score():
    for f in ('tatqa_metric.py','tatqa_utils.py'):fetch(f)
    sys.path.insert(0,str(CACHE/'fr-gap-metric'))
    sys.path.insert(0,str(FILES))
    from tatqa_metric import TaTQAEmAndF1
    gold={c['uid']:c for _,_,c in selected()}
    scored=[]
    for r in data('tat-predictions'):
        c=gold[r['case']]
        metric=TaTQAEmAndF1()
        o=r.get('parsed') or {}
        metric(ground_truth=c,prediction=o.get('answer',[]),pred_scale=o.get('scale',''))
        em,f1,scale,_=metric.get_overall_metric()
        scored.append(dict(case=r['case'],category=c['answer_type'],gold_sha256=sha(json.dumps(c,sort_keys=True).encode()),
            em=float(em),f1=float(f1),scale=float(scale),nonanswer=not o.get('answer'),excluded=r.get('skip')))
    store('tat-scores',dict(records=scored,unsupported=Counter(c['answer_from'] for c in gold.values() if c['answer_from']!='table')))

def other():
    hot=[]
    for entry in fetch('hotpot.json')['rows']:
        assert not entry['truncated_cells']
        x=entry['row']
        titles=x['context']['title']
        docs=[t+' '+' '.join(s) for t,s in zip(titles,x['context']['sentences'],strict=True)]
        order,cost=timed(lambda:bm25(x['question'],docs))
        ranks=[order.index(titles.index(t))+1 for t in sorted(set(x['supporting_facts']['title']))]
        hot.append(dict(case=x['id'],n=len(docs),ranks=ranks,kind=x['type'],**cost))
    tq=fetch('timequestions.json')
    subset=random.Random(SEED).sample(tq,100)
    store('public',dict(hotpot=hot,development=len(tq),timequestions=[dict(id=r['Id'],types=r['Temporal question type'],
        signal=r['Temporal signal'],source=r['Data source'],answer_types=[x['AnswerType'] for x in r['Answer']]) for r in subset],pins=pins))
if __name__=='__main__':
    {'predict':predict,'score':score,'other':other}[sys.argv[1]]()

