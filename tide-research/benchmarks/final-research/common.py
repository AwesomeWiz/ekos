"""FR1. Only synthetic inputs may be serialized by these adapters."""
import json, os, sys, hashlib, re, math, time, platform, random
from pathlib import Path
from statistics import mean
from collections import Counter
from benchmarks.task2.scale import timed, AUTH, Item
from benchmarks.conversation.evaluate_v3 import read, eligible, graph_order, Trace, execute
ROOT = Path(__file__).resolve().parent
OUT = ROOT / os.getenv('FR_RUN', 'results')
assert OUT.parent == ROOT
OUT.mkdir(exist_ok=True)
PROTOCOL = hashlib.sha256((ROOT/'protocol.md').read_bytes().replace(b'\r\n',b'\n')).hexdigest()
SEED = 1729

def save(name, data):
    with (OUT/(name+'.json')).open('x', encoding='utf8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, separators=(',',':'))
        f.write('\n')

def load(name):
    return json.loads((OUT/(name+'.json')).read_bytes())

def strings(docs):
    return [json.dumps(d.metadata, sort_keys=True) for d in docs]

def bm25(q, docs):
    def tokens(s):
        return re.findall(r'\w+', s.casefold())
    counts = [Counter(tokens(s)) for s in docs]
    avg = mean(max(1,c.total()) for c in counts) if counts else 1
    terms = set(tokens(q))
    idf = {w:math.log((len(docs)+1)/(0.5+sum(w in c for c in counts))) for w in terms}
    def score(c):
        return sum(idf[w]*c[w]*2.2/(c[w]+1.2*(.25+.75*c.total()/avg)) for w in terms)
    return sorted(range(len(docs)),key=lambda i:-score(counts[i]))

def row(dataset,case,arch,records,repeat=0):
    return dict(experiment='FR1',protocol=PROTOCOL,seed=SEED,dataset=dataset,case=case['id'],
        query=case['question'],prior=case.get('previous'),principal='controlled-research/reader',
        architecture=arch,repeat=repeat,track='A',corpus=len(records),eligible=[d.document_id for d in records],
        answer='',status='failure',citations=[],candidates=[],entity=None,intent=None,correct=False,
        expected=None,completeness=None,unsupported=None,abstention=None,valid_at=None,known_epoch=None,
        calls=0,input_tokens=0,output_tokens=0,ms=None,cpu_ms=None,components={},index_ms=None,
        update_ms=None,peak_bytes=None,failure=None,configuration='FR1/'+arch)

def grade(r,label):
    expected=set(label['sources'])
    released=set(r['citations'])
    ok=[s in r['answer'] for s in label['values']]
    r['expected']=label
    r['correct']=r['failure'] is None and r['status']==label['status'] and expected==released and all(ok)
    r['completeness']=mean(ok) if ok else None
    r['unsupported']=bool(released-expected or (released and not all(ok)))
    r['abstention']=r['correct'] if not expected else None
    assert (released | set(r['candidates'])) <= set(r['eligible'])
    return r

def typed(r,docs,prior,eager=False):
    keys={d.resource for d in docs}
    trace=Trace()
    items=[Item.capture(d,AUTH,'pub','gen') for d in docs]
    result=execute(r['query'],items,AUTH,lambda a,s,f:a==AUTH and s<=keys and not f,
                   previous=prior,eager=eager,trace=trace)
    r.update(answer=result.text,status=result.status,citations=list(result.documents),
             candidates=list(trace.reads),entity=trace.bindings,intent=trace.route)
    r['components']['acquisition']=trace.acquisition_ms

def run_typed(scene,c,arch,docs,i=0):
    r=row('v3',c,arch,docs,i)
    _,cost=timed(lambda:typed(r,docs,None if arch=='ABL-CONT' else c.get('previous'),arch=='B6'))
    r.update(cost,scene=scene['id'],split=scene['split'])
    return r
