from common import *
from blind import predict
from analysis import groups
from benchmarks.conversation.evaluate_v2 import load_inputs

def test_unseen_interface():
    first=read('questions')[0]
    scene=dict(id='new',scope='synthetic-eligible-only',records=[d for d in first['records'] if d['id']!='hidden'],
               cases=[first['cases'][0]])
    results=predict([scene])
    assert len(results)==4
    assert not any('expected' in r or 'correct' in r for r in results)
    for r in results:
        assert grade(r,read('labels')[r['case']])['correct']
    scene['cases'][0]['label']='leak'
    import pytest
    with pytest.raises(AssertionError):predict([scene])

def test_no_label_or_rank_confusion():
    r=load('comparison')[0]
    assert grade(dict(r,citations=[]),r['expected'])['correct'] is False
    assert not grade(dict(r,answer=''),r['expected'])['correct']
    assert not grade(dict(r,failure='cancel'),r['expected'])['correct']
    assert bm25('x',['z','x','x x'])==[2,1,0]

def test_replay_costs_and_coverage():
    for n in (1000,10000,100000):
        runs=load('scale'+str(n))['samples']
        assert len(runs)==3
        for r in runs:
            assert [x['width'] for x in r['updates']]==[1,10,n//4]
            assert [x['state'] for x in r['queries']]==['resolved','ambiguous','missing']
    a=load('calibration')
    assert not {r['width'] for r in a['development']} & {r['width'] for r in a['evaluation']}
    assert all(not r['missed'] for r in load('events'))
    assert len(load('external')['parents'])==32
    assert len(set(r['case'] for r in load('external')['rows']))==192

def test_gates():
    assert all(r['denied'] for r in load('denial'))
    assert not any(r['released'] for r in load('durable')['controls'])
    assert not any(r['foreign'] for r in load('documents')['physical']['answers'])
    for k in ('TIDE-joint','B7','TIDE-policy','TIDE-store'):
        assert load('stats')['temporal'][k]['correct']==94
    assert len({r['case'] for r in load('v2')})==180

def test_budget_parity():
    cuts={(r['case'],r['architecture']):r['candidates'] for r in load('comparison') if not r['repeat']}
    for name,mode in [('generation','B1'),('schema-arm','B1'),('dense-arm','B2')]:
        for r in load(name):
            assert r['calls']==1 and r['candidates']==cuts[r['case'],mode]
    assert all(set(r['candidates'])==set(r['eligible']) for r in load('full-arm'))

