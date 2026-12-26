"""Build traceable descriptive panels from raw measurements and frozen FR1 statistics."""
from base import *
import csv, math
from html import escape
from statistics import mean
from itertools import product
from collections import Counter
from cycles import MODES

def write(name,rows):
    with (OUT/(name+'.csv')).open('x',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)

def projections(z):
    for r,h,period,rebuild in product(z['summary'],(1,10,100,1000),('once',10,1),(0,10)):
        fees=z['fees'][str(r['fan']).lower()]*(1 if period=='once' else math.ceil(h/period))
        recoveries=h//rebuild if rebuild else 0
        t={m:cold+h*steady+recoveries*recovery+(fees if m=='fit' else 0)
           for m,(cold,steady,recovery) in r['setup_steady_recovery'].items()}
        yield dict(stream=r['stream'],reads=r['reads'],fan=r['fan'],cycles=h,fit_every=period,
                   rebuild_every=rebuild,fees_ms=fees,**t,best=min(t,key=t.get))

def panels():
    s=load('stats')
    sections=[]
    def panel(title,source,keys,rows,category='Controlled'):
        sections.append((title,source,keys.split(),list(rows),category))
    panel('Architecture and continuity ablation','../results/comparison.json','Mode Score N Positives Negatives p50_ms',
          ((m,v['correct'],v['n'],v['good'],v['correct_negative'],v['p50']) for m,v in s['v3'].items()))
    panel('Earlier reader ablations','../results/v2.json','Mode Score N',
          ((m,v,len({r['case'] for r in load('v2')})) for m,v in s['v2'].items()))
    rows=list(csv.DictReader((OUT/'matched.csv').open()))
    panel('Matched acquisition, unrestricted bytes, N=150','results/matched.json','Rank k V2 Eager Progressive Recall Clarified WrongCommit CPrec CRec V2_ms Eager_ms Prog_ms',
        ((a['method'],a['k'],*[x['correct'] for x in (a,b,c)],*[float(c[k]) for k in ('recall','clarified','wrong_commitment','cite_precision','cite_recall')],
        *[float(x['estimated_total_ms']) for x in (a,b,c)]) for a,b,c in zip(rows[::3],rows[1::3],rows[2::3]) if c['context']=='all'))
    panel('BM25 full k, context sensitivity','results/matched.json','Reader Bytes Score N Clarified WrongCommit MeanBytes',
        ((r['reader'],r['context'],r['correct'],r['n'],r['clarified'],r['wrong_commitment'],float(r['mean_bytes'])) for r in rows if r['method']=='B1' and r['k']=='all'))
    panel('Bitemporal comparisons','../results/temporal.json','Method Correct N Stale p50_ms p95_ms',
          ((m,v['correct'],v['n'],v['stale'],v['p50'],v['p95']) for m,v in s['temporal'].items()))
    panel('Maintenance excluding training','../results/calibration.json','Regime Full_ms Selective_ms Original_ms Fit_ms',
          ((k,*[v[m] for m in MODES]) for k,v in s['fit'].items()))
    z=data('cycles')
    panel('Repeated maintenance, medians per 24 updates','results/cycles.json','Traffic Q Fan Full_ms Selective_ms Original_ms Fit_ms Min BreakEven',
          ((r['stream'],r['reads'],int(r['fan']),*[r['setup_steady_recovery'][m][1] for m in MODES],r['best'],r['cycles_to_pay'] or 'never') for r in z['summary']))
    p=list(projections(z))
    write('amortization',p)
    def wins(h,f,b):
        w=Counter(x['best'] for x in p if (x['cycles'],x['fit_every'],x['rebuild_every'])==(h,f,b))
        return [w[m] for m in MODES]
    panel('Lifecycle wins across 24 cells','results/amortization.csv','Cycles FitPeriod RebuildPeriod Full Selective Original Fit',
        ((h,f,b,*wins(h,f,b)) for h,f,b in product((1,10,100,1000),('once',10,1),(0,10))),'Projection')
    panel('Index lifecycle','../results/scale{1000,10000,100000}.json','Rows Ingest_ms Capture_ms Build_ms Recovery_ms Replace_ms Scan_ms Warm_ms ReadsToPay',
        ((k,*[v[j] for j in ('ingest','capture','build','recovery','replacement','scan','warm','breakeven')]) for k,v in s['scale'].items()))
    panel('Local generation and matched deterministic reader, N=20','results/model-audit.json','Rank Pass Malformed Unresolved Retrieval Citation Value MissingAny Progressive Median_ms',
        ((m,*[v['primary'].get(k,0) for k in ('pass','malformed','unresolved-contract','retrieval','citation','value')],
          sum(x['missing_evidence'] for x in v['decisions']),sum(x['progressive'] for x in v['decisions']),v['median_ms']) for m,v in data('model-audit').items()))
    panel('TAT-QA parent retrieval','../results/external.json','Rank Hit3 N MRR',((m,v['hit3'],v['n'],v['mrr']) for m,v in s['external'].items()),'External subset')
    tat=data('tat-scores')['records']
    def score(kind):
        rr=[r for r in tat if kind=='all' or r['category']==kind]
        return kind,len(rr),sum(r['em'] for r in rr),mean(r['f1'] for r in rr),sum(r['nonanswer'] for r in rr)
    panel('TAT-QA with supplied parent table','results/tat-scores.json','Type N Exact MeanF1 Empty',map(score,['arithmetic','count','span','multi-span','all']),'External subset')
    hp=data('public')['hotpot']
    panel('HotpotQA complete support-title retrieval','results/public.json','k Hits N',((k,sum(max(r['ranks'])<=k for r in hp),len(hp)) for k in (1,3,5,10)),'External adaptation')
    panel('Natural language, original scoring','../results/robust.json','Method Correct N PrefixCorrect',
          ((k,sum(v.values()),sum(x['architecture']==k for x in load('robust')),v['prefix']) for k,v in s['perturbation'].items()))
    panel('Authorization controls','../results/denial.json and ../results/pairs.json','Test Failures N',
        [('denials',sum(not x['denied'] for x in load('denial')),len(load('denial'))),('hidden-pairs',sum(x['influence'] or x['disclosure'] for x in load('pairs')),len(load('pairs')))])
    panel('Transfer limitations','../results/documents.json','Outcome Pages',Counter(x['status'] for x in load('documents')['transfer']).items())
    panel('Placement','../results/simulation.json','Policy Accepted',((x['strategy'],x['accepted']) for x in load('simulation')),'Simulation')
    return sections

def main():
    sections=panels()
    html=['<!doctype html><meta charset="utf-8"><title>AEKOS FR1 G1</title><style>body{font:16px system-ui;color:#132b44;margin:4%}table{border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{padding:.35em;text-align:right;border-bottom:1px solid #ccdbe0}th{background:#e2f4f1}tr{break-inside:avoid}svg{max-width:100%;height:auto}small{color:#345}</style><h1>AEKOS · Evidence tables</h1><p>FR1 and G1 · See gap/README.md for denominators, assumptions and limitations. Matched totals are cost estimates. All outputs are exploratory.</p>']
    tidy=[]
    for title,source,keys,rows,category in sections:
        html.append(f'<h2>{escape(title)}</h2><small>{category} · {source}</small><table>')
        for i,r in enumerate([keys]+rows):
            assert len(r)==len(keys)
            tag='td' if i else 'th'
            html.append('<tr>'+''.join(f'<{tag}>'+escape(str(round(x,4) if isinstance(x,float) else x))+f'</{tag}>' for x in r)+'</tr>')
            if i:tidy.append(dict(panel=title,scope=category,source=source,row=i,fields=json.dumps(dict(zip(keys,r)))))
        html.append('</table>')
    write('paper',tidy)
    def chart(name,title,values,cap,source):
        svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="{108+len(values)*32}" font-family="Arial" fill="#143550"><rect width="100%" height="100%" fill="white"/><text x="12" y="29" font-size="20" font-weight="bold">{escape(title)}</text>']
        for i,(label,v) in enumerate(values):
            y=60+i*32
            svg.append(f'<text x="12" y="{y}">{escape(label)}</text><rect x="230" y="{y-15}" height="18" width="470" fill="#e7eff2"/><rect x="230" y="{y-15}" height="18" width="{470*v/cap}" fill="#14776f"/><text x="710" y="{y}">{v}</text>')
        svg.append(f'<text x="12" y="{88+len(values)*32}" font-size="14">{escape(source)}</text></svg>')
        with (OUT/(name+'.svg')).open('x',encoding='utf8') as fp:fp.write(''.join(svg))
        html.extend(svg)
    chart('matched','BM25 · correct of 150 · unlimited bytes',[(f'k={r[1]} {m}',int(r[i])) for r in sections[2][3][:6] for i,m in enumerate(['V2','Eager','Progressive'],2)],150,'Controlled · matched.json · k above seven repeats full acquisition')
    chart('context','BM25 · correct of 150 · full candidate list',[(f'{r[0]} / {r[1]} bytes',int(r[2])) for r in sections[3][3]],150,'Controlled · matched.json')
    chart('lifecycle','Lowest cost in 24 settings · one fit, no rebuilds',[(f'{r[0]} cycles / {m}',v) for r in sections[7][3] if r[1:3]==('once',0) for m,v in zip(MODES,r[3:])],24,'Projected · amortization.csv from cycles.json plus development measurements')
    chart('generation','Matched answers of 20 · local model and typed execution',[(r[0]+' / '+m,r[j]) for r in sections[9][3][:5] for m,j in [('Qwen',1),('Progressive',8)]],20,'Controlled · model-audit.json · schema prompt')
    chart('tat','TAT-QA · supplied table · exact match (%)',[(f'{r[0]} (n={r[1]})',round(r[2]*100/r[1],2)) for r in sections[11][3]],100,'External development subset · tat-scores.json · different denominators')
    with (OUT/'paper.html').open('x',encoding='utf8') as f:f.write('\n'.join(html))
if __name__=='__main__':main()
