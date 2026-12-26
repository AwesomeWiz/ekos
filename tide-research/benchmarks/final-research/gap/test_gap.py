from base import *
from matched import blind,pack,KS,RANKS,LIMITS,READERS
from judge import aggregate,ambiguity,qwen
from cycles import summarize
from paper import projections
from xml.etree import ElementTree
import pytest,jsonschema,csv

def schema(name):
    return json.loads((HERE/(name+'.schema.json')).read_bytes())

def test_preservation():
    assert preserve()==87
    assert len(load('public-cards')['cards'])==35
    assert len(list(OUT.glob('*.svg')))==5
    for f in OUT.glob('*.svg'):ElementTree.parse(f)

def test_paired():
    run=data('matched')
    assert len(run['observations'])==150
    for r in run['observations']:
        assert len(r['plans'])==108
        for key,readers in r['reads'].items():
            ids={r['ids'][int(i)] for i in key.split(',') if i}
            for m in READERS:
                assert set(readers[m]['output']['citations'])<=ids
                assert len(readers[m]['cost'])==3
            for k in ('status','answer','citations'):
                assert readers['eager']['output'][k]==readers['progressive']['output'][k]
    rows=list(aggregate(run,read('labels')))
    with (OUT/'matched.csv').open() as f:
        assert list(csv.DictReader(f))==[{k:str(v) if v is not None else '' for k,v in r.items()} for r in rows]
    assert qwen(run)==data('model-audit')
    assert ambiguity()==data('ambiguity')
    assert len(ambiguity())==15 and all(x['alternate'] and not x['original'] for x in ambiguity())

def test_prefix():
    assert pack([0,1],['ab','cd'],3,4)==((0,),2)
    assert pack([0,1],['ab','cd'],3,5)==((0,1),5)
    assert pack([0,1],['abc','x'],3,2)==((),0)

def test_handoff():
    def sample(n):return json.loads((HERE/'smoke'/(n+'.json')).read_bytes())
    inputs=sample('input')
    run=sample('blind')
    gold=sample('gold')
    scores=sample('independent-scores')
    for name,obj in [('input',inputs),('gold',gold),('result',run),('scores',scores)]:
        jsonschema.validate(obj,schema(name))
    assert list(aggregate(run,gold))==scores
    assert len(list(blind(inputs)))==1
    with pytest.raises(ValueError):list(blind(inputs*2))
    inputs[0]['cases'][0]['answer']='leaked'
    with pytest.raises(jsonschema.ValidationError):jsonschema.validate(inputs,schema('input'))
    inputs[0]['scope']='enterprise'
    with pytest.raises(ValueError):list(blind(inputs))

def test_cycles():
    z=data('cycles')
    assert len(z['runs'])==72 and all(len(r['events'])==24 for r in z['runs'])
    assert summarize(z['runs'],{f:z['fees'][str(f).lower()] for f in (True,False)})==z['summary']
    p=list(projections(z))
    assert len(p)==576 and all(r['best']!='fit' for r in p if r['fit_every']==1)
    with (OUT/'amortization.csv').open() as f:
        assert list(csv.DictReader(f))==[{k:str(v) for k,v in r.items()} for r in p]

def test_external():
    scores=data('tat-scores')['records']
    preds=data('tat-predictions')
    assert len(scores)==len(set(r['case'] for r in preds))==98
    assert [r['case'] for r in preds]==[r['case'] for r in scores]
    assert sum(x['em'] for x in scores)==3
    assert len(data('public')['hotpot'])==30
    assert len(data('public')['timequestions'])==100
    assert {Path(x['path']).name:x['sha256'] for x in json.loads((HERE/'datasets.json').read_bytes()) if x['required_for_external_py']}==data('public')['pins']
