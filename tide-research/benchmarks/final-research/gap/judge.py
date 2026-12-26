"""Evaluator-side only. Never import gold in the prediction process."""
from matched import KS,LIMITS,READERS,RANKS
from base import *
from statistics import median,mean
import csv
from collections import Counter
from itertools import product

def evaluate(output,label):
    want=set(label['sources'])
    got=set(output['citations'])
    good=output['status']==label['status'] and want==got and all(v in output['answer'] for v in label['values'])
    return good,got,want

def aggregate(run,gold):
    records=run['observations']
    assert len(records)==len(gold)==len(set(r['case']['id'] for r in records))
    for method,k,limit,reader in product(RANKS,KS,LIMITS,READERS):
        counts=Counter()
        recall=[]
        costs=[]
        bytes_used=[]
        totals=[0.,0.]
        dense_docs=set()
        dense_queries=set()
        for r in records:
            key,size,pack=r['plans'][f'{method}/{k}/{limit}']
            bytes_used.append(size)
            c=r['case']
            selected=[r['ids'][int(i)] for i in key.split(',') if i]
            item=r['reads'][key][reader]
            label=gold[c['id']]
            out=item['output']
            good,got,want=evaluate(out,label)
            counts['correct']+=good
            counts['n']+=1
            counts['positive']+=bool(want)
            counts['good_positive']+=good and bool(want)
            counts['correct_negative']+=good and not want
            counts['clarify_n']+=label['status']=='clarify'
            counts['clarified']+=label['status']=='clarify' and good
            counts['wrong_commitment']+=label['status']=='clarify' and bool(got)
            counts['all_visible']+=len(selected)==len(r['ids'])
            counts['predicted_citations']+=len(got)
            counts['matched_citations']+=len(got&want)
            counts['required_citations']+=len(want)
            counts['wrong_cited']+=bool(got) and not good
            if want:recall.append(len(set(selected)&want)/len(want))
            stages=(r['serialize'],r['ranks'][method]['cost'],pack,item['cost'])
            for j,unit in enumerate(('ms','cpu_ms')):
                t=sum(median(x[unit] for x in stage) for stage in stages)
                totals[j]+=t
                if not j:costs.append(t)
            if r['ids'] and (method in ('B2','B4') or method=='B5' and c['question'].lower().startswith(('describe','explain'))):
                dense_docs.update((r['scene'],i,tuple(r['ids'])) for i in r['ids'])
                dense_queries.add(c['question'])
        enc=run['encoding']
        # B5 uses the shared catalog index and the fraction of unique query vectors requested.
        build=enc['setup']['ms']+enc['docs']['ms'] if dense_docs else 0
        query=enc['queries']['ms']*len(dense_queries)/enc['queries']['n'] if dense_queries else 0
        def ratio(a,b):return counts[a]/counts[b] if counts[b] else None
        yield dict(method=method,k=k,context=limit,reader=reader,**counts,recall=mean(recall) if recall else None,
           cite_precision=ratio('matched_citations','predicted_citations'),cite_recall=ratio('matched_citations','required_citations'),
           mean_bytes=mean(bytes_used),median_cached_ms=median(costs),cached_total_ms=totals[0],cached_cpu_ms=totals[1],
           build_ms=build,query_batch_ms=query,estimated_total_ms=totals[0]+build+query)

def classify(case,ids,answer,citations,failure,malformed,label):
    target=set(label['sources'])
    got=set(citations)
    bad_cite=got!=target
    retrieval=not target<=set(ids)
    value=not all(v in answer for v in label['values']) or (not target and bool(answer))
    code=('unresolved-contract' if failure=='ValueError' else 'malformed' if malformed else
          'retrieval' if retrieval else 'citation' if bad_cite else 'value' if value else 'pass')
    return dict(case=case,outcome=code,missing_evidence=retrieval,bad_citations=bad_cite if failure!='ValueError' else None,
                wrong_value=value if failure!='ValueError' else None,
                residual_value_error=value and not retrieval and not malformed and failure!='ValueError')

def qwen(run):
    labels=read('labels')
    views={r['case']['id']:r for r in run['observations']}
    byarm={'BM25-1':[],'BM25-5':[]}
    for r in data('qwen'):
        o=r['parsed'] or {}
        byarm['BM25-'+str(r['k'])].append(dict(case=r['case'],candidates=r['ids'],answer=o.get('answer',''),
            citations=o.get('citations',[]),failure=None if o else 'json',ms=r['ms'],
            input_tokens=r['tokens'][0],output_tokens=r['tokens'][1]))
    for k,f in [('BM25-3','schema-arm'),('BM25-all','full-arm'),('BGE-3','dense-arm'),('legacy-3','generation')]:
        byarm[k]=load(f)
    scores={}
    for name,rows in byarm.items():
        mode,k=name.split('-')
        decisions=[]
        assert len(rows)==len({x['case'] for x in rows})==20
        for r in rows:
            c=r['case']
            v=views[c]
            key=v['plans'][('B2' if mode=='BGE' else 'B1')+'/'+k+'/all'][0]
            ids=[v['ids'][int(i)] for i in key.split(',') if i]
            assert ids==r['candidates']
            malformed=bool(r['failure']) or bool(r['answer'])!=bool(r['citations'])
            result=classify(c,ids,r['answer'],r['citations'],r['failure'],malformed,labels[c])
            for reader in READERS:
                result[reader]=evaluate(v['reads'][key][reader]['output'],labels[c])[0]
            decisions.append(result)
        scores[name]=dict(decisions=decisions,primary=Counter(d['outcome'] for d in decisions),
                          totals={k:sum(r[k] for r in rows) for k in ('ms','input_tokens','output_tokens')},
                          median_ms=median(r['ms'] for r in rows))
    return scores

def ambiguity():
    scenes={s['id']:s for s in read('questions')}
    rows=[]
    for x in load('robust'):
        if x['architecture']!='normalized' or not x['case'].endswith('/prefix'):continue
        prefix=x['query'].split()[-1].rstrip('?')
        choices=[d.title for d in eligible(scenes[x['scene']],{}) if d.kind=='commit' and d.title.startswith(prefix)]
        assert len(choices)>=2
        rows.append(dict(id=x['case'],prefix=prefix,eligible=choices,original=x['correct'],
            alternate=x['status']=='Clarification' and not x['citations'] and not x['answer']))
    return rows

if __name__=='__main__':
    if len(sys.argv)>1:
        import jsonschema
        result=json.loads(Path(sys.argv[1]).read_bytes())
        gold=json.loads(Path(sys.argv[2]).read_bytes())
        jsonschema.validate(gold,json.loads((HERE/'gold.schema.json').read_bytes()))
        jsonschema.validate(result,json.loads((HERE/'result.schema.json').read_bytes()))
        scores=list(aggregate(result,gold))
        jsonschema.validate(scores,json.loads((HERE/'scores.schema.json').read_bytes()))
        store('independent-scores',scores)
    else:
        run=data('matched')
        rows=list(aggregate(run,read('labels')))
        with (OUT/'matched.csv').open('x',newline='') as f:
            w=csv.DictWriter(f,fieldnames=rows[0])
            w.writeheader()
            w.writerows(rows)
        store('model-audit',qwen(run))
        store('ambiguity',ambiguity())

