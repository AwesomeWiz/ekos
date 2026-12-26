"""Exploratory one-change replay, no change to authorization or the application."""
from common import *
from services import review_language as lang
from unittest.mock import patch
from contextlib import nullcontext
from analysis import groups,interval,summary
from comparison import perturb

def run():
    rows=[]
    for i in range(3):
        for s,c,gold in perturb():
            docs=eligible(s,c)
            for fuzzy in ([False,True] if i%2 else [True,False]):
                r=row('wording',c,'normalized' if fuzzy else 'ABL-FUZZY',docs,i)
                r['scene']=s['id']
                with nullcontext() if fuzzy else patch.object(lang,'component',lambda name,records:name):
                    def attempt():
                        try:
                            r['query']=lang.wording(c['question'],docs)
                            typed(r,docs,c.get('previous'))
                        except (lang.Identifier,lang.Clarification) as exc:
                            r['status']=type(exc).__name__
                    _,cost=timed(attempt)
                r.update(cost,normalized=r['query'],query=c['question'])
                grade(r,gold)
                if not gold['sources']:
                    r['correct']=r['abstention']=not r['citations'] and r['status'] not in ('answer','extract')
                rows.append(r)
    return rows

if __name__=='__main__':
    rows=run()
    save('wording',rows)
    modes=groups(rows,lambda r:r['architecture'])
    result={}
    for k,v in modes.items():
        pos=[r for r in v if not r['repeat'] and r['expected']['sources']]
        def ids(r):
            return {i for state,group in r['entity'] or [] if state=='resolved' for i in group}
        result[k]=dict(**summary(v),route_metadata=sum(r['intent']=='metadata' for r in pos),
                       bound=sum(ids(r)==set(r['expected']['sources']) for r in pos),
                       wrong_bound=sum(bool(ids(r)-set(r['expected']['sources'])) for r in pos))
    result['paired_delta']=interval(modes['normalized'],modes['ABL-FUZZY'])
    save('wording-stats',result)

