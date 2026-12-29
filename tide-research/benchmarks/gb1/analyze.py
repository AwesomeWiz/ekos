"""Offline paired checks and summaries. No models, databases or independent labels."""
import csv,json,math,sys
from pathlib import Path
from statistics import median
from workload import cases,labels,events,fingerprint

def read(path):
    return json.loads(Path(path).read_bytes())
def stats(xs):
    xs=sorted(xs)
    return {k:round(v,5) for k,v in dict(n=len(xs),minimum=xs[0],median=median(xs),
        p95=xs[math.ceil(len(xs)*.95)-1],maximum=xs[-1]).items()}

def analyze():
    summary=[]
    details=[]
    for n in (1000,10000,100000,32):
        meta=n==32
        arms=('graph','v3') if meta else ('graph','tide','stats')
        expected=8 if meta else 15
        guards=() if meta else ('no_authority','missing_coverage')
        hashes=None if meta else [fingerprint((epoch,*batch)) for epoch,batch in enumerate(events(n),1)]
        for prefix in (['meta'] if meta else ['run','repeat2','repeat3'] if n==1000 else ['run','repeat2']):
            reference=None
            for arm in arms:
                name=f'{prefix}-{arm}-{n}.json'
                data=read(name)
                assert data['arm']==arm and data['n']==n
                rows=data['raw']
                stages={r['stage']:r for r in rows}
                if meta:
                    if reference is None:reference=data['source']
                    assert reference==data['source']
                else:
                    assert hashes==[r['sha256'] for r in rows if 'sha256' in r]
                    assert [r['added'] for r in rows if 'sha256' in r]==[n,2,1,1,n//1000,n//10]
                answers=[r for r in rows if 'trial' in r]
                assert len(answers)==expected*6 and len({(r['trial'],r['case']) for r in answers})==expected*6
                for row in answers:
                    if not meta:
                        value,proof=labels(n)[row['case']]
                        assert row['correct']==(json.dumps(row['result'][0])==json.dumps(value))
                        assert row['witnesses']==(row['result'][1]==sorted(proof))
                completed=[r for r in answers if r['case'] not in guards]
                warm=[r['ms'] for r in completed if r['trial']]
                cold=[r['ms'] for r in completed if not r['trial']]
                def cost(stage):
                    return stages.get(stage,{}).get('ms')
                summary.append(dict(file=name,arm=arm,records=n,queries=len(completed),
                    answer_ok=sum(r['correct'] for r in completed),proof_ok=sum(r['witnesses'] for r in completed),
                    gated=len(answers)-len(completed),withheld_ok=sum(r['correct'] and r['witnesses'] for r in answers if r['case'] in guards),
                    first_median=median(cold),warm_median=median(warm),warm_p95=stats(warm)['p95'],
                    startup=cost('startup') or cost('startup_with_schema'),schema=cost('schema'),load=cost('load') or cost('capture'),
                    correction=cost('correction'),alternative=cost('alternative'),same_start=cost('same_start'),
                    sparse=cost('sparse'),dense=cost('dense'),analyze=cost('statistics'),
                    verify=sum(r['ms'] for r in rows if r['stage']=='verify'),lifecycle=cost('lifecycle'),
                    cpu=stages['lifecycle']['cpu_ms'],peak_bytes=stages['lifecycle']['peak_bytes'],disk_bytes=data.get('bytes_after_close')))
                for key in sorted({r['case'] for r in answers}):
                    seq=[r for r in answers if r['case']==key]
                    assert sorted(r['trial'] for r in seq)==list(range(6))
                    details.append(dict(file=name,case=key,control=key in guards,first_ms=seq[0]['ms'],
                                        **stats([r['ms'] for r in seq if r['trial']])))
    for name,table in [('summary',summary),('distributions',details)]:
        with open(name+'.csv','w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(table[0]),lineterminator='\n')
            writer.writeheader()
            writer.writerows(table)
    for r in summary:
        print(r['file'],r['answer_ok'],r['proof_ok'],*[round(r[k],3) for k in ('warm_median','warm_p95','lifecycle')])
    if not Path('official-local.json').exists():return
    native=read('official-local.json')
    adds=[r for r in native['steps'] if r['name']=='add_episode']
    searches=[r for r in native['steps'] if r['name']=='hybrid_rrf']
    ids=[r['episode'] for r in adds if r['ok']]
    reader=read('reader.json')
    def tokens(k):return sum(c['usage'][k] for c in native['calls'])
    report=dict(official_episodes=sum(r['ok'] for r in adds),retrieval_trials=len(searches),
        retrieved_both=sum({i for f in r.get('facts',[]) for i in f['episodes']}==set(ids) and len(ids)==2 for r in searches),
        search_ms=stats([r['ms'] for r in searches]),calls=len(native['calls']),prompt=tokens('prompt_tokens'),
        generated=tokens('completion_tokens'),primary_nonempty=any(r.get('answer','').strip() for r in native['steps']),
        followup_ms=stats([r['ms'] for r in reader]),followup_mentions_owner_and_both_ids=sum(
            'Bob' in r['text'] and len(ids)==2 and all(i in r['text'] for i in ids) for r in reader),
        followup_prompt=sum(r['prompt'] for r in reader),followup_generated=sum(r['generated'] for r in reader))
    if Path('native-direct.json').exists():
        d=read('native-direct.json')
        ids={s['episode']:s for s in d['steps'] if s.get('episode')}
        records=[]
        for p in d.get('prefixes',[]):
            checked=0
            for q in p['queries']:
                i=int(p['observed_day']==15 and q['day']>=10)
                expected=['Alice','Bob'][i]
                returned=q['rows']
                checked+=int(len(returned)==1 and returned[0]['subject']==expected
                    and returned[0]['object']=='Payments service' and returned[0]['relation']=='OWNS'
                    and len(ids)>i and returned[0]['episodes']==[list(ids)[i]])
            records.append(dict(prefix=p['observed_day'],value_and_episode_ok=checked,
                    warm_ms=stats([q['ms'] for q in p['queries'] if q['trial']])))
        report['native_direct']=records
    Path('model-summary.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report)

if __name__=='__main__':
    assert __debug__
    analyze()
