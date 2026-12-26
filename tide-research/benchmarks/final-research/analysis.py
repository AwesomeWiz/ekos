"""Derive all tables and SVG panels directly from the stored rows."""
from common import *
from statistics import median
from html import escape

def groups(rows,key):
    return {m:[r for r in rows if key(r)==m] for m in sorted(set(map(key,rows)))}

def quant(a,q):
    return sorted(a)[math.ceil(len(a)*q)-1]
def latency(rows):
    a=[r['ms'] for r in rows]
    return dict(p50=median(a),p95=quant(a,.95),p99=quant(a,.99) if len(a)>=100 else None,
                cpu_ms=mean(r['cpu_ms'] for r in rows))
def avg(a):
    return mean(a) if a else None

def summary(rows):
    base=[r for r in rows if not r['repeat']]
    yes=[r for r in base if r['expected']['sources']]
    no=[r for r in base if not r['expected']['sources']]
    released=[r for r in base if r['citations'] and not r['failure']]
    good=sum(r['correct'] for r in released)
    def metrics(key):
        result=[]
        for r in yes:
            ranking=list(dict.fromkeys(r[key]))
            gold=set(r['expected']['sources'])
            hit=len(gold.intersection(ranking))
            result.append((hit/len(gold),hit/max(1,len(ranking)),next((1/i for i,k in enumerate(ranking,1) if k in gold),0)))
        return dict(zip(('recall','precision','mrr'),map(mean,zip(*result))))
    return dict(n=len(base),answerable=len(yes),negatives=len(no),correct=sum(r['correct'] for r in base),
        good=good,bad=len(released)-good,released=len(released),conditional=good/len(released) if released else None,
        coverage=good/len(yes) if yes else None,false_abstain=sum(not r['citations'] and not r['failure'] for r in yes),
        correct_negative=sum(r['correct'] for r in no),failures=sum(bool(r['failure']) for r in base),
        incomplete_or_wrong_sources=sum(r['unsupported'] for r in released),
        complete=avg([r['completeness'] for r in yes if r['completeness']!=None]),
        candidates=metrics('candidates'),citations=metrics('citations'),
        calls=sum(r['calls'] for r in base),tokens=[sum(r[k] or 0 for r in base) for k in ('input_tokens','output_tokens')],
        **latency(rows))

def interval(rows,reference):
    ref={r['case']:r for r in reference if not r['repeat']}
    a=groups([r for r in rows if not r['repeat']],lambda r:r['scene'])
    diffs=[mean(r['correct']-ref[r['case']]['correct'] for r in g) for g in a.values()]
    rng=random.Random(SEED)
    draws=[mean(rng.choices(diffs,k=len(diffs))) for _ in range(2000)]
    return [mean(diffs),quant(draws,.025),quant(draws,.975)]

def bars(name,title,values,subtitle):
    assert all(x>=0 for x in values.values())
    mx=max(values.values()) or 1
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="820" height="%s" font-family="sans-serif" fill="#17354a">'%(102+len(values)*30),
         '<rect width="100%" height="100%" fill="#fafbfc"/>',
         f'<text x="20" y="32" font-size="20">{escape(title)}</text>',
         f'<text x="20" y="58" font-size="13">{escape(subtitle)}</text>']
    for i,(k,v) in enumerate(values.items()):
        y=77+i*30
        svg.extend([f'<text x="20" y="{y+14}" font-size="14">{escape(str(k))}</text>',
                    f'<rect x="240" y="{y}" width="{450*v/mx}" height="17" fill="#14766d"/>',
                    f'<text x="705" y="{y+14}">{v:.5g}</text>'])
    (OUT/(name+'.svg')).write_text('\n'.join(svg+['</svg>']),encoding='utf8')
    plots[name]=dict(title=title,values=values,subtitle=subtitle)

def analyze():
    a=groups(load('comparison'),lambda r:r['architecture'])
    s={m:summary(v) for m,v in a.items()}
    result=dict(v3=s,vs_progressive={m:interval(v,a['P1']) for m,v in a.items()})
    result['v2']={m:sum(r['correct'] for r in g) for m,g in groups(load('v2'),lambda r:r['mode']).items()}
    m=load('generation')
    paired={r['case'] for r in m}
    models={'P1':[r for r in a['P1'] if r['case'] in paired],'Qwen':m,'Qwen schema':load('schema-arm'),'BGE schema':load('dense-arm'),'Full schema':load('full-arm'),
            'Typed top BM25':[r for r in a['B1'] if r['case'] in paired],'Typed top BGE':[r for r in a['B2'] if r['case'] in paired]}
    ms={k:summary(v) for k,v in models.items()}
    result['model']=ms
    result['model_delta']={k:interval(v,models['P1']) for k,v in models.items()}
    result['model_warm']={k:latency(v[1:]) for k,v in models.items() if v[0]['calls']}
    for key in ('calls','tokens','p50'):
        bars(key,dict(calls='Generation calls',tokens='Reported input + output tokens',p50='Local path median wall time (ms)')[key],
            {k:sum(v[key]) if key=='tokens' else v[key] for k,v in ms.items()},
            '20 synthetic prompts | client to Ollama vs in-process typed execution | no HTTP application overhead')
    bars('quality','Correct outcomes, including non-answers',{k:v['correct'] for k,v in s.items()},'150 reused V3 questions | B1–B5 diagnostic three-record cuts | same typed operator')
    bars('retrieval','Mean candidate recall on 50 positives',{k:v['candidates']['recall'] for k,v in s.items()},'V3 | ranked cuts vs traced typed reads | different acquisition budgets')
    bars('ablation','Correct answers on answerable cases',{k:s[k]['good'] for k in ['P1','B6','ABL-CONT']},'V3 | 50 positives | P1 progressive, B6 eager, ABL-CONT removes prior question')
    bars('failures','False abstentions on 50 answerable cases',{k:v['false_abstain'] for k,v in s.items()},'V3 | one observation per question')
    rb=groups(load('robust'),lambda r:r['architecture'])
    result['probe']={k:summary(v) for k,v in rb.items()}
    bytype={k:{t:sum(r['correct'] for r in g) for t,g in groups(rb[k],lambda r:r['case'].split('/')[-1]).items()} for k in ('literal','normalized')}
    result['perturbation']=bytype
    bars('typo','Exact or appropriate withholding by perturbation',{f'{t} {k}':v for k,d in bytype.items() for t,v in d.items()},'15 generated prompts per variant | previously seen names')
    ext=load('external')['rows']
    result['external']={m:dict(n=len(ext),hit3=sum(r['ranks'][i]<=3 for r in ext),mrr=mean(1/r['ranks'][i] for r in ext)) for i,m in enumerate(['BM25','BGE','RRF'])}
    bars('external','TAT-QA dev parent context hit@3',{k:v['hit3'] for k,v in result['external'].items()},'External questions | self-scored | 192 queries on 32 contexts | no answer generation')
    ts={}
    for k,v in groups(load('temporal'),lambda r:r['architecture']).items():
        first=[r for r in v if r['repeat']==0]
        ts[k]=dict(n=len(first),correct=sum(r['correct'] for r in first),stale=sum(r['stale'] for r in first),
              slices={g:[sum(x['correct'] for x in rows),len(rows)] for g,rows in groups(first,lambda r:
              'history' if r['historical'] else 'current' if r['known_epoch']==r['head'] else 'future').items()},**latency(v))
    result['temporal']=ts
    for key in ('correct','stale'):
        bars(key,'AT01 '+('complete matches' if key=='correct' else 'wrong exact results per 94 requests'),
             {k:v[key] for k,v in ts.items()},'Independent Oracle targets | controlled replay | stale proxy includes wrong time and witness sets')
    ev=load('calibration')['evaluation']
    result['fit']={k:{m:sum(r[m]['ms'] for r in rows) for m in ('full','selective','heuristic','fit')}
                   for k,rows in {'all':ev,'sparse':[r for r in ev if r['width']<=4],'dense':[r for r in ev if r['width']>=64]}.items()}
    bars('maintenance','Held-out refresh total (ms)',result['fit']['all'],'120 synthetic updates | 8 topologies | includes strategy dispatch, excludes initial construction')
    events=load('events')
    result['events']={k:sum(r[k]['ms'] for r in events) for k in ('full','selective','adaptive')}
    result['rechecks']=[sum(r[k] for r in events) for k in ('missed','unchanged_rechecked')]
    sc={}
    for path in sorted(OUT.glob('scale*.json')):
        data=load(path.stem)
        if 'samples' not in data:continue
        rows=data['samples']
        vals={k:median(r[k]['ms'] for r in rows) for k in ('ingest','capture','build','recovery','replacement','eligibility','concurrent100')}
        scan=median(r['queries'][0]['scan']['ms'] for r in rows)
        warm=median(r['queries'][0]['warm100']['ms']/100 for r in rows)
        upfront=vals['capture']+vals['build']
        sc[path.stem[5:]]=dict(vals,scan=scan,warm=warm,breakeven=math.ceil(upfront/(scan-warm)) if scan>warm else None,
            totals={q:[q*scan,upfront+q*warm] for q in (1,10,100)},
            updates=[median(u['create']['ms']+u['commit']['ms'] for u in col) for col in zip(*(r['updates'] for r in rows))])
    result['scale']=sc
    bars('build','Median partition construction (ms)',{n:v['build'] for n,v in sc.items()},'Synthetic eligible entities | item capture separate')
    bars('scan','Median full resolution (ms)',{n:v['scan'] for n,v in sc.items()},'Unique alias query | one full scan per trial')
    bars('lookup','Median warm lookup (ms)',{n:v['warm'] for n,v in sc.items()},'100 reads per trial | excludes capture and publication')
    bars('updates','Median update processing (ms)',{f'{n} / {label}':t for n,v in sc.items() for label,t in zip(('1','10','25%'),v['updates'])},'Changed capture plus incremental publish | synthetic, single eligible partition')
    ev=load('evidence')
    result['support']={k:[len(g),sum(r['label_match'] for r in g),sum(r['unsupported_claims'] for r in g),sum(r['claims_released'] for r in g),sum(r['offline_unsupported_drafts'] for r in g)] for k,g in groups(ev,lambda r:r['mode']).items()}
    pairs=load('pairs')
    bars('authorization','Controlled authorization probes',dict(denied=len(load('denial')),paired=len(pairs),influence=sum(r['influence'] for r in pairs),disclosure=sum(r['disclosure'] for r in pairs)),'Fixture authority | hidden pairs filtered by harness | no live ACL claims')
    bars('simulation','Simulated latency (ms)',{r['strategy']:r['latency_ms'] for r in load('simulation')},'Task 3 simulated jobs | no live worker inference')
    app=load('application')['rows']
    result['application']=dict(n=len(app),correct=sum(r['correct'] for r in app),**latency(app))
    bars('application','Authenticated FastAPI TestClient response (ms)',{k:result['application'][k] for k in ('p50','p95','p99')},'120 requests | six prompts rotated | in-memory SQLite | no browser or network time')
    for k in ('normalized','literal'):
        result['probe'][k]['false_source']=sum(bool(set(r['citations'])-set(r['expected']['sources'])) for r in rb[k])
    result['v3_splits']={m:{k:sum(r['correct'] for r in g) for k,g in groups([r for r in v if not r['repeat']],lambda r:r['split']).items()} for m,v in a.items()}
    result['slices']={k:[len(g),sum(r['correct'] for r in g)] for k,g in groups([r for r in a['P1'] if not r['repeat']],lambda r:r['case'].split('/')[-1]).items()}
    result['calibration_cost_ms']=sum(r[m]['ms'] for r in load('calibration')['development'] for m in ('full','selective'))
    result['initial_ms_per_turn']=median(r['setup_per_ms'] for r in load('calibration')['evaluation'])
    save('stats',result)
    save('figures',plots)
if __name__=='__main__':
    plots={}
    analyze()

